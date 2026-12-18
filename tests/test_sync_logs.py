import plistlib
import sqlite3
import tempfile
import time
import unittest
from pathlib import Path

from scripts import sync_logs


def make_database(path, rows=("a", "b")):
    connection = sqlite3.connect(path)
    connection.execute("PRAGMA journal_mode=WAL")
    connection.execute("CREATE TABLE logging (url text, created text)")
    connection.executemany("INSERT INTO logging VALUES (?, ?)", [(row, "2026-12-12 00:00:00") for row in rows])
    connection.commit()
    connection.close()


class SyncTests(unittest.TestCase):
    def test_snapshot_keeps_wal_rows_and_opens_read_only(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / "proxy.db"
            destination = Path(directory) / "out" / "proxy.db"
            destination.parent.mkdir()
            make_database(source)
            # A row still only in the WAL is the whole point of the backup API.
            connection = sqlite3.connect(source)
            connection.execute("INSERT INTO logging VALUES ('wal-only', '2026-12-12 00:00:01')")
            connection.commit()
            sync_logs.snapshot(source, destination)
            connection.close()
            copied = sqlite3.connect("file:" + str(destination) + "?mode=ro", uri=True)
            self.assertEqual(copied.execute("SELECT count(*) FROM logging").fetchone()[0], 3)
            self.assertEqual(
                copied.execute("PRAGMA journal_mode").fetchone()[0], "delete"
            )
            self.assertFalse(destination.with_name("proxy.db-wal").exists())
            self.assertFalse(destination.with_name("proxy.db-shm").exists())

    def test_sync_snapshots_every_database(self):
        with tempfile.TemporaryDirectory() as directory:
            container = Path(directory) / "container"
            logs = container / "Library/Caches/Logs"
            logs.mkdir(parents=True)
            make_database(logs / "proxy.db")
            make_database(logs / "dns.db")
            original = sync_logs.CONTAINERS
            original_root = sync_logs.ROOT
            sync_logs.CONTAINERS = {"test": container}
            sync_logs.ROOT = Path(directory) / "project"
            try:
                result = sync_logs.sync("test")
            finally:
                sync_logs.CONTAINERS = original
                sync_logs.ROOT = original_root
            self.assertEqual(result["synced"], ["dns.db", "proxy.db"])
            self.assertEqual(result["failed"], [])
            self.assertTrue((Path(directory) / "project/.private/Logs/proxy.db").exists())

    def test_unreadable_log_directory_is_reported(self):
        with tempfile.TemporaryDirectory() as directory:
            container = Path(directory) / "container"
            logs = container / "Library/Caches/Logs"
            logs.mkdir(parents=True)
            make_database(logs / "proxy.db")
            original = sync_logs.CONTAINERS
            original_root = sync_logs.ROOT
            sync_logs.CONTAINERS = {"test": container}
            sync_logs.ROOT = Path(directory) / "project"
            logs.chmod(0o000)
            try:
                result = sync_logs.sync("test")
            finally:
                logs.chmod(0o755)
                sync_logs.CONTAINERS = original
                sync_logs.ROOT = original_root
            self.assertTrue(result.get("unreadable"))
            self.assertIn("cannot read", result.get("error", ""))

    def test_missing_container_is_reported(self):
        with self.assertRaises(SystemExit):
            sync_logs.source_directory("does-not-exist")

    def test_device_state_compares_sources_not_the_generated_config(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory) / "project"
            (root / "rules").mkdir(parents=True)
            (root / "config").mkdir()
            (root / "dist").mkdir()
            (root / "config/surf.conf.in").write_text("x", encoding="utf-8")
            (root / "rules/proxy.list").write_text("x", encoding="utf-8")
            (root / "dist/go1f-surf.conf").write_text("x", encoding="utf-8")
            container = Path(directory) / "container"
            (container / "Library/Preferences").mkdir(parents=True)
            with open(container / sync_logs.PREF_FILE, "wb") as handle:
                plistlib.dump({
                    "group.com.liguangming.GlobalRoutingMethod": "Config",
                    "group.com.liguangming.SelectedServerName": "test-node",
                    "group.com.liguangming.CurrentRuleFileName": "go1f-surf.db",
                }, handle)
            compiled = container / "go1f-surf.db.rule"
            compiled.write_bytes(b"x")
            original = sync_logs.CONTAINERS
            original_root = sync_logs.ROOT
            sync_logs.CONTAINERS = {"test": container}
            sync_logs.ROOT = root
            try:
                now = time.time()
                compiled.touch()
                state = sync_logs.device_state("test")
                self.assertTrue(state["config_is_current"])
                later = now + 60
                (root / "rules/proxy.list").touch()
                Path(root / "rules/proxy.list").touch()
                import os
                os.utime(root / "rules/proxy.list", (later, later))
                state = sync_logs.device_state("test")
                self.assertFalse(state["config_is_current"])
                self.assertEqual(state["routing"], "Config")
                self.assertEqual(state["server"], "test-node")
            finally:
                sync_logs.CONTAINERS = original
                sync_logs.ROOT = original_root


if __name__ == "__main__":
    unittest.main()
