#!/usr/bin/env python3
"""Evaluate a built Shadowrocket config the way the client matches rules."""
import fnmatch
import ipaddress


def load(config_text):
    """Return ordered (kind, value, policy, raw) tuples from the [Rule] section."""
    rules = []
    in_rules = False
    for line in config_text.splitlines():
        stripped = line.strip()
        if stripped.startswith("["):
            in_rules = stripped == "[Rule]"
            continue
        if not in_rules or not stripped or stripped.startswith("#"):
            continue
        fields = [field.strip() for field in stripped.split(",")]
        kind = fields[0].upper()
        if kind == "FINAL":
            rules.append((kind, "", fields[1].upper(), stripped))
        elif kind in {"AND", "OR", "NOT"}:
            rules.append((kind, "", fields[-1].upper(), stripped))
        else:
            rules.append((kind, fields[1], fields[2].upper(), stripped))
    if not rules or rules[-1][0] != "FINAL":
        raise ValueError("config has no trailing FINAL rule")
    return rules


def match(rules, host):
    """Return the first rule that matches a hostname."""
    host = host.lower().rstrip(".")
    for rule in rules:
        kind, value = rule[0], rule[1]
        if kind == "DOMAIN" and host == value:
            return rule
        if kind == "DOMAIN-SUFFIX" and (host == value or host.endswith("." + value)):
            return rule
        if kind == "DOMAIN-WILDCARD" and fnmatch.fnmatchcase(host, value):
            return rule
        if kind == "FINAL":
            return rule
    raise ValueError("unreachable")


def policy_for(rules, host):
    """Effective policy for a hostname, mirroring top-to-bottom matching."""
    return match(rules, host)[2]


def policy_for_address(rules, address):
    """Effective policy for a bare IP address."""
    ip = ipaddress.ip_address(address)
    for kind, value, policy, _ in rules:
        if kind in {"IP-CIDR", "IP-CIDR6"} and ip in ipaddress.ip_network(value, strict=False):
            return policy
        if kind == "FINAL":
            return policy
    raise ValueError("unreachable")
