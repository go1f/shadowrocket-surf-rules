#!/usr/bin/env python3
"""Daily routing audit: compare the built config with device logs and upstream lists.

The report answers three questions:
  1. Did any historically proxied host move to the default direct policy?
  2. Which hosts now fall through to FINAL, i.e. are candidates for the proxy list?
  3. Which upstream service domains are still missing from our proxy list?

It never changes the config. A reviewer decides what to add, then rebuilds and
runs the tests. Reports stay in the git-ignored .private directory.
"""
import argparse
import collections
import json
import re
import sqlite3
import sys
import urllib.request
from datetime import datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
# 统计、广告和支付 SDK 不需要进代理名单，避免每日报告被噪音淹没。
NOISE = re.compile(
    r"(sentry|posthog|doubleclick|googlesyndication|google-analytics|googletagmanager"
    r"|googleadservices|ampproject|cloudflareinsights|stripe|newrelic|datadog|bugsnag"
    r"|segment\.io|mixpanel|amplitude|crashlytics|appsflyer|branch\.io|adjust\.com)"
)
sys.path.insert(0, str(ROOT))

from scripts.router import load, match, policy_for  # noqa: E402
from scripts.sync_logs import device_state, sync  # noqa: E402


def default_log_directories():
    """Where device logs are read from: the synced mirror and Downloads only."""
    return [ROOT / ".private/Logs", Path.home() / "Downloads"]


def log_paths(directories):
    paths = []
    for directory in directories:
        for pattern in ("proxy-*.db", "dns-*.db"):
            paths.extend(sorted(Path(directory).glob(pattern)))
    return paths


def read_logs(paths, since):
    """Read logs, ignoring the same record seen through several copies."""
    proxy, dns = set(), set()
    errors = []
    for path in paths:
        try:
            uri = path.resolve().as_uri() + "?mode=ro"
            try:
                connection = sqlite3.connect(uri, uri=True)
            except sqlite3.Error:
                connection = sqlite3.connect(uri + "&immutable=1", uri=True)
            with connection:
                columns = {row[1] for row in connection.execute("PRAGMA table_info(logging)")}
                if {"host", "server", "elapsed", "created"} <= columns:
                    for host, result, server, elapsed, created in connection.execute(
                        "SELECT host,result,server,elapsed,created FROM logging"
                    ):
                        stamp = datetime.fromisoformat(str(created))
                        if stamp >= since:
                            dns.add((str(host).lower(), str(server), float(elapsed or 0), stamp))
                elif {"url", "result", "created"} <= columns:
                    for url, result, created in connection.execute(
                        "SELECT url,result,created FROM logging"
                    ):
                        stamp = datetime.fromisoformat(str(created))
                        if stamp < since:
                            continue
                        host = _host(url)
                        if host:
                            proxy.add((host, str(result), stamp))
        except (OSError, sqlite3.Error, ValueError, TypeError):
            errors.append(path.name)
    return sorted(proxy, key=lambda row: row[2]), sorted(dns, key=lambda row: row[3]), errors


def _host(url):
    from urllib.parse import urlsplit

    value = url if "://" in url else "//" + url
    return urlsplit(value).hostname


def known_domestic():
    """Hosts that the project already treats as domestic direct traffic."""
    hosts = set()
    corpus = json.loads((ROOT / "tests/chinaz-coverage.json").read_text(encoding="utf-8"))
    hosts.update(row["domain"].lower() for row in corpus["rows"])
    apps = json.loads((ROOT / "tests/app-services.json").read_text(encoding="utf-8"))
    for app in apps["apps"]:
        hosts.update(host.lower() for host in app["hosts"])
    return hosts


def is_domestic(host, domestic):
    if host.endswith(".cn"):
        return True
    return any(host == base or host.endswith("." + base) for base in domestic)


def rule_name(result):
    return result.split(" # ", 1)[0].strip()


