"""with_aff: query-style codes (?ref=) vs path-style codes (Solo Satoshi .../aff/8840/). Same helper in all three link builders.
Altair URLs on AFFILIATE_SKIP stay plain: no /aff/226/ and no affiliate mark."""
import json
import re
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

SKIP_URLS = [
    "https://altairtech.io/",
    "https://altairtech.io",
    "https://altairtech.io/product/gekkoscience-kbox-bitcoin-miner/",
    "https://altairtech.io/product/gekkoscience-kbox-bitcoin-miner",
    "https://altairtech.io/product/gekkoscience-terminus-a2x-bitcoin-miner/",
    "https://altairtech.io/product/gekkoscience-terminus-a2x-bitcoin-miner",
    "https://altairtech.io/product/heatbit-bitair-bitcoin-miner-air-purifier/",
    "https://altairtech.io/product/heatbit-bitair-bitcoin-miner-air-purifier",
]
WORKING_ALTAIR = [
    "https://altairtech.io/product/canaan-avalon-nano-3s/",
    "https://altairtech.io/product/avalon-q/",
    "https://altairtech.io/product/hammer-miner-bc01-home-bitcoin-miner/",
]


def parse_skip(app_js=None):
    src = (app_js or SITE / "app.js").read_text()
    m = re.search(r"var AFFILIATE_SKIP\s*=\s*\[(.*?)\];", src, re.S)
    return re.findall(r'"([^"]+)"', m.group(1)) if m else []


def aff_url_key(url):
    base = (url or "").split("#", 1)[0].split("?", 1)[0].rstrip("/")
    return re.sub(r"/aff/\d+$", "", base)


def load(rel):
    src = (ROOT / rel).read_text()
    ns = {"re": re, "AFFILIATE_SKIP": parse_skip()}
    start = src.index("def aff_url_key(")
    end = src.index("\ndef with_aff(", start)
    exec(src[start:end], ns)
    start = src.index("def with_aff(")
    nxt = src.find("\ndef ", start + 1)
    exec(src[start:nxt if nxt != -1 else None], ns)
    return ns["with_aff"]


def skip_keys():
    return {aff_url_key(u) for u in parse_skip()}


class WithAff(unittest.TestCase):
    CASES = [
        ("https://www.solosatoshi.com/product/bitaxe-gamma/", "aff/8840/", "https://www.solosatoshi.com/product/bitaxe-gamma/aff/8840/"),
        ("https://www.solosatoshi.com/product/bitaxe-gamma", "aff/8840/", "https://www.solosatoshi.com/product/bitaxe-gamma/aff/8840/"),
        ("https://www.solosatoshi.com/product/bitaxe-gamma/?attribute_color=black", "aff/8840/",
         "https://www.solosatoshi.com/product/bitaxe-gamma/aff/8840/?attribute_color=black"),
        ("https://www.solosatoshi.com/", "aff/8840/", "https://www.solosatoshi.com/aff/8840/"),
        ("https://www.solosatoshi.com/product/x/aff/8840/", "aff/8840/", "https://www.solosatoshi.com/product/x/aff/8840/"),
        ("https://powermining.shop/products/a", "ref=bitaxeradar", "https://powermining.shop/products/a?ref=bitaxeradar"),
        ("https://powermining.shop/products/a?v=1", "ref=bitaxeradar", "https://powermining.shop/products/a?v=1&ref=bitaxeradar"),
        ("https://projecthash.net/miners/bitaxe-gamma-1-2th/", "ref=bitaxe-radar-b6c",
         "https://projecthash.net/miners/bitaxe-gamma-1-2th/?ref=bitaxe-radar-b6c"),
        ("https://projecthash.net/miners/bitaxe-gamma-1-2th/?utm_source=radar", "ref=bitaxe-radar-b6c",
         "https://projecthash.net/miners/bitaxe-gamma-1-2th/?utm_source=radar&ref=bitaxe-radar-b6c"),
        ("https://projecthash.net/", "ref=bitaxe-radar-b6c", "https://projecthash.net/?ref=bitaxe-radar-b6c"),
        ("https://x.com/p", None, "https://x.com/p"),
        ("https://altairtech.io/product/avalon-q/", "aff/226/", "https://altairtech.io/product/avalon-q/aff/226/"),
        ("https://altairtech.io/product/avalon-q", "aff/226/", "https://altairtech.io/product/avalon-q/aff/226/"),
        ("https://altairtech.io/product/avalon-q/?attribute_pa_color=black", "aff/226/",
         "https://altairtech.io/product/avalon-q/aff/226/?attribute_pa_color=black"),
        ("https://altairtech.io/product/canaan-avalon-nano-3s/", "aff/226/",
         "https://altairtech.io/product/canaan-avalon-nano-3s/aff/226/"),
        ("https://altairtech.io/product/hammer-miner-bc01-home-bitcoin-miner/", "aff/226/",
         "https://altairtech.io/product/hammer-miner-bc01-home-bitcoin-miner/aff/226/"),
        ("https://altairtech.io/product/x/aff/226/", "aff/226/", "https://altairtech.io/product/x/aff/226/"),
    ]

    def test_all_copies(self):
        for rel in ["build_site.py", "newsletter.py", "scripts/send_alerts.py"]:
            f = load(rel)
            for url, code, want in self.CASES:
                self.assertEqual(f(url, code), want, (rel, url))

    def test_altair_skip_list_leaves_broken_urls_plain(self):
        skip = skip_keys()
        self.assertEqual(skip, {aff_url_key(u) for u in SKIP_URLS})
        for rel in ["build_site.py", "newsletter.py", "scripts/send_alerts.py"]:
            f = load(rel)
            for url in SKIP_URLS:
                got = f(url, "aff/226/")
                self.assertEqual(got, url, (rel, url))
                self.assertNotIn("/aff/226/", got, (rel, url))
            for url in WORKING_ALTAIR:
                got = f(url, "aff/226/")
                self.assertTrue(got.endswith("/aff/226/"), (rel, url, got))
                self.assertEqual(got.count("/aff/226/"), 1, (rel, url, got))


