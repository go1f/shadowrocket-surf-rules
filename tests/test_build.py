import json
import re
import shutil
import unittest
from ipaddress import ip_address
from pathlib import Path
from tempfile import TemporaryDirectory
from urllib.parse import urlsplit

from scripts.build import build_public
from scripts.router import load, policy_for, policy_for_address


ROOT = Path(__file__).resolve().parents[1]


def build_copy(rule_overrides=None):
    """Copy the inputs to a temp directory, optionally replacing rule lists."""
    directory = TemporaryDirectory()
    root = Path(directory.name)
    for name in ("config", "rules", "modules"):
        shutil.copytree(ROOT / name, root / name)
    for name, content in (rule_overrides or {}).items():
        (root / "rules" / f"{name}.list").write_text(content, encoding="utf-8")
    return directory, root


class ConfigTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.directory, cls.root = build_copy()
        cls.output = Path(cls.directory.name) / "dist"
        build_public(cls.root, cls.output)
        cls.config = (cls.output / "go1f-surf.conf").read_text(encoding="utf-8")
        cls.rules = load(cls.config)
        cls.expectations = json.loads(
            (ROOT / "tests/service-expectations.json").read_text(encoding="utf-8")
        )

    @classmethod
    def tearDownClass(cls):
        cls.directory.cleanup()

    def test_default_policy_is_direct(self):
        self.assertEqual([rule[0] for rule in self.rules].count("FINAL"), 1)
        self.assertEqual(self.rules[-1][0], "FINAL")
        self.assertEqual(self.rules[-1][2], "DIRECT")
        for host in self.expectations["unknown-hosts"]:
            with self.subTest(host=host):
                self.assertEqual(policy_for(self.rules, host), "DIRECT")

    def test_proxy_fallback_keeps_explicit_rules_and_hong_kong_direct(self):
        proxy_config = (self.output / "go1f-surf-proxy.conf").read_text(encoding="utf-8")
        rules = load(proxy_config)
        self.assertEqual(rules[-1][2], "PROXY")
        self.assertEqual(policy_for(rules, "example.com"), "PROXY")
        self.assertEqual(policy_for(rules, "api.openai.com"), "PROXY")
        self.assertEqual(policy_for(rules, "ad.doubleclick.net"), "REJECT")
        self.assertEqual(policy_for(rules, "example.cn"), "DIRECT")
        for host in self.expectations["direct"]["香港本地服务（必须直连，依赖香港出口 IP）"]:
            with self.subTest(host=host):
                self.assertEqual(policy_for(rules, host), "DIRECT")
        for address in self.expectations["local-addresses"]:
            with self.subTest(address=address):
                self.assertEqual(policy_for_address(rules, address), "DIRECT")

    def test_documented_services_keep_their_policy(self):
        for host in self.expectations["local-addresses"]:
            with self.subTest(address=host):
                self.assertEqual(policy_for_address(self.rules, host), "DIRECT")
        for group, hosts in self.expectations["proxy"].items():
            for host in hosts:
                with self.subTest(group=group, host=host):
                    self.assertEqual(policy_for(self.rules, host), "PROXY")
        for group, hosts in self.expectations["direct"].items():
            for host in hosts:
                with self.subTest(group=group, host=host):
                    self.assertNotEqual(policy_for(self.rules, host), "PROXY")

    def test_rule_sections_are_ordered_for_first_match_wins(self):
        text = self.config.split("[Rule]", 1)[1]
        markers = [
            "DOMAIN-SUFFIX,cn,DIRECT",
            "DOMAIN,ad.doubleclick.net,REJECT",
            "DOMAIN-SUFFIX,chatgpt.com,PROXY",
            "DOMAIN,captive.apple.com,DIRECT",
            "GEOIP,CN,DIRECT,no-resolve",
            "FINAL,DIRECT",
        ]
        positions = [text.index(marker) for marker in markers]
        self.assertEqual(positions, sorted(positions))

    def test_no_rule_is_shadowed_by_an_earlier_domain_rule(self):
        domain_rules = [(kind, value) for kind, value, _, _ in self.rules
                        if kind in {"DOMAIN", "DOMAIN-SUFFIX", "DOMAIN-WILDCARD"}]
        for index, (kind, value) in enumerate(domain_rules):
            for later_kind, later_value in domain_rules[index + 1:]:
                if "DOMAIN-WILDCARD" in (kind, later_kind):
                    # Wildcard reachability depends on the client's matcher; the
                    # builder checks it with fnmatch, the test stays on suffixes.
                    continue
                with self.subTest(earlier=value, later=later_value):
                    reached = (
                        later_value == value
                        or later_value.endswith("." + value)
                    )
                    self.assertFalse(
                        reached and kind != "DOMAIN" and later_kind != "DOMAIN",
                        f"{kind},{value} makes {later_kind},{later_value} unreachable",
                    )

    def test_config_has_no_remote_assets_or_secrets(self):
        for marker in ("RULE-SET,", "[Proxy Group]", "[Proxy]", "{{", "[MITM]", "[Script]",
                       "http://"):
            with self.subTest(marker=marker):
                self.assertNotIn(marker, self.config)
        self.assertNotIn("password", self.config.lower())

    def test_dns_endpoints_are_encrypted_and_need_no_host_lookup(self):
        general = self.config.split("[General]\n", 1)[1].split("[Rule]", 1)[0]
        settings = dict(line.split(" = ", 1) for line in general.splitlines() if " = " in line)
        self.assertEqual(settings["dns-direct-system"], "false")
        self.assertEqual(settings["dns-fallback-system"], "false")
        self.assertEqual(settings["dns-direct-fallback-proxy"], "false")
        primary = settings["dns-server"].split(",")
        fallback = settings["fallback-dns-server"].split(",")
        self.assertEqual(set(primary), {
            "doq://223.6.6.6", "doq://223.5.5.5",
            "tls://223.6.6.6", "https://1.12.12.12/dns-query",
        })
        self.assertEqual(set(fallback), {"tls://223.6.6.6", "https://1.12.12.12/dns-query"})
        # Verified DoQ endpoints keep the highest priority; a transport without a
        # working QUIC path must stay behind them.
        schemes = [urlsplit(server).scheme for server in primary]
        self.assertEqual(schemes[:2], ["doq", "doq"])
        self.assertEqual(settings["tun-excluded-routes"].split(","), ["224.0.0.251/32", "ff02::fb/128"])
        for server in primary + fallback:
            with self.subTest(server=server):
                endpoint = urlsplit(server)
                self.assertIn(endpoint.scheme, {"https", "tls", "doq"})
                address = ip_address(endpoint.hostname)
                self.assertEqual(policy_for_address(self.rules, str(address)), "DIRECT")

    def test_ad_rules_are_exact_hosts(self):
        ads = (self.output / "ads.list").read_text(encoding="utf-8").splitlines()
        self.assertEqual(len(ads), len(set(ads)))
        self.assertTrue(0 < len(ads) <= 500)
        for rule in ads:
            with self.subTest(rule=rule):
                self.assertTrue(rule.startswith("DOMAIN,"))
                self.assertFalse(rule.endswith(".cn"))
                self.assertEqual(policy_for(self.rules, rule.split(",")[1]), "REJECT")

    def test_build_is_deterministic(self):
        with TemporaryDirectory() as directory:
            other = Path(directory)
            build_public(ROOT, other)
            self.assertEqual(
                (other / "go1f-surf.conf").read_text(encoding="utf-8"), self.config
            )

    def test_build_contains_the_documented_modules(self):
        modules = sorted(path.name for path in (self.output / "modules").glob("*.srmodule"))
        self.assertEqual(modules, [
            "splash-amap.srmodule", "splash-bilibili.srmodule", "splash-douban.srmodule",
            "splash-netease-music.srmodule", "splash-qq-music.srmodule", "splash-weibo.srmodule",
        ])


