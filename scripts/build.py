#!/usr/bin/env python3
"""Compose the public Shadowrocket config from the template and rule lists.

Every rule list stays plain text so a daily review can diff it. The builder is
the only place that knows the order and the policy of a section, and it fails
closed on malformed rules, duplicates, and rules that contradict each other.
"""
import fnmatch
import ipaddress
import re
from pathlib import Path
from tempfile import NamedTemporaryFile


ROOT = Path(__file__).resolve().parents[1]
DOMAIN = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)*[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
WILDCARD = re.compile(r"[a-z0-9*][a-z0-9.*-]*")
OPTIONS = {"no-resolve", "extended-matching", "dns-failed", "pre-matching"}
DOMAIN_KINDS = {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-WILDCARD"}
ADDRESS_KINDS = {"IP-CIDR", "IP-CIDR6"}
OTHER_KINDS = {"GEOIP", "IP-ASN"}
POLICIES = {"DIRECT", "PROXY", "REJECT", "REJECT-NO-DROP"}

SECTIONS = (
    ("exceptions", "EXCEPTION_RULES", "DIRECT", 100),
    ("ads", "AD_RULES", "REJECT", 500),
    ("proxy", "PROXY_RULES", "PROXY", 400),
    ("system", "SYSTEM_RULES", "DIRECT", 100),
)


def split_fields(line):
    """Split a rule line without breaking the parentheses of logical rules."""
    if not line.startswith(("AND,", "OR,", "NOT,")):
        return [field.strip() for field in line.split(",")]
    kind, separator, rest = line.partition(",((")
    if not separator:
        raise ValueError("logical rule has no expression")
    expression = "((" + rest
    depth = 0
    for index, character in enumerate(expression):
        if character == "(":
            depth += 1
        elif character == ")":
            depth -= 1
            if depth == 0:
                if expression[index + 1 :].strip():
                    raise ValueError("trailing data after logical expression")
                return [kind.strip().upper(), expression]
    raise ValueError("unbalanced logical rule")


def validate(kind, fields, origin):
    if kind in {"AND", "OR", "NOT"}:
        if len(fields) != 2 or not re.fullmatch(
            r"\(\([A-Z-]+,[^()]+\)(,\([A-Z-]+,[^()]+\))+\)", fields[1]
        ):
            raise ValueError(f"{origin}: unsupported logical expression")
        return
    value = fields[1]
    if kind in DOMAIN_KINDS:
        if len(fields) != 2:
            raise ValueError(f"{origin}: {kind} takes exactly one value")
        if kind == "DOMAIN-SUFFIX" or kind == "DOMAIN":
            if not DOMAIN.fullmatch(value):
                raise ValueError(f"{origin}: invalid domain {value}")
        elif not WILDCARD.fullmatch(value) or "*" not in value:
            raise ValueError(f"{origin}: invalid wildcard {value}")
    elif kind in ADDRESS_KINDS:
        try:
            ipaddress.ip_network(value, strict=False)
        except ValueError as error:
            raise ValueError(f"{origin}: invalid network {value}") from error
        for option in fields[2:]:
            if option not in OPTIONS:
                raise ValueError(f"{origin}: unsupported option {option}")
    elif kind in OTHER_KINDS:
        if len(fields) != 2 or not value:
            raise ValueError(f"{origin}: {kind} takes exactly one value")
    else:
        raise ValueError(f"{origin}: unsupported rule kind {kind}")


def render(fields, policy):
    """Build the final rule line, inserting the policy before IP options."""
    kind = fields[0]
    if kind in ADDRESS_KINDS:
        return ",".join(fields[:2] + [policy] + fields[2:])
    return ",".join(fields + [policy])


def read_section(path, policy, limit):
    rules = []
    for number, raw in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        origin = f"{path.name}:{number}"
        fields = split_fields(line)
        kind = fields[0].upper()
        validate(kind, fields, origin)
        rules.append((render(fields, policy), kind, fields[1]))
    if not rules:
        raise ValueError(f"{path.name}: section is empty")
    if len(rules) > limit:
        raise ValueError(f"{path.name}: {len(rules)} rules exceed the budget of {limit}")
    return rules


def domain_of(kind, value):
    return (kind, value) if kind in DOMAIN_KINDS else None


def reaches(rule, host):
    """True when a domain rule matches the host."""
    kind, value = rule
    if kind == "DOMAIN":
        return host == value
    if kind == "DOMAIN-SUFFIX":
        return host == value or host.endswith("." + value)
    return fnmatch.fnmatchcase(host, value)


def read_all(root):
    sections = {}
    for name, _, policy, limit in SECTIONS:
        sections[name] = read_section(root / f"rules/{name}.list", policy, limit)

    protected = []
    for name in ("exceptions", "proxy", "system"):
        for rule, kind, value in sections[name]:
            domain = domain_of(kind, value)
            if domain:
                protected.append((name, rule, domain))

    for rule, kind, value in sections["ads"]:
        domain = domain_of(kind, value)
        if kind != "DOMAIN":
            raise ValueError(f"ad rule must name one exact host, not a domain: {rule}")
        if domain[1] == "cn" or domain[1].endswith(".cn"):
            raise ValueError(f"ad rule cannot be reached because .cn is always direct: {rule}")
        for name, other_rule, other in protected:
            if domain[1] == other[1]:
                raise ValueError(f"ad rule {rule} targets a {name} service host {other_rule}")

    # Rules are matched top to bottom. An earlier domain rule that reaches a
    # later section's host makes that later rule dead, so refuse to build.
    ordered = [name for name, _, _, _ in SECTIONS]
    for index, earlier in enumerate(ordered):
        for later in ordered[index + 1 :]:
            for rule, kind, value in sections[earlier]:
                domain = domain_of(kind, value)
                if not domain:
                    continue
                for other_rule, other_kind, other_value in sections[later]:
                    other = domain_of(other_kind, other_value)
                    if other and reaches(domain, other[1]):
                        raise ValueError(
                            f"{earlier} rule {rule} makes {later} rule {other_rule} unreachable"
                        )

    everything = {}
    for name, _, _, _ in SECTIONS:
        for rule, _, _ in sections[name]:
            if rule in everything:
                raise ValueError(f"duplicate rule {rule} in {everything[rule]} and {name}")
            everything[rule] = name
    return sections


def write_file(path, content):
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        temp.write(content)
    temporary_path = Path(temp.name)
    try:
        temporary_path.chmod(0o644)
        temporary_path.replace(path)
    finally:
        temporary_path.unlink(missing_ok=True)


def build_public(root, output):
    template = (root / "config/surf.conf.in").read_text(encoding="utf-8")
    sections = read_all(root)
    config = template
    for name, placeholder, _, _ in SECTIONS:
        marker = "{{" + placeholder + "}}"
        if config.count(marker) != 1:
            raise ValueError(f"template needs exactly one {marker}")
        config = config.replace(marker, "\n".join(rule for rule, _, _ in sections[name]))
    if "{{" in config:
        raise ValueError("template has an unfilled placeholder")
    if len(config.encode("utf-8")) > 64 * 1024:
        raise ValueError("config exceeds 64 KiB")
    fallback_direct = read_section(root / "rules/proxy-fallback-direct.list", "DIRECT", 100)
    proxy_config = config.replace(
        "# 5 国内 IP 兜底。",
        "# 兜底代理版：香港本地服务直连。\n"
        + "\n".join(rule for rule, _, _ in fallback_direct)
        + "\n\n# 5 国内 IP 兜底。",
        1,
    )
    if proxy_config == config or proxy_config.count("\nFINAL,DIRECT\n") != 1:
        raise ValueError("cannot generate proxy fallback configuration")
    proxy_config = proxy_config.replace("\nFINAL,DIRECT\n", "\nFINAL,PROXY\n", 1)
    proxy_config = proxy_config.replace("# 6 其余全部直连", "# 6 其余全部代理", 1)
    proxy_config = proxy_config.replace(
        "# 默认策略是「直连」：只有 rules/proxy.list 里的外网关键应用走代理。",
        "# 兜底策略是「代理」：未命中前面规则的流量走当前节点。", 1
    )
    proxy_config = proxy_config.replace(
        "# 想临时改成「境外全走代理」，把文件末尾的 FINAL,DIRECT 改成 FINAL,PROXY，\n"
        "# 前面的 GEOIP,CN,DIRECT 和局域网规则会继续保护国内与本地流量。\n", "", 1
    )
    proxy_config = proxy_config.replace("5 国内 IP 兜底  6 其余全部直连", "5 国内 IP 兜底  6 其余全部代理", 1)
    if len(proxy_config.encode("utf-8")) > 64 * 1024:
        raise ValueError("proxy fallback config exceeds 64 KiB")
    assets = {
        "go1f-surf.conf": config,
        "go1f-surf-proxy.conf": proxy_config,
        "ads.list": "\n".join(rule.rsplit(",REJECT", 1)[0] for rule, _, _ in sections["ads"]) + "\n",
    }
    for module in sorted((root / "modules").glob("splash-*.srmodule")):
        assets[f"modules/{module.name}"] = module.read_text(encoding="utf-8")
    for name, content in assets.items():
        write_file(output / name, content)


if __name__ == "__main__":
    try:
        build_public(ROOT, ROOT / "dist")
    except ValueError as error:
        raise SystemExit(f"Build failed: {error}") from error
    print("Built public assets in dist/")
