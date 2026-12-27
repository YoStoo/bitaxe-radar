"""Homepage layout mockups. Run after `python3 build_site.py` and the preview generator."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PREVIEWS = [
    SITE / "preview-style-1.html",
    SITE / "preview-style-2.html",
    SITE / "preview-style-3.html",
]


class HomepagePreviews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {p.name: p.read_text() for p in PREVIEWS}
        cls.latest = json.loads((ROOT / "data" / "latest.json").read_text())

    def test_preview_files_exist_and_keep_chrome(self):
        for name, html in self.pages.items():
            self.assertIn('class="news-bar"', html, name)
            self.assertIn('<header class="top">', html, name)
            self.assertIn('id="popular"', html, name)
            self.assertIn("Most Popular Miners", html, name)
            self.assertIn("Best Deals", html, name)
            self.assertIn("Browse by Category", html, name)
            self.assertIn('id="alerts"', html, name)
            self.assertIn("Get an email when the price drops", html, name)
            self.assertIn('src="/chat-widget.js"', html, name)
            self.assertIn('href="/preview.css"', html, name)
            self.assertNotIn("Price drops", html, name)
            self.assertNotIn('class="price-drops"', html, name)
            self.assertIn('data-theme="dark"', html.split("<head>", 1)[0], name)
            popular = html.find('id="popular"')
            deals = html.find('id="best-deals"')
            cats = html.find('id="browse-category"')
            alerts = html.find('id="alerts"')
            self.assertLess(popular, deals, name)
            self.assertLess(deals, cats, name)
            self.assertLess(cats, alerts, name)

    def test_category_cards_link_to_preselected_miners_filters(self):
        for name, html in self.pages.items():
            block = html.split('id="browse-category"', 1)[1].split("</section>", 1)[0]
            self.assertIn('href="/miners/?type=solo"', block, name)
            self.assertIn('href="/miners/?type=pool"', block, name)
            self.assertIn('href="/miners/?type=heat"', block, name)
            self.assertIn('href="/miners/?noise=bedroom"', block, name)
            self.assertIn("Solo Miners", block, name)
            self.assertIn("Pool Miners", block, name)
            self.assertIn("Home Heaters", block, name)
            self.assertIn("Quiet / Bedroom", block, name)
            self.assertRegex(block, r"\d+ in stock")
            self.assertRegex(block, r"From \$[\d,]+\.\d{2}")

    def test_best_deals_use_live_in_stock_prices_and_real_discounts_only(self):
        live = {
            f"{o['price_usd_approx']:,.2f}"
            for o in self.latest["offers"]
            if o.get("in_stock") and o.get("price_usd_approx") is not None
        }
        for name, html in self.pages.items():
            block = html.split('id="best-deals"', 1)[1].split("</section>", 1)[0]
            deal_prices = re.findall(r'class="(?:from-price|deal-now)">\$([\d,]+\.\d{2})', block)
            self.assertGreaterEqual(len(deal_prices), 5, name)
            for price in deal_prices:
                self.assertIn(price, live, f"{name} shows a price that is not a live offer: {price}")
            for pct in re.findall(r"-(\d+)%", block):
                self.assertGreaterEqual(int(pct), 3, name)

    def test_style_layouts_are_structurally_distinct(self):
        s1 = self.pages["preview-style-1.html"]
        s2 = self.pages["preview-style-2.html"]
        s3 = self.pages["preview-style-3.html"]
        self.assertIn('class="deal-row"', s1)
        self.assertIn('class="cat-grid"', s1)
        self.assertIn('class="deal-feed"', s2)
        self.assertIn('class="deal-feed-row"', s2)
        self.assertIn(">Buy", s2)
        self.assertIn('class="cat-tiles"', s2)
        self.assertIn('class="bento-deal-grid"', s3)
        self.assertIn("Top deal right now", s3)
        self.assertIn('class="bento-cat-grid"', s3)

    def test_miners_page_accepts_bedroom_noise_filter(self):
        miners = (SITE / "miners" / "index.html").read_text()
        self.assertIn('name="noise" value="bedroom"', miners)
        self.assertIn("Quiet / Bedroom", miners)
        self.assertIn("nz==='bedroom'", miners)


if __name__ == "__main__":
    unittest.main()
