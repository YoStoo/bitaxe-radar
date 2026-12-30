"""gg.deals-style homepage and model-page redesign. Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())
NEWS = json.loads((ROOT / "data" / "news.json").read_text())


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class HomepageRedesign(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = read("/")

    def test_news_banner_and_theme_toggle_are_preserved(self):
        newest = sorted(NEWS["posts"], key=lambda p: p["date"], reverse=True)[0]
        self.assertIn('class="news-bar"', self.home)
        self.assertIn(">NEWS</span>", self.home)
        self.assertIn(newest["headline"], self.home)
        self.assertLess(self.home.find('class="news-bar"'), self.home.find('<header class="top">'))
        self.assertIn('class="theme-toggle"', self.home)
        self.assertIn('href="/shops/"', self.home)

    def test_popular_miners_are_the_first_major_section(self):
        popular = self.home.find('id="popular"')
        alerts = self.home.find('id="alerts"')
        self.assertGreater(popular, -1)
        self.assertNotIn('class="home-strip"', self.home)
        self.assertNotIn('class="quick-pills"', self.home)
        self.assertLess(popular, alerts)
        self.assertIn("Most Popular Miners", self.home)
        self.assertNotIn("Price drops", self.home)
        self.assertIn('id="best-deals"', self.home)
        self.assertIn('id="browse-category"', self.home)
        self.assertNotIn('class="home-hero"', self.home)
        self.assertNotIn('class="browse-tiles"', self.home)
        self.assertNotIn('class="best-row"', self.home)
        cards = re.findall(r'<article class="card pop-card"', self.home)
        self.assertGreaterEqual(len(cards), 10)
        self.assertLessEqual(len(cards), 15)
        block = self.home.split('id="popular"', 1)[1].split("</section>", 1)[0]
        self.assertIn("#1", block)
        self.assertIn("SEE ALL", block)
        self.assertIn("From:", block)
        self.assertIn('href="/miners/"', block)
        self.assertNotIn(">Compare</a>", block)
        self.assertNotIn(">Buy", block)

    def test_category_tiles_replace_the_old_filter_pills(self):
        self.assertNotIn('class="quick-pills"', self.home)
        for href in ("/miners/?type=solo", "/miners/?type=pool", "/miners/?type=heat",
                     "/miners/?noise=bedroom", "/miners/", "/find-my-miner/", "/deals/"):
            self.assertIn(f'href="{href}"', self.home)

    def test_deal_of_the_day_is_a_slim_strip_when_present(self):
        if "Deal of the day:" not in self.home:
            self.skipTest("no fresh deal today")
        self.assertIn("dotd-slim", self.home)
        self.assertRegex(self.home, r"Deal of the day: .+ \$[\d,.]+ at .+")
        self.assertNotIn('class="dotd-img"', self.home)

    def test_email_signup_stays_near_the_footer_with_alerts_anchor(self):
        popular = self.home.find('id="popular"')
        alerts = self.home.find('id="alerts"')
        footer = self.home.find("<footer")
        self.assertLess(popular, alerts)
        self.assertLess(alerts, footer)
        self.assertIn('id="alerts"', self.home)
        self.assertIn("#alerts", (SITE / "signup-prompt.js").read_text())


class ModelPageRedesign(unittest.TestCase):
    def test_compare_heading_sits_above_earnings_and_history_follows_the_table(self):
        for path in ("/models/nerdqaxe-pp/", "/models/bitaxe-gamma/"):
            h = read(path)
            compare = h.find("Compare prices by shop")
            hist = h.find(">Price history<")
            earn = h.find("What it could earn")
            self.assertGreater(compare, -1, path)
            self.assertNotIn("Prices by shop", h)
            self.assertGreater(hist, compare, path)
            if earn >= 0:
                self.assertGreater(earn, hist, path)
            self.assertNotIn('class="cta"', h)
            self.assertIn("Set price alert", h)
            self.assertIn('href="#alerts"', h)
            self.assertIn("Historical lows", h)
            self.assertIn("All-time low we", h)
            self.assertIn("30-day low", h)
            self.assertIn("Current lowest", h)

    def test_every_shop_row_has_a_stock_badge_and_shop_info(self):
        h = read("/models/nerdqaxe-pp/")
        table = h.split('class="offers slim"', 1)[1].split("</table>", 1)[0]
        rows = re.findall(r"<tr(?: class=\"best\")?>.*?</tr>", table.split("<tbody>", 1)[1], re.S)
        self.assertGreaterEqual(len(rows), 2)
        self.assertIn("Cheapest", table)
        offers = [o for o in LATEST["offers"] if o["model"] == "nerdqaxe-pp"]
        self.assertEqual(len(rows), len(offers))
        for row in rows:
            self.assertRegex(row, r'class="badge b-(in_stock|out_of_stock|preorder|backorder)"')
            self.assertTrue(any(label in row for label in ("In stock", "Sold out", "Pre-order", "Backorder")), row)
            self.assertIn("Shop info", row)
            self.assertRegex(row, r'href="/shops/[a-z0-9-]+/"')
        sold = [r for r in rows if "Sold out" in r or "Backorder" in r or "Pre-order" in r]
        delayed = [o for o in offers if o["stock_status"] != "in_stock"]
        if delayed:
            self.assertTrue(sold, "sold-out or delayed rows should be labelled, not look buyable")
        else:
            self.assertFalse(sold)

    def test_historical_lows_use_logged_prices_only(self):
        h = read("/models/bitaxe-gamma/")
        box = h.split('class="hist-lows"', 1)[1].split("</aside>", 1)[0]
        prices = [float(p.replace(",", "")) for p in re.findall(r"<b>\$([\d,.]+)</b>", box)]
        self.assertEqual(len(prices), 3)
        live = [o["price_usd_approx"] for o in LATEST["offers"]
                if o["model"] == "bitaxe-gamma" and o.get("price_usd_approx") is not None]
        history = json.loads((ROOT / "data" / "history.json").read_text())
        logged = []
        for o in LATEST["offers"]:
            if o["model"] != "bitaxe-gamma":
                continue
            rate = (o["price_usd_approx"] / o["price"]) if o.get("price") and o.get("price_usd_approx") else None
            if not rate:
                continue
            for pt in history.get(o["id"], []):
                if pt.get("in_stock") and pt.get("price"):
                    logged.append(pt["price"] * rate)
        self.assertTrue(logged)
        self.assertAlmostEqual(prices[0], min(logged), places=2)
        in_stock = [o["price_usd_approx"] for o in LATEST["offers"]
                    if o["model"] == "bitaxe-gamma" and o["stock_status"] == "in_stock"]
        self.assertAlmostEqual(prices[2], min(in_stock), places=2)
        self.assertTrue(all(p > 0 for p in prices))
        self.assertTrue(live)


if __name__ == "__main__":
    unittest.main()
