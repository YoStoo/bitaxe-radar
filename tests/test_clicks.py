"""Outbound shop-click markup and the owner read script. Run after `python3 build_site.py`."""
import json
import os
import re
import subprocess
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())
SELLER_HOSTS = {urlparse(s["url"]).hostname.replace("www.", "") for s in LATEST["sellers"].values()}
WORKER_CLICKS = (ROOT / "worker" / "src" / "clicks.js").read_text()


def host_of(href):
    h = urlparse(href).hostname or ""
    return h[4:] if h.startswith("www.") else h


class ShopAnchors(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.shop_btns = []

    def handle_starttag(self, tag, attrs):
        if tag != "a":
            return
        a = dict(attrs)
        href = a.get("href", "")
        if not href.startswith("http"):
            return
        host = host_of(href)
        if host not in SELLER_HOSTS and not any(host.endswith("." + h) for h in SELLER_HOSTS):
            return
        cls = a.get("class", "")
        # Buy buttons and store links. Policy / docs pages on a shop domain stay untracked.
        if "btn" in cls.split() or a.get("data-shop"):
            self.shop_btns.append(a)


def parse_shop_btns(html):
    p = ShopAnchors()
    p.feed(html)
    return p.shop_btns


class ClickMarkup(unittest.TestCase):
    def test_clicks_js_is_on_key_pages_and_uses_the_worker(self):
        js = (SITE / "clicks.js").read_text()
        self.assertIn("navigator.sendBeacon", js)
        self.assertIn("bitaxe-radar-alerts.bitaxeradar.workers.dev/click", js)
        self.assertNotIn("document.cookie", js)
        self.assertIn("No cookies", js)
        app = (SITE / "app.js").read_text()
        worker = re.search(r'var WORKER_URL\s*=\s*"([^"]+)"', app).group(1)
        self.assertTrue(worker.startswith("https://bitaxe-radar-alerts.bitaxeradar.workers.dev/"))
        for path in ("/", "/models/bitaxe-gamma/", "/sellers/solosatoshi/", "/compare/",
                     "/where-to-buy-bitaxe/", "/deals/", "/in-stock/", "/find-my-miner/"):
            html = (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()
            self.assertIn('src="/clicks.js"', html, path)

    def test_shop_buttons_carry_shop_model_and_affiliate_flag(self):
        seen = 0
        for f in list(SITE.rglob("index.html")) + [SITE / "404.html"]:
            html = f.read_text()
            if 'http-equiv="refresh"' in html:
                continue
            for a in parse_shop_btns(html):
                seen += 1
                self.assertIn(a.get("data-shop"), LATEST["sellers"], f"{f}: {a.get('href')}")
                self.assertIn(a.get("data-aff"), ("0", "1"), a.get("href"))
                if a.get("data-aff") == "1":
                    self.assertIn("sponsored", a.get("rel", ""), a.get("href"))
        self.assertGreater(seen, 20)

    def test_model_page_offer_buttons_include_the_miner_id(self):
        html = (SITE / "models" / "bitaxe-gamma" / "index.html").read_text()
        btns = [a for a in parse_shop_btns(html) if "btn" in a.get("class", "").split()]
        self.assertTrue(btns)
        for a in btns:
            self.assertEqual(a.get("data-model"), "bitaxe-gamma", a.get("href"))

    def test_seller_store_link_is_tracked(self):
        html = (SITE / "sellers" / "solosatoshi" / "index.html").read_text()
        m = re.search(r'Store: <a ([^>]+)>', html)
        self.assertIsNotNone(m)
        self.assertIn('data-shop="solosatoshi"', m.group(1))
        self.assertIn('data-aff="1"', m.group(1))

    def test_compare_picker_js_stamps_shop_ids(self):
        html = (SITE / "compare" / "index.html").read_text()
        self.assertIn('data-shop="\'+esc(d.sid)+\'"', html)
        self.assertIn('data-model="\'+esc(d.id)+\'"', html)
        data = json.loads(re.search(r'<script type="application/json" id="pickdata">(.*?)</script>', html, re.S).group(1))
        with_offer = [d for d in data["m"].values() if d.get("href")]
        self.assertTrue(with_offer)
        for d in with_offer:
            self.assertIn(d["sid"], LATEST["sellers"])

    def test_how_we_track_describes_click_counts_without_personal_data(self):
        html = (SITE / "how-we-track" / "index.html").read_text()
        self.assertIn("When you click a shop link", html)
        self.assertIn("do not store IP addresses", html)
        self.assertIn("do not use cookies", html)
        self.assertIn("JavaScript is off", html)

    def test_worker_shop_list_matches_collector(self):
        listed = set(re.findall(r'"([a-z0-9]+)"', re.search(r"KNOWN_SHOPS = \[([\s\S]*?)\]", WORKER_CLICKS).group(1)))
        self.assertEqual(listed, set(LATEST["sellers"]))

    def test_owner_script_requires_token_and_is_documented(self):
        script = ROOT / "scripts" / "clicks.py"
        self.assertTrue(script.exists())
        env = os.environ.copy()
        env.pop("CLICKS_TOKEN", None)
        r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env)
        self.assertNotEqual(r.returncode, 0)
        self.assertIn("CLICKS_TOKEN", r.stderr + r.stdout)
        docs = (ROOT / "docs" / "CLICKS.md").read_text()
        self.assertIn("CLICKS_TOKEN", docs)
        self.assertIn("wrangler deploy", docs)
        self.assertIn("scripts/clicks.py", docs)


if __name__ == "__main__":
    unittest.main()
