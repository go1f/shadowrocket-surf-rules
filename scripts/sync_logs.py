#!/usr/bin/env python3
"""Pull Shadowrocket logs from the local device and report its active config.

Shadowrocket on macOS keeps its SQLite logs inside the sandboxed group
container. The newest records sit in the -wal file, so copying only the .db
loses them. This script snapshots each database through SQLite's backup API,
which is consistent while the app keeps writing, and writes the copy into the
git-ignored .private directory.

The device state helper reports which config is active and when it was last
compiled, so a daily run can tell whether the phone/Mac is behind the build.
"""
import argparse
import json
import os
import plistlib
import sqlite3
import sys
from datetime import datetime
from pathlib import Path
from tempfile import NamedTemporaryFile

ROOT = Path(__file__).resolve().parents[1]
CONTAINERS = {
    "mac": Path.home() / "Library/Group Containers/group.com.liguangming.Shadowrocket",
}
PREF_FILE = "Library/Preferences/group.com.liguangming.Shadowrocket.plist"


def source_directory(name):
    container = CONTAINERS.get(name)
    if container is None or not container.is_dir():
        raise SystemExit(f"Shadowrocket container not found for {name}: {container}")
    return container / "Library/Caches/Logs"


def snapshot(database, destination):
    """Copy a live SQLite database through the backup API, including the WAL."""
    with NamedTemporaryFile(dir=destination.parent, suffix=".db", delete=False) as temporary:
        temporary_path = Path(temporary.name)
    try:
        with sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True, timeout=5) as source:
            with sqlite3.connect(temporary_path) as target:
                source.backup(target)
                # Leave the copy in rollback-journal mode so it can be opened
                # read-only later without recreating a -shm sidecar.
                target.execute("PRAGMA journal_mode=DELETE")
        temporary_path.chmod(0o600)
        temporary_path.replace(destination)
        # The backup already contains WAL content; a stale sidecar from an older
        # copy would make SQLite replay a mismatched log, so drop both.
        for suffix in ("-wal", "-shm"):
            destination.with_name(destination.name + suffix).unlink(missing_ok=True)
    finally:
        temporary_path.unlink(missing_ok=True)


def sync(device="mac", destination=None):
    """Snapshot every log database; unchanged files cost little at this size."""
    destination = Path(destination) if destination else ROOT / ".private" / "Logs"
    destination.mkdir(parents=True, exist_ok=True, mode=0o700)
    source = source_directory(device)
    try:
        names = sorted(entry.name for entry in os.scandir(source) if entry.name.endswith(".db"))
    except PermissionError as error:
        # macOS TCC: a host app without Full Disk Access sees the directory but
        # cannot list it. Say so instead of reporting "0 databases synced".
        return {
            "device": device,
            "source": str(source),
            "destination": str(destination),
            "synced": [],
            "failed": [],
            "unreadable": True,
            "error": f"cannot read {source}: {error.strerror or error}",
        }
    synced, failed = [], []
    for name in names:
        database = source / name
        try:
            snapshot(database, destination / database.name)
        except (OSError, sqlite3.Error) as error:
            failed.append({"name": database.name, "error": str(error)})
            continue
        synced.append(database.name)
    return {
        "device": device,
        "source": str(source),
        "destination": str(destination),
        "synced": synced,
        "failed": failed,
        "unreadable": False,
    }


def device_state(device="mac", built=None):
    """Report the active config, routing mode and last compile time."""
    container = CONTAINERS[device]
    state = {"device": device, "available": container.is_dir()}
    if not state["available"]:
        return state
    try:
        with open(container / PREF_FILE, "rb") as handle:
            preferences = plistlib.load(handle)
    except (OSError, plistlib.InvalidFileException):
        preferences = {}
    state["routing"] = preferences.get("group.com.liguangming.GlobalRoutingMethod")
    state["server"] = preferences.get("group.com.liguangming.SelectedServerName")
    state["config_name"] = preferences.get("group.com.liguangming.CurrentRuleFileName")
    compiled = None
    name = state["config_name"]
    if name:
        compiled = container / f"{name}.rule"
    if compiled and compiled.exists():
        state["compiled_at"] = datetime.fromtimestamp(compiled.stat().st_mtime).astimezone().isoformat()
        state["compiled_bytes"] = compiled.stat().st_size
    sources = [ROOT / "config/surf.conf.in", *sorted((ROOT / "rules").glob("*.list"))]
    newest = max((path.stat().st_mtime for path in sources if path.exists()), default=0)
    if built:
        newest = max(newest, Path(built).stat().st_mtime)
    if compiled and compiled.exists() and newest:
        # Compare against the rule sources, not the generated dist file: a rebuild
        # with unchanged content must not look like a pending device update.
        state["config_is_current"] = newest <= compiled.stat().st_mtime
        state["source_changed_at"] = datetime.fromtimestamp(newest).astimezone().isoformat()
        if not state["config_is_current"]:
            state["device_behind_seconds"] = round(compiled.stat().st_mtime - newest)
    return state


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", default="mac", choices=sorted(CONTAINERS))
    parser.add_argument("--dest", help="Destination directory, defaults to .private/Logs")
    parser.add_argument("--json", action="store_true", help="Print the result as JSON")
    args = parser.parse_args()
    result = sync(args.device, args.dest)
    result["state"] = device_state(args.device)
    if result.get("unreadable"):
        print(f"cannot read device logs: {result['error']}", file=sys.stderr)
        print("grant Full Disk Access to the host app in System Settings > Privacy & Security", file=sys.stderr)
    if args.json:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return
    print(f"source: {result['source']}")
    print(f"synced {len(result['synced'])} / failed {len(result['failed'])}")
    for row in result["failed"]:
        print(f"  failed: {row['name']}: {row['error']}", file=sys.stderr)
    state = result["state"]
    print(f"routing: {state.get('routing')} | server: {state.get('server')} | config: {state.get('config_name')}")
    if "compiled_at" in state:
        print(f"config compiled at: {state['compiled_at']}")
    if "config_is_current" in state:
        print(f"device runs the current rules: {state['config_is_current']}"
              + ("" if state["config_is_current"] else f" (rules changed {state['device_behind_seconds'] * -1}s after the device compiled)"))


if __name__ == "__main__":
    main()
