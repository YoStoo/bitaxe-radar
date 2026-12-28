"""Production homepage: Style 1 Clean Modern Marketplace. Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
QUIET_ICON = (
    '<path d="M4 10v4h3l4 3V7L7 10H4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>'
)


class StyleOneHomepage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = (SITE / "index.html").read_text()
        cls.latest = json.loads((ROOT / "data" / "latest.json").read_text())

    def test_preview_pages_are_gone(self):
        for n in (1, 2, 3):
            self.assertFalse((SITE / f"home-preview-{n}" / "index.html").exists())
        self.assertNotIn("home-preview-", self.home)
        self.assertNotIn("Homepage style previews", self.home)

    def test_cleanup_removed_hero_pills_older_models_and_midpage_disclosure(self):
        main = self.home.split("<main", 1)[1].split("</main>", 1)[0]
        self.assertNotIn("Home Bitcoin miners, price-checked across", self.home)
        self.assertNotIn('class="home-strip"', self.home)
        self.assertNotIn('class="home-links"', self.home)
        self.assertNotIn('class="quick-pills"', self.home)
        self.assertNotIn("Older models:", self.home)
        self.assertNotIn('class="aff-note"', main)
        self.assertNotIn("Find my miner</a>", main)
        self.assertIn('<h1 class="sr">Home Bitcoin miners</h1>', self.home)
        foot = self.home.split("<footer", 1)[1]
        self.assertIn("Links marked with * are affiliate links", foot)

    def test_required_sections_and_compact_deal_strip(self):
        self.assertIn('class="home-market"', self.home)
        self.assertIn('id="popular"', self.home)
        self.assertIn("Most Popular Miners", self.home)
        self.assertIn('id="best-deals"', self.home)
        self.assertIn("Best Deals", self.home)
        self.assertIn('id="browse-category"', self.home)
        self.assertIn('id="alerts"', self.home)
        self.assertIn(">News</a>", self.home)
        self.assertIn('class="theme-toggle"', self.home)
        popular = self.home.split('id="popular"', 1)[1].split("</section>", 1)[0]
        self.assertNotIn('class="quick-pills"', popular)
        self.assertNotIn("Quiet / Bedroom", popular)
        if "Deal of the day:" in self.home:
            self.assertIn("dotd-slim", self.home)
            self.assertNotIn("hp-dotd", self.home)
            self.assertLess(self.home.find("dotd-slim"), self.home.find('id="popular"'))

    def test_best_deals_are_marketplace_cards_with_live_prices(self):
        block = self.home.split('id="best-deals"', 1)[1].split("</section>", 1)[0]
        cards = re.findall(r'<article class="deal-card">.*?</article>', block, re.S)
        self.assertEqual(len(cards), 5)
        live = {
            f"{o['price_usd_approx']:,.2f}"
            for o in self.latest["offers"]
            if o.get("in_stock") and o.get("price_usd_approx") is not None
        }
        for card in cards:
            self.assertRegex(card, r'href="/models/[a-z0-9-]+/"')
            self.assertIn('class="deal-now"', card)
            self.assertIn(">Buy", card)
            price = re.search(r'class="deal-now">(?:≈ )?\$([\d,]+\.\d{2})', card).group(1)
            self.assertIn(price, live)
        self.assertNotIn('class="deal-feed-row"', block)

    def test_category_icons_keep_quiet_soundwave_and_upgrade_the_others(self):
        block = self.home.split('id="browse-category"', 1)[1].split("</section>", 1)[0]
        self.assertIn(QUIET_ICON, block)
        self.assertIn('href="/miners/?type=solo"', block)
        self.assertIn('href="/miners/?type=pool"', block)
        self.assertIn('href="/miners/?type=heat"', block)
        self.assertIn('href="/miners/?noise=bedroom"', block)
        for label in ("Solo Miners", "Pool Miners", "Home Heaters", "Quiet / Bedroom"):
            self.assertIn(label, block)
        self.assertIn('x="9" y="9" width="6" height="6"', block)
        self.assertIn('cx="12" cy="12.2"', block)
        self.assertIn('x="4.2" y="10.2" width="15.6" height="9.2"', block)


if __name__ == "__main__":
    unittest.main()
