#!/usr/bin/env python3
"""Summarize local Shadowrocket exports without exposing URL paths or tokens."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import hashlib
import json
import math
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]


def summarize(paths, since):
    dns = defaultdict(list)
    proxy_hosts = Counter()
    seen = set()
    files = []
    errors = []
    latest = None
    count = 0
    for path in sorted(set(paths)):
        try:
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro&immutable=1', uri=True) as connection:
                columns = {row[1] for row in connection.execute('PRAGMA table_info(logging)')}
                if {'server', 'elapsed', 'created'} <= columns:
                    rows = connection.execute('SELECT host,server,elapsed,created FROM logging')
                    kind = 'dns'
                elif {'url', 'result', 'created'} <= columns:
                    rows = connection.execute('SELECT url,result,type,created FROM logging')
                    kind = 'proxy'
                else:
                    continue
                used = 0
                for row in rows:
                    timestamp = datetime.fromisoformat(str(row[3]))
                    if timestamp < since:
                        continue
                    signature = hashlib.sha256(repr((kind, tuple(row))).encode()).digest()
                    if signature in seen:
                        continue
                    seen.add(signature)
                    latest = max(latest or timestamp, timestamp)
                    count += 1
                    used += 1
                    if kind == 'dns':
                        dns[str(row[1])].append(float(row[2]))
                    elif 'PROXY' in str(row[1]).upper():
                        url = str(row[0])
                        host = urlsplit(url if '://' in url else '//' + url).hostname
                        if host:
                            proxy_hosts[host] += 1
                files.append({'name': path.name, 'records_in_window': used})
        except (OSError, sqlite3.Error, ValueError, TypeError):
            errors.append({'name': path.name, 'error': 'unreadable or unsupported export'})
    dns_summary = {}
    for server, samples in sorted(dns.items()):
        samples.sort()
        dns_summary[server] = {
            'count': len(samples),
            'median_ms': samples[len(samples) // 2] if len(samples) % 2 else
                (samples[len(samples) // 2 - 1] + samples[len(samples) // 2]) / 2,
            'p95_ms': samples[math.ceil(len(samples) * .95) - 1],
            'over_1000_ms': sum(value > 1000 for value in samples),
        }
    return {
        'generated_at': datetime.now().astimezone().isoformat(),
        'since_local': since.isoformat(),
        'latest_record_local': latest.isoformat() if latest else None,
        'latest_record_age_seconds': round(
            (datetime.now().astimezone() - latest.astimezone()).total_seconds()
        ) if latest else None,
        'unique_records': count,
        'files': files,
        'errors': errors,
        'dns': dns_summary,
        'proxy_hosts': proxy_hosts.most_common(),
        'limitations': 'Export timestamps use the device local timezone. Proxy exports lack timing and throughput. Hostnames are private local data. DNS logs contain returned queries, not a complete failure count.',
    }


def snapshot_copied_logs():
    """Include WAL records from the directory copied with Finder."""
    source_directory = ROOT / '.private' / 'Logs'
    errors = []
    for path in source_directory.glob('*.db'):
        temporary_path = None
        try:
            with sqlite3.connect(path.resolve().as_uri() + '?mode=ro', uri=True) as source:
                if not source.execute("SELECT name FROM sqlite_master WHERE name='logging'").fetchone():
                    continue
                with NamedTemporaryFile(dir=ROOT / '.private', suffix='.db', delete=False) as temporary:
                    temporary_path = Path(temporary.name)
                with sqlite3.connect(temporary_path) as destination:
                    source.backup(destination)
                temporary_path.chmod(0o600)
                temporary_path.replace(ROOT / '.private' / path.name)
        except (OSError, sqlite3.Error):
            errors.append({'name': path.name, 'error': 'Unable to snapshot copied database'})
        finally:
            if temporary_path is not None:
                temporary_path.unlink(missing_ok=True)
    return errors


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--since', help='Local ISO date/time, defaults to last 24 hours')
    args = parser.parse_args()
    since = datetime.fromisoformat(args.since) if args.since else datetime.now() - timedelta(days=1)
    snapshot_errors = snapshot_copied_logs()
    paths = []
    for directory in (ROOT / 'tests', ROOT / '.private', Path.home() / 'Downloads'):
        for pattern in ('proxy-*.db', 'dns-*.db'):
            paths.extend(directory.glob(pattern))
    result = summarize(paths, since)
    result['copied_logs_directory_present'] = (ROOT / '.private' / 'Logs').is_dir()
    result['snapshot_errors'] = snapshot_errors
    directory = ROOT / '.private' / 'performance'
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    output = directory / 'latest-log-summary.json'
    archive = directory / f'log-summary-{datetime.now().strftime("%Y%m%d-%H%M%S-%f")}.json'
    archive.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    archive.chmod(0o600)
    temporary = output.with_suffix('.tmp')
    temporary.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n')
    temporary.chmod(0o600)
    temporary.replace(output)
    print(f'{result["unique_records"]} unique records since {since.isoformat()}')
    print(f'Latest record: {result["latest_record_local"]}')
    print(f'Latest record age in seconds: {result["latest_record_age_seconds"]}')
    print(f'Archived report: {archive}')
    print(f'Local report: {output}')
    print(f'Unreadable exports: {len(result["errors"])}')
    print(f'Copied logs directory present: {result["copied_logs_directory_present"]}')
    print(f'Snapshot failures: {len(snapshot_errors)}')


if __name__ == '__main__':
    main()