def previous_proxy_hosts(directory, current):
    hosts = collections.Counter()
    for path in sorted(directory.glob("log-summary-*.json"))[-30:]:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if data.get("since_local", "") >= current:
            continue
        for host, count in data.get("proxy_hosts", []):
            hosts[host] += count
    return hosts


def fetch_blocklist(url, cache, offline):
    """Return (suffixes, last_modified) for a Clash provider block list."""
    target = cache / "gfw.txt"
    text = None
    stamp = None
    if not offline:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "shadowrocket-surf-rules"})
            with urllib.request.urlopen(request, timeout=20) as response:
                text = response.read().decode("utf-8", "replace")
                stamp = response.headers.get("Last-Modified")
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        except OSError as error:
            print(f"blocklist fetch failed: {error}", file=sys.stderr)
    if text is None and target.exists():
        text = target.read_text(encoding="utf-8")
    if text is None:
        return set(), None
    suffixes = set()
    for line in text.splitlines():
        line = line.strip()
        if not line.startswith("-"):
            continue
        value = line.split("'")[1].strip().lower() if "'" in line else line.lstrip("- ").strip()
        suffixes.add(value[2:] if value.startswith("+.") else value)
    return suffixes, stamp


def blocked_base(host, suffixes):
    """Return the blocklist entry that covers host, or None."""
    candidate = host.lower().rstrip(".")
    while True:
        if candidate in suffixes:
            return candidate
        if "." not in candidate:
            return None
        candidate = candidate.split(".", 1)[1]


