"""Production homepage: Style 2 deal-finder feed. Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())


class HomepageDealFeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (SITE / "index.html").read_text()

    def test_price_drops_list_is_gone_and_new_sections_are_in_order(self):
        self.assertNotIn("Price drops", self.home)
        self.assertNotIn('class="price-drops"', self.home)
        self.assertNotIn("Layout preview", self.home)
        popular = self.home.find('id="popular"')
        deals = self.home.find('id="best-deals"')
        cats = self.home.find('id="browse-category"')
        alerts = self.home.find('id="alerts"')
        self.assertGreater(popular, -1)
        self.assertLess(popular, deals)
        self.assertLess(deals, cats)
        self.assertLess(cats, alerts)
        self.assertIn("Most Popular Miners", self.home)
        self.assertIn("Best Deals", self.home)
        self.assertIn("Browse by Category", self.home)

    def test_best_deals_are_ranked_feed_rows_with_live_prices(self):
        block = self.home.split('id="best-deals"', 1)[1].split("</section>", 1)[0]
        rows = re.findall(r'<article class="deal-feed-row">.*?</article>', block, re.S)
        self.assertEqual(len(rows), 5)
        live = {
            f"{o['price_usd_approx']:,.2f}"
            for o in LATEST["offers"]
            if o.get("in_stock") and o.get("price_usd_approx") is not None
        }
        for i, row in enumerate(rows, 1):
            self.assertIn(f'<span class="deal-rank">{i}</span>', row)
            self.assertRegex(row, r'href="/models/[a-z0-9-]+/"')
            self.assertIn('class="deal-now"', row)
            self.assertIn(">Buy", row)
            self.assertRegex(row, r'data-shop="[a-z0-9-]+"')
            self.assertRegex(row, r'data-aff="[01]"')
            price = re.search(r'class="deal-now">(?:≈ )?\$([\d,]+\.\d{2})', row).group(1)
            self.assertIn(price, live)
            if 'class="deal-off"' in row:
                self.assertRegex(row, r'class="deal-off">-\d+%<')
                self.assertIn('class="deal-was"', row)
            else:
                self.assertRegex(row, r'class="value-badge">(?:Lowest price|\$\d+/TH|In stock)<')

    def test_buy_buttons_use_affiliate_marks_and_altair_skip_list(self):
        block = self.home.split('id="best-deals"', 1)[1].split("</section>", 1)[0]
        skip = {
            "https://altairtech.io",
            "https://altairtech.io/product/gekkoscience-kbox-bitcoin-miner",
            "https://altairtech.io/product/gekkoscience-terminus-a2x-bitcoin-miner",
            "https://altairtech.io/product/heatbit-bitair-bitcoin-miner-air-purifier",
        }
        for href, rel, inner in re.findall(
            r'<a class="btn sm deal-buy" href="([^"]+)" target="_blank" rel="([^"]+)"[^>]*>(.*?)</a>',
            block, re.S
        ):
            key = href.split("?")[0].split("#")[0].rstrip("/")
            key = re.sub(r"/aff/\d+$", "", key)
            if "sponsored" in rel:
                self.assertIn("nofollow", rel)
                self.assertIn('class="aff"', inner)
                self.assertIn('title="Affiliate link"', inner)
                self.assertNotIn(key, skip)
            else:
                self.assertNotIn('class="aff"', inner)
                self.assertNotIn("sponsored", rel)
            if key in skip:
                self.assertNotIn("/aff/226/", href)
                self.assertNotIn("sponsored", rel)

    def test_category_tiles_link_to_preselected_miners_filters(self):
        block = self.home.split('id="browse-category"', 1)[1].split("</section>", 1)[0]
        self.assertIn('href="/miners/?type=solo"', block)
        self.assertIn('href="/miners/?type=pool"', block)
        self.assertIn('href="/miners/?type=heat"', block)
        self.assertIn('href="/miners/?noise=bedroom"', block)
        for label in ("Solo Miners", "Pool Miners", "Home Heaters", "Quiet / Bedroom"):
            self.assertIn(label, block)
        self.assertEqual(block.count('class="cat-tile '), 4)
        self.assertRegex(block, r"\d+ in stock · From \$[\d,]+\.\d{2}")
        miners = (SITE / "miners" / "index.html").read_text()
        self.assertIn('name="noise" value="bedroom"', miners)
        self.assertIn("nz==='bedroom'", miners)


if __name__ == "__main__":
    unittest.main()