class BuildRejectionTests(unittest.TestCase):
    def assert_build_fails(self, overrides, message):
        directory, root = build_copy(overrides)
        try:
            with self.assertRaisesRegex(ValueError, message):
                build_public(root, root / "dist")
        finally:
            directory.cleanup()

    def test_ad_rule_must_name_one_host(self):
        self.assert_build_fails(
            {"ads": "DOMAIN-SUFFIX,doubleclick.net"}, "exact host"
        )

    def test_ad_rule_cannot_target_a_service_host(self):
        self.assert_build_fails(
            {"ads": "DOMAIN,chatgpt.com"}, "targets a proxy service host"
        )

    def test_ad_rule_cannot_hide_behind_the_cn_exception(self):
        self.assert_build_fails({"ads": "DOMAIN,ad.example.cn"}, "always direct")

    def test_earlier_section_cannot_shadow_a_later_one(self):
        self.assert_build_fails(
            {"exceptions": "DOMAIN-SUFFIX,google.com"}, "makes .* unreachable"
        )

    def test_duplicate_rule_is_rejected(self):
        self.assert_build_fails(
            {"proxy": "DOMAIN-SUFFIX,github.com\nDOMAIN-SUFFIX,github.com"}, "duplicate rule"
        )

    def test_malformed_rules_are_rejected(self):
        for content, message in (
            ("DOMAIN,not a domain", "invalid domain"),
            ("DOMAIN-SUFFIX,example.com,PROXY", "takes exactly one value"),
            ("IP-CIDR,300.0.0.0/8", "invalid network"),
            ("URL-REGEX,^https://example", "unsupported rule kind"),
        ):
            with self.subTest(content=content):
                self.assert_build_fails({"system": content}, message)

    def test_proxy_section_budget_is_enforced(self):
        self.assert_build_fails(
            {"proxy": "\n".join(f"DOMAIN,host{index}.example.com" for index in range(401))},
            "exceed the budget",
        )