@unittest.skipUnless((SITE / "index.html").exists(), "run python3 build_site.py first")
class GeneratedAltairLinks(unittest.TestCase):
    SKIP = skip_keys()
    WORKING_SLUGS = ("canaan-avalon-nano-3s", "avalon-q", "hammer-miner-bc01-home-bitcoin-miner")

    def pages(self):
        for f in list(SITE.rglob("index.html")) + [SITE / "404.html"]:
            if f.exists() and 'http-equiv="refresh"' not in f.read_text():
                yield f, f.read_text()

    def altair_anchors(self, html):
        return re.findall(
            r'<a\b([^>]*href="(https://altairtech\.io[^"]*)"[^>]*)>(.*?)</a>',
            html, re.S)

    def test_skipped_altair_urls_are_plain(self):
        seen = 0
        for path, html in self.pages():
            for attrs, href, inner in self.altair_anchors(html):
                if aff_url_key(href) not in self.SKIP:
                    continue
                seen += 1
                self.assertNotIn("/aff/226/", href, f"{path}: {href}")
                self.assertNotIn('data-aff="1"', attrs, f"{path}: {href}")
                self.assertNotIn("sponsored", attrs, f"{path}: {href}")
                self.assertNotIn('class="aff"', inner, f"{path}: {href}")
        self.assertGreater(seen, 0, "expected skipped Altair links on the generated site")

    def test_working_altair_product_urls_keep_affiliate_code(self):
        seen = {slug: 0 for slug in self.WORKING_SLUGS}
        for path, html in self.pages():
            for attrs, href, inner in self.altair_anchors(html):
                for slug in self.WORKING_SLUGS:
                    if f"/product/{slug}" not in href:
                        continue
                    seen[slug] += 1
                    self.assertIn("/aff/226/", href, f"{path}: {href}")
                    self.assertEqual(href.split("?")[0].count("/aff/226/"), 1, f"{path}: {href}")
                    self.assertIn('data-aff="1"', attrs, f"{path}: {href}")
                    self.assertIn("sponsored", attrs, f"{path}: {href}")
                    self.assertIn('class="aff"', inner, f"{path}: {href}")
        for slug, n in seen.items():
            self.assertGreater(n, 0, slug)

    def test_radar_ask_includes_skip_list(self):
        html = (SITE / "index.html").read_text()
        i = html.index("window.RADAR_ASK=") + len("window.RADAR_ASK=")
        cfg, _ = json.JSONDecoder().raw_decode(html[i:])
        self.assertEqual({aff_url_key(u) for u in cfg.get("affiliateSkip") or []}, self.SKIP)


@unittest.skipUnless(shutil.which("node"), "node not installed")
class JsAffiliateSkip(unittest.TestCase):
    def run_js(self, script):
        r = subprocess.run(["node", "-e", script], check=True, capture_output=True, text=True)
        return json.loads(r.stdout)

    def test_app_js_with_aff_skips_broken_altair_urls(self):
        src = (SITE / "app.js").read_text()
        helpers = src.split("// ---- email alerts config")[0]
        script = helpers + """
const skip = %s;
const working = %s;
const out = {skip: {}, working: {}};
for (const u of skip) out.skip[u] = withAff(u, "aff/226/");
for (const u of working) out.working[u] = withAff(u, "aff/226/");
console.log(JSON.stringify(out));
""" % (json.dumps(SKIP_URLS), json.dumps(WORKING_ALTAIR))
        out = self.run_js(script)
        for url in SKIP_URLS:
            self.assertEqual(out["skip"][url], url)
            self.assertNotIn("/aff/226/", out["skip"][url])
        for url in WORKING_ALTAIR:
            self.assertTrue(out["working"][url].endswith("/aff/226/"), url)

    def test_ask_api_cheapest_buy_does_not_mark_skipped_altair_urls(self):
        api = (SITE / "ask-api.js").read_text()
        skip = parse_skip()
        script = """
const window = global;
window.RADAR_ASK = {affiliate: {altair: "aff/226/"}, affiliateSkip: %s};
window.RADAR = {latest: {
  sellers: {altair: {name: "Altair Technology"}},
  offers: [
    {model: "kbox", seller: "altair", in_stock: true, stale: false, price_usd_approx: 10,
     url: "https://altairtech.io/product/gekkoscience-kbox-bitcoin-miner/"},
    {model: "avalon-q", seller: "altair", in_stock: true, stale: false, price_usd_approx: 20,
     url: "https://altairtech.io/product/avalon-q/"}
  ]
}};
%s
const skipped = RadarAsk.cheapestBuy("kbox");
const working = RadarAsk.cheapestBuy("avalon-q");
console.log(JSON.stringify({skipped, working}));
""" % (json.dumps(skip), api)
        out = self.run_js(script)
        self.assertEqual(out["skipped"]["href"], "https://altairtech.io/product/gekkoscience-kbox-bitcoin-miner/")
        self.assertFalse(out["skipped"]["affiliate"])
        self.assertEqual(out["working"]["href"], "https://altairtech.io/product/avalon-q/aff/226/")
        self.assertTrue(out["working"]["affiliate"])


if __name__ == "__main__":
    unittest.main()
