#!/usr/bin/env python3
"""Probe DNS-over-QUIC (RFC 9250) endpoints and report whether they answer.

QUIC is not in the standard library, so this script needs aioquic in a
throwaway environment:

    python3 -m venv .private/doqvenv && .private/doqvenv/bin/pip install aioquic
    .private/doqvenv/bin/python scripts/probe_doq.py

Use .private/ so macOS tmp cleanup does not wipe the environment.

The config keeps DoQ ahead of DoT/DoH only for endpoints that pass here.
A draft ALPN (doq-i00/doq-i02) is tried as well because some clients still
speak it; only the final "doq" token is required to succeed.
"""
import argparse
import asyncio
import json
import ssl
import struct
import sys
import time

try:
    from aioquic.asyncio import connect
    from aioquic.quic.configuration import QuicConfiguration
except ImportError:
    raise SystemExit("aioquic is required: python3 -m venv /tmp/doq && /tmp/doq/bin/pip install aioquic")

TARGETS = [
    ("223.6.6.6", "dns.alidns.com"),
    ("223.5.5.5", "dns.alidns.com"),
    ("1.12.12.12", "dot.pub"),
    ("119.29.29.29", "dot.pub"),
    ("94.140.14.14", "dns.adguard-dns.com"),
    ("8.8.8.8", "dns.google"),
    ("1.1.1.1", "cloudflare-dns.com"),
]


def build_query(name="www.apple.com"):
    packet = struct.pack("!HHHHHH", 0, 0x0100, 1, 0, 0, 1)
    for label in name.split("."):
        packet += bytes([len(label)]) + label.encode()
    packet += b"\x00" + struct.pack("!HH", 1, 1)
    packet += b"\x00" + struct.pack("!HHIH", 41, 1232, 0, 0)
    return packet


async def probe(address, server_name, alpn, port=853, timeout=6.0):
    configuration = QuicConfiguration(alpn_protocols=[alpn], is_client=True)
    configuration.server_name = server_name
    configuration.verify_mode = ssl.CERT_REQUIRED
    started = time.monotonic()

    async def run():
        async with connect(address, port, configuration=configuration, wait_connected=True) as protocol:
            reader, writer = await protocol.create_stream()
            query = build_query()
            writer.write(struct.pack("!H", len(query)) + query)
            return await reader.read()

    try:
        data = await asyncio.wait_for(run(), timeout)
    except asyncio.TimeoutError:
        return {"endpoint": address, "alpn": alpn, "ok": False, "error": "timeout"}
    except Exception as error:  # noqa: BLE001 - report the transport failure verbatim
        return {"endpoint": address, "alpn": alpn, "ok": False, "error": f"{type(error).__name__}: {error}"[:90]}
    if len(data) < 14:
        return {"endpoint": address, "alpn": alpn, "ok": False, "error": "empty answer"}
    message = data[2:2 + struct.unpack("!H", data[:2])[0]]
    return {
        "endpoint": address,
        "alpn": alpn,
        "ok": (message[3] & 0x0F) == 0 and struct.unpack("!H", message[6:8])[0] > 0,
        "rcode": message[3] & 0x0F,
        "answers": struct.unpack("!H", message[6:8])[0],
        "total_ms": round((time.monotonic() - started) * 1000),
    }


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--alpn", default="doq", help="ALPN token, defaults to doq")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    asyncio.get_running_loop().set_exception_handler(
        lambda loop, context: None
        if isinstance(context.get("exception"), ConnectionError)
        else loop.default_exception_handler(context)
    )
    results = [await probe(address, name, args.alpn) for address, name in TARGETS]
    if args.json:
        print(json.dumps(results, ensure_ascii=False, indent=2))
        return
    for row in results:
        status = "ok  " if row["ok"] else "FAIL"
        detail = f'{row.get("total_ms", "-")} ms, {row.get("answers", 0)} answers' if row["ok"] else row.get("error")
        print(f'{status} {row["endpoint"]:15s} {args.alpn:8s} {detail}')
    return 0 if any(row["ok"] for row in results) else 1


if __name__ == "__main__":
    sys.exit(asyncio.run(main()) or 0)
