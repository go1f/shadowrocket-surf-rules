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


if __name__ == '__main__':
    main()
