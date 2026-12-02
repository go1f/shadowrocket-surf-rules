#!/usr/bin/env python3
"""Measure public DNS and web endpoints over the current network path."""
import argparse
import base64
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
from pathlib import Path
import socket
import ssl
import struct
import subprocess
import time

ROOT = Path(__file__).resolve().parents[1]
DNS = [
    ('https', '120.53.53.53'), ('https', '223.6.6.6'), ('https', '1.12.12.12'),
    ('tls', '223.6.6.6'), ('tls', '120.53.53.53'),
    ('tls', '1.1.1.1'), ('tls', '9.9.9.9'),
]
WEB = ['https://www.apple.com/', 'https://www.google.com/generate_204', 'https://chatgpt.com/']


def receive(sock, size):
    result = b''
    while len(result) < size:
        chunk = sock.recv(size - len(result))
        if not chunk:
            raise EOFError('Truncated DNS response')
        result += chunk
    return result


def dns_query(item):
    scheme, address, host = item
    packet = struct.pack('!6H', 1234, 256, 1, 0, 0, 0)
    packet += b''.join(bytes([len(label)]) + label.encode() for label in host.split('.'))
    packet += b'\0' + struct.pack('!HH', 1, 1)
    start = time.monotonic()
    error = None
    response = b''
    try:
        if scheme == 'tls':
            with socket.create_connection((address, 853), timeout=5) as raw:
                with ssl.create_default_context().wrap_socket(raw, server_hostname=address) as sock:
                    sock.sendall(struct.pack('!H', len(packet)) + packet)
                    response = receive(sock, struct.unpack('!H', receive(sock, 2))[0])
        else:
            encoded = base64.urlsafe_b64encode(packet).decode().rstrip('=')
            process = subprocess.run([
                'curl', '--noproxy', '*', '--silent', '--show-error', '--fail',
                '--max-time', '5', '--header', 'accept: application/dns-message',
                f'https://{address}/dns-query?dns={encoded}',
            ], capture_output=True, timeout=7)
            if process.returncode:
                error = f'curl exit {process.returncode}'
            response = process.stdout
    except (OSError, EOFError, subprocess.TimeoutExpired) as exc:
        error = type(exc).__name__
    valid = (len(response) >= 12 and response[:2] == packet[:2]
             and bool(response[2] & 128) and response[3] & 15 == 0
             and int.from_bytes(response[6:8], 'big') > 0)
    return {'endpoint': f'{scheme}://{address}', 'query': host, 'ok': bool(valid) and error is None,
            'ms': round((time.monotonic() - start) * 1000, 2), 'error': error}


def web_queries(url):
    command = ['curl', '--noproxy', '*', '--silent', '--show-error',
               '--max-time', '12', '--write-out', '%{json}\n']
    for _ in range(3):
        command.extend(['--output', '/dev/null', url])
    try:
        process = subprocess.run(command, capture_output=True, text=True, timeout=40)
    except (OSError, subprocess.TimeoutExpired) as exc:
        return {'url': url, 'samples': [], 'error': type(exc).__name__}
    samples = []
    for line in process.stdout.splitlines():
        try:
            result = json.loads(line)
        except json.JSONDecodeError:
            return {'url': url, 'samples': samples, 'error': 'Invalid curl timing output'}
        samples.append({key: result.get(key) for key in (
            'http_code', 'exitcode', 'time_namelookup', 'time_connect', 'time_appconnect',
            'time_starttransfer', 'time_total', 'num_connects',
        )})
    return {'url': url, 'samples': samples, 'process_exit': process.returncode}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--rounds', type=int, default=3, choices=range(1, 11))
    args = parser.parse_args()
    items = [(scheme, ip, host) for _ in range(args.rounds)
             for host in ('www.baidu.com', 'www.google.com') for scheme, ip in DNS]
    with ThreadPoolExecutor(max_workers=7) as pool:
        dns = list(pool.map(dns_query, items))
    with ThreadPoolExecutor(max_workers=3) as pool:
        web = list(pool.map(web_queries, WEB))
    now = datetime.now().astimezone()
    report = {
        'created': now.isoformat(),
        'path': 'Current OS routes, including any VPN. --noproxy bypasses curl proxy settings only.',
        'limitations': 'DNS uses fresh TLS connections. Web performs three serial requests and may reuse connections. Web HTTP status is recorded separately from transport success.',
        'dns': dns, 'web': web,
    }
    output = ROOT / '.private/performance'
    output.mkdir(parents=True, exist_ok=True)
    path = output / f'network-{now.strftime("%Y%m%d-%H%M%S")}.json'
    path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n')
    path.chmod(0o600)
    for scheme, address in DNS:
        rows = [row for row in dns if row['endpoint'] == f'{scheme}://{address}']
        print(f'{scheme}://{address}: {sum(row["ok"] for row in rows)}/{len(rows)} successful')
    for row in web:
        print(row['url'], [(item['http_code'], item['time_total']) for item in row['samples']])
    print(f'Local report: {path}')


if __name__ == '__main__':
    main()
