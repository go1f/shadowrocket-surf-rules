import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from scripts import analyze_logs


class SnapshotTests(unittest.TestCase):
    def test_bad_snapshot_does_not_prevent_other_exports(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            logs = root / '.private' / 'Logs'
            logs.mkdir(parents=True)
            (logs / 'dns-bad.db').write_bytes(b'incomplete database')
            with sqlite3.connect(logs / 'proxy-valid.db') as connection:
                connection.execute('CREATE TABLE logging (host TEXT)')
                connection.execute("INSERT INTO logging VALUES ('example.com')")
            with patch.object(analyze_logs, 'ROOT', root):
                errors = analyze_logs.snapshot_copied_logs()
            self.assertEqual([error['name'] for error in errors], ['dns-bad.db'])
            with sqlite3.connect(root / '.private' / 'proxy-valid.db') as connection:
                self.assertEqual(connection.execute('SELECT host FROM logging').fetchone(), ('example.com',))
            self.assertEqual(len(list((root / '.private').glob('*.db'))), 1)
