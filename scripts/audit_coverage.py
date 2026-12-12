#!/usr/bin/env python3
"""Report effective routing for the domestic website and app corpora.

The default policy is direct, so this audit now answers a narrower question:
does any domestic host accidentally fall into the proxy list? It also keeps the
history comparison between local logs and the current config.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.router import load, policy_for  # noqa: E402


def main():
    config = (ROOT / "dist/go1f-surf.conf").read_text(encoding="utf-8")
    rules = load(config)
    corpus = json.loads((ROOT / "tests/chinaz-coverage.json").read_text(encoding="utf-8"))
    rows = [{**row, "policy": policy_for(rules, row["domain"])} for row in corpus["rows"]]
    report = {"source": corpus["source"], "method": corpus["method"], "rows": rows}
    output = ROOT / ".private/performance/website-coverage.json"
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")

    print(f"Listed positions: {len(rows)}; distinct hosts: {len(set(row['domain'] for row in rows))}")
    print(f"DIRECT positions: {sum(row['policy'] == 'DIRECT' for row in rows)}")
    proxied = sorted({(row["domain"], row["policy"]) for row in rows if row["policy"] != "DIRECT"})
    print("Domestic hosts that would use a non-direct policy:")
    for host, policy in proxied:
        print(" ", host, policy)

    inventory = json.loads((ROOT / "tests/app-services.json").read_text(encoding="utf-8"))
    app_rows = [
        {"name": app["name"], "hosts": [
            {"host": host, "policy": policy_for(rules, host)} for host in app["hosts"]
        ]} for app in inventory["apps"]
    ]
    app_output = output.with_name("app-coverage.json")
    app_output.write_text(json.dumps({
        "status": inventory["status"], "references": inventory["references"], "apps": app_rows,
    }, ensure_ascii=False, indent=2) + "\n")
    proxied_apps = [(app["name"], host["host"]) for app in app_rows for host in app["hosts"]
                    if host["policy"] != "DIRECT"]
    print(f"Provisional app inventory: {len(app_rows)} apps; hosts routed away from direct: {proxied_apps}")

    log_path = output.with_name("latest-log-summary.json")
    if log_path.exists():
        logs = json.loads(log_path.read_text())
        comparisons = [
            {"host": host, "historical_proxy_requests": count,
             "current_config_policy": policy_for(rules, host)}
            for host, count in logs["proxy_hosts"]
        ]
        comparison_path = output.with_name("log-routing-audit.json")
        comparison_path.write_text(json.dumps({
            "log_generated_at": logs["generated_at"],
            "latest_log_record": logs["latest_record_local"],
            "scope": "Domain-rule prediction against the built config. IP/ASN/GeoIP and device state are not evaluated.",
            "hosts": comparisons,
        }, ensure_ascii=False, indent=2) + "\n")
        comparison_path.chmod(0o600)
        still_proxied = sum(row["current_config_policy"] == "PROXY" for row in comparisons)
        print(f"Historically proxied hosts still matching PROXY: {still_proxied}/{len(comparisons)}")
        print(f"Log routing comparison: {comparison_path}")

    print(f"Local report: {output}")


if __name__ == "__main__":
    main()
