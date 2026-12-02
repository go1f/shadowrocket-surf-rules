#!/usr/bin/env python3
"""Report effective domain routing for the source-attributed website corpus."""
import fnmatch
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def domain_policy(host, rules):
    for fields in rules:
        if len(fields) != 3:
            continue
        kind, domain, policy = fields
        matches = (
            (kind == 'DOMAIN' and host == domain)
            or (kind == 'DOMAIN-SUFFIX' and (host == domain or host.endswith('.' + domain)))
            or (kind == 'DOMAIN-WILDCARD' and fnmatch.fnmatchcase(host, domain))
        )
        if matches:
            return policy
    return 'PROXY'


def main():
    config = (ROOT / 'dist/go1f-surf.conf').read_text()
    rules = [line.split(',') for line in config.splitlines()]
    corpus = json.loads((ROOT / 'tests/chinaz-coverage.json').read_text())
    rows = [{**row, 'policy': domain_policy(row['domain'], rules)} for row in corpus['rows']]
    report = {'source': corpus['source'], 'method': corpus['method'], 'rows': rows}
    output = ROOT / '.private/performance/website-coverage.json'
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    print(f'Listed positions: {len(rows)}; distinct hosts: {len(set(row["domain"] for row in rows))}')
    print(f'DIRECT positions: {sum(row["policy"] == "DIRECT" for row in rows)}')
    print('Remaining hosts and policies:')
    for host, policy in sorted({(row['domain'], row['policy']) for row in rows if row['policy'] != 'DIRECT'}):
        print(host, policy)
    print(f'Local report: {output}')
    inventory = json.loads((ROOT / 'tests/app-services.json').read_text())
    app_rows = [
        {'name': app['name'], 'hosts': [
            {'host': host, 'policy': domain_policy(host, rules)} for host in app['hosts']
        ]} for app in inventory['apps']
    ]
    app_output = output.with_name('app-coverage.json')
    app_output.write_text(json.dumps({
        'status': inventory['status'], 'references': inventory['references'], 'apps': app_rows,
    }, ensure_ascii=False, indent=2) + '\n')
    missing = [(app['name'], host['host']) for app in app_rows for host in app['hosts']
               if host['policy'] != 'DIRECT']
    print(f'Provisional app inventory: {len(app_rows)} apps; unresolved hosts: {missing}')
    log_path = output.with_name('latest-log-summary.json')
    if log_path.exists():
        logs = json.loads(log_path.read_text())
        comparisons = [
            {'host': host, 'historical_proxy_requests': count,
             'current_config_policy': domain_policy(host, rules)}
            for host, count in logs['proxy_hosts']
        ]
        comparison_path = output.with_name('log-routing-audit.json')
        comparison_path.write_text(json.dumps({
            'log_generated_at': logs['generated_at'],
            'latest_log_record': logs['latest_record_local'],
            'scope': 'Domain-rule prediction against the built config. IP/ASN/GeoIP, modules and active device state are not evaluated. DIRECT here does not prove runtime performance.',
            'hosts': comparisons,
        }, ensure_ascii=False, indent=2) + '\n')
        comparison_path.chmod(0o600)
        corrected = sum(row['current_config_policy'] == 'DIRECT' for row in comparisons)
        print(f'Historically proxied hosts now matching DIRECT: {corrected}/{len(comparisons)}')
        print(f'Log routing comparison: {comparison_path}')


if __name__ == '__main__':
    main()