class ModuleTests(unittest.TestCase):
    def test_splash_modules_match_ads_but_spare_business_paths(self):
        examples = {
            "bilibili": ("app.bilibili.com/x/v2/splash/list?x=1", "app.bilibili.com/x/v2/feed/index"),
            "weibo": ("api.weibo.cn/2/ad/preload?x=1", "api.weibo.cn/2/statuses/home_timeline"),
            "douban": ("api.douban.com/v2/app_ads/splash", "api.douban.com/v2/book/123"),
            "netease-music": ("interface3.music.163.com/eapi/ad/get", "interface3.music.163.com/eapi/song/enhance/player/url"),
            "qq-music": ("y.gtimg.cn/music/common/upload/t_splash_info/001.jpg", "y.gtimg.cn/music/photo/album.jpg"),
            "amap": ("m5.amap.com/ws/shield/dsp/app/startup/init?x=1", "m5.amap.com/ws/mapapi/location"),
        }
        for app, (blocked, allowed) in examples.items():
            with self.subTest(app=app):
                module = (ROOT / f"modules/splash-{app}.srmodule").read_text(encoding="utf-8")
                pattern, replacement, action = next(line for line in module.splitlines() if line.startswith("^")).split()
                self.assertEqual(replacement, "-")
                self.assertIn(action, {"reject-dict", "reject-img"})
                self.assertIsNotNone(re.match(pattern, "https://" + blocked))
                self.assertIsNone(re.match(pattern, "https://" + allowed))
                self.assertIsNone(re.match(pattern, "https://example.com/" + blocked))
                hosts = module.split("hostname = %APPEND% ", 1)[1].strip().split(",")
                self.assertIn(blocked.split("/", 1)[0], hosts)
                self.assertNotIn("[Script]", module)

    def test_douban_module_covers_ad_paths_without_rewriting_normal_content(self):
        module = (ROOT / "modules/splash-douban.srmodule").read_text(encoding="utf-8")
        rewrites = [re.compile(line.split()[0]) for line in module.splitlines() if line.startswith("^")]
        hosts = module.split("hostname = %APPEND% ", 1)[1].strip().split(",")
        for url in (
            "https://api.douban.com/v3/app_ads?version=3",
            "http://api.douban.com/v2/app_ads/splash",
            "https://api.douban.com/beta/common_ads?place=1",
            "https://frodo.douban.com/api/v2/movie/banner?version=2",
            "https://img9.doubanio.com/view/dale-online/dale_ad/asset.jpg",
            f"https://storage.360buyimg.com/material-video/video/{'a' * 32}.mp4?token=fixture",
        ):
            with self.subTest(url=url):
                self.assertTrue(any(pattern.match(url) for pattern in rewrites))
                self.assertIn(urlsplit(url).hostname, hosts)
        for url in (
            "https://api.douban.com/v2/book/123",
            "https://api.douban.com/v2/app_ads_settings",
            "https://frodo.douban.com/api/v2/movie/123",
            "https://img9.doubanio.com/view/photo/s/public/asset.jpg",
            "https://storage.360buyimg.com/other/clip.mp4",
        ):
            with self.subTest(url=url):
                self.assertFalse(any(pattern.match(url) for pattern in rewrites))
        quic_rules = [line for line in module.splitlines() if "(PROTOCOL,QUIC)" in line]
        self.assertEqual(quic_rules, [
            f"AND,((DOMAIN,{host}),(PROTOCOL,QUIC)),REJECT-NO-DROP"
            for host in ("api.douban.com", "frodo.douban.com")
        ])


if __name__ == "__main__":
    unittest.main()
