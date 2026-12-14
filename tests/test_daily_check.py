import json
import tempfile
import unittest
from pathlib import Path

from scripts import daily_check


ROOT = Path(__file__).resolve().parents[1]


class DailyCheckTests(unittest.TestCase):
    def test_rule_name_strips_the_selected_node(self):
        self.assertEqual(daily_check.rule_name("FINAL,PROXY # 日本Y07 | IEPL"), "FINAL,PROXY")
        self.assertEqual(daily_check.rule_name("DOMAIN-SUFFIX,cn,DIRECT"), "DOMAIN-SUFFIX,cn,DIRECT")

    def test_host_parsing_accepts_urls_and_bare_hosts(self):
        self.assertEqual(daily_check._host("https://a.b.example.com/path"), "a.b.example.com")
        self.assertEqual(daily_check._host("a.b.example.com:443"), "a.b.example.com")

    def test_domestic_matching_uses_the_committed_corpora(self):
        domestic = daily_check.known_domestic()
        self.assertTrue(daily_check.is_domestic("www.example.cn", domestic))
        self.assertTrue(daily_check.is_domestic("m.example.cn", domestic))
        self.assertIn("baidu.com", domestic)

    def test_offline_upstream_uses_only_the_cache(self):
        services = {"services": {"Nothing": "https://invalid.invalid/list"}}
        available, updated = daily_check.fetch_upstream(services, ROOT / ".private/upstream-test", True)
        self.assertEqual(available, {})
        self.assertEqual(updated, {})

    def test_default_log_directories_skip_the_stale_private_root(self):
        directories = daily_check.default_log_directories()
        self.assertIn(daily_check.ROOT / ".private/Logs", directories)
        self.assertNotIn(daily_check.ROOT / ".private", directories)
        self.assertNotIn(daily_check.ROOT / "tests", directories)

    def test_log_paths_pick_up_both_database_kinds(self):
        with tempfile.TemporaryDirectory() as directory:
            logs = Path(directory)
            (logs / "proxy-2026-01-01-000000.db").write_text("")
            (logs / "dns-2026-01-01-000000.db").write_text("")
            (logs / "notes.txt").write_text("")
            names = [path.name for path in daily_check.log_paths([logs])]
        self.assertEqual(sorted(names), ["dns-2026-01-01-000000.db", "proxy-2026-01-01-000000.db"])
        self.assertNotIn("notes.txt", names)

    def test_manifest_lists_only_shadowrocket_lists(self):
        manifest = json.loads((ROOT / "tests/upstream-manifest.json").read_text(encoding="utf-8"))
        for service, url in manifest["services"].items():
            with self.subTest(service=service):
                self.assertTrue(url.startswith("https://raw.githubusercontent.com/"))
                self.assertTrue(url.endswith(".list"))


if __name__ == "__main__":
    unittest.main()