def fetch_upstream(manifest, cache, offline):
    available = {}
    updated = {}
    for service, url in manifest["services"].items():
        target = cache / f"{re.sub(r'[^a-z0-9]+', '-', service.lower())}.list"
        text = None
        if not offline:
            try:
                with urllib.request.urlopen(url, timeout=20) as response:
                    text = response.read().decode("utf-8", "replace")
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(text, encoding="utf-8")
            except OSError as error:
                print(f"upstream fetch failed for {service}: {error}", file=sys.stderr)
        if text is None and target.exists():
            text = target.read_text(encoding="utf-8")
        if text is None:
            continue
        domains = []
        stamp = None
        for line in text.splitlines():
            if line.startswith("# UPDATED:"):
                stamp = line.split(":", 1)[1].strip()
                continue
            fields = line.split(",")
            if len(fields) >= 2 and fields[0] in {"DOMAIN", "DOMAIN-SUFFIX"}:
                domains.append(fields[1].strip().lower())
        available[service] = domains
        if stamp:
            updated[service] = stamp
    return available, updated


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--since", help="Local ISO date/time, defaults to the last 24 hours")
    parser.add_argument("--offline", action="store_true", help="Skip upstream downloads")
    parser.add_argument("--no-sync", action="store_true", help="Do not pull new logs from the local device")
    parser.add_argument("--top", type=int, default=25, help="How many hosts to list per section")
    args = parser.parse_args()

    now = datetime.now()
    since = datetime.fromisoformat(args.since) if args.since else now - timedelta(days=1)
    config_path = ROOT / "dist/go1f-surf.conf"
    if not config_path.exists():
        raise SystemExit("Build the config first: python3 scripts/build.py")
    config_text = config_path.read_text(encoding="utf-8")
    rules = load(config_text)

    pulled = None if args.no_sync else sync()
    if pulled:
        for row in pulled["failed"]:
            print(f"log sync failed for {row['name']}: {row['error']}", file=sys.stderr)
    proxy, dns, errors = read_logs(log_paths(default_log_directories()), since)
    latest = max((stamp for _, _, stamp in proxy), default=None)

    counts = collections.Counter()
    proxy_rules = 0
    for raw in config_text.splitlines():
        if raw.startswith("DOMAIN-SUFFIX,cn,DIRECT"):
            counts["exceptions"] += 1
        elif raw.endswith(",REJECT"):
            counts["ads"] += 1
        elif raw.endswith(",PROXY"):
            proxy_rules += 1

    observed_hosts = collections.Counter(host for host, _, _ in proxy)
    domestic = known_domestic()
    historical = previous_proxy_hosts(ROOT / ".private/performance", since.isoformat())

    fallthrough = collections.Counter()
    for host, _, _ in proxy:
        if re.fullmatch(r"[0-9a-f:.]+", host):
            continue
        if match(rules, host)[0] == "FINAL":
            fallthrough[host] += 1
    fallthrough_rows = []
    for host, count in fallthrough.most_common(args.top * 4):
        fallthrough_rows.append({
            "host": host,
            "connections": count,
            "previously_proxied": historical.get(host, 0),
            "known_domestic": is_domestic(host, domestic),
            "now": policy_for(rules, host),
        })

    proxied = collections.Counter()
    for host, result, _ in proxy:
        if "PROXY" in result.upper() and rule_name(result).upper() != "FINAL":
            proxied[host] += 1

    queried = collections.Counter(host for host, _, _, _ in dns)
    unresolved = [
        {"host": host, "dns_queries": count, "connections": observed_hosts.get(host, 0)}
        for host, count in queried.most_common()
        if observed_hosts.get(host, 0) == 0
    ][: args.top]

    manifest = json.loads((ROOT / "tests/upstream-manifest.json").read_text(encoding="utf-8"))
    blocklist = set()
    blocklist_age = None
    for name, url in manifest.get("blocklists", {}).items():
        entries, stamp = fetch_blocklist(url, ROOT / ".private/upstream", args.offline)
        blocklist |= entries
        if stamp:
            try:
                blocklist_age = (now - datetime.strptime(stamp, "%a, %d %b %Y %H:%M:%S %Z").replace(tzinfo=None)).days
            except ValueError:
                pass
        blocklist_name = name
    gaps = []
    for host, count in observed_hosts.items():
        if policy_for(rules, host) == "PROXY":
            continue
        base = blocked_base(host, blocklist)
        if base:
            gaps.append({
                "host": host, "connections": count, "blocked_by": base,
                "previously_proxied": historical.get(host, 0),
            })
    gaps.sort(key=lambda row: -row["connections"])
    upstream, upstream_updated = fetch_upstream(manifest, ROOT / ".private/upstream", args.offline)
    stale = []
    for service, stamp in upstream_updated.items():
        try:
            age = (now - datetime.fromisoformat(stamp)).days
        except ValueError:
            continue
        if age > 180:
            stale.append({"service": service, "updated": stamp, "age_days": age})
    missing = []
    for service, domains in upstream.items():
        for domain in domains:
            if policy_for(rules, domain) == "PROXY":
                continue
            if domain == "cn" or domain.endswith(".cn") or NOISE.search(domain):
                continue
            seen = observed_hosts.get(domain, 0) + sum(
                count for host, count in observed_hosts.items() if host.endswith("." + domain)
            )
            missing.append({
                "service": service, "domain": domain,
                "observed_connections": seen,
            })
    missing.sort(key=lambda row: (-row["observed_connections"], row["service"], row["domain"]))

    dns_servers = collections.defaultdict(list)
    for _, server, elapsed, _ in dns:
        dns_servers[server].append(elapsed)
    dns_summary = {}
    for server, samples in sorted(dns_servers.items()):
        samples.sort()
        dns_summary[server] = {
            "count": len(samples),
            "median_ms": samples[len(samples) // 2],
            "p95_ms": samples[min(len(samples) - 1, int(len(samples) * 0.95))],
            "over_1000_ms": sum(value > 1000 for value in samples),
        }

    device = device_state()
    if pulled is not None:
        device["logs_synced"] = len(pulled["synced"])
        device["logs_source"] = pulled["source"]

    actions = []
    if pulled and pulled.get("unreadable"):
        actions.append(
            "读不到设备日志目录（macOS TCC）：给 DeepSeek Harness 开「完全磁盘访问权限」后重启它"
        )
    if device.get("config_is_current") is False:
        actions.append(
            "设备还在旧配置：打开 Shadowrocket 更新 go1f-surf 配置后重新连接"
        )
    if latest is None:
        actions.append("没有新日志：从手机复制 Logs 目录到 .private/Logs 后再跑一次")
    elif (now - latest).total_seconds() > 36 * 3600:
        actions.append(f"日志已 {(now - latest).total_seconds() / 3600:.0f} 小时未更新，先同步设备日志")
    for row in fallthrough_rows[:3]:
        if row["previously_proxied"] and not row["known_domestic"]:
            actions.append(f"回归关注：{row['host']} 之前走代理，现在落到默认直连")
    for row in missing[:10]:
        if row["observed_connections"]:
            actions.append(f"上游新增候选：{row['service']} 的 {row['domain']}（近期 {row['observed_connections']} 次连接）")
    if stale:
        oldest = max(row["age_days"] for row in stale)
        actions.append(
            f"上游集陈旧：{len(stale)}/{len(upstream)} 个超过 180 天，最旧 {oldest} 天；"
            "只能当结构参考，真实信号以设备日志为准"
        )
    for row in gaps[:5]:
        actions.append(
            f"GFW 收录、当前直连：{row['host']}（{row['connections']} 次，命中 {row['blocked_by']}）。"
            "大陆网络下会打不开，优先补进 rules/proxy.list"
        )
    for server, row in dns_summary.items():
        if row["count"] >= 20 and row["p95_ms"] > 800:
            actions.append(f"DNS p95 偏高：{server} {row['p95_ms']:.0f} ms")

    report = {
        "generated_at": now.astimezone().isoformat(),
        "window_since": since.isoformat(),
        "config": {
            "bytes": len(config_text.encode("utf-8")),
            "rule_lines": len([line for line in config_text.splitlines() if line and not line.startswith("#")]),
            "proxy_rules": proxy_rules,
            "ad_rules": counts["ads"],
            "final": rules[-1][2],
        },
        "logs": {
            "records": len(proxy),
            "dns_records": len(dns),
            "latest_record": latest.astimezone().isoformat() if latest else None,
            "latest_age_hours": round((now - latest).total_seconds() / 3600, 1) if latest else None,
            "unreadable": errors,
        },
        "routing": {
            "proxied_hosts": len(proxied),
            "fallthrough_hosts": len(fallthrough),
            "fallthrough": fallthrough_rows,
            "queried_without_connection": unresolved,
        },
        "upstream": {
            "services_checked": len(upstream),
            "missing_domains": len(missing),
            "missing": missing[: args.top * 2],
            "stale_sources": stale,
        },
        "blocklist": {
            "source": blocklist_name if blocklist else None,
            "entries": len(blocklist),
            "age_days": blocklist_age,
            "gaps": gaps[: args.top * 2],
        },
        "device": device,
        "dns": dns_summary,
        "actions": actions,
    }

    output_dir = ROOT / ".private/performance"
    output_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
    stamp = now.strftime("%Y%m%d-%H%M%S")
    archive = output_dir / f"daily-report-{stamp}.json"
    archive.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    archive.chmod(0o600)
    latest_path = output_dir / "daily-report-latest.json"
    latest_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    if pulled is not None:
        print(f"pulled {len(pulled['synced'])} log database(s) from {pulled['device']}")
    print(f"config: {report['config']['bytes']} bytes, {proxy_rules} proxy rules, FINAL {rules[-1][2]}")
    print(f"logs: {len(proxy)} connections / {len(dns)} DNS records since {since.isoformat()}")
    print(f"fallthrough hosts: {len(fallthrough)} | proxied hosts: {len(proxied)} | "
          f"upstream misses: {len(missing)} | blocklist gaps: {len(gaps)}")
    for action in actions:
        print(f"- {action}")
    print(f"report: {archive}")


if __name__ == "__main__":
    main()
