"""Temporary homepage style previews. Run after `python3 build_site.py`. Live / is unchanged."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PREVIEWS = [SITE / f"home-preview-{n}" / "index.html" for n in (1, 2, 3)]
QUIET_ICON = (
    '<path d="M4 10v4h3l4 3V7L7 10H4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/>'
)


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class LiveHomepageUnchanged(unittest.TestCase):
    def test_live_homepage_still_has_the_current_strip_pills_and_note(self):
        home = read("/")
        self.assertIn('class="home-strip"', home)
        self.assertIn("Home Bitcoin miners, price-checked across", home)
        self.assertIn("Find my miner", home)
        self.assertIn('class="quick-pills"', home)
        self.assertIn("Older models:", home)
        self.assertIn('class="aff-note"', home)
        self.assertNotIn("home-preview-", home)


class HomepageStylePreviews(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pages = {p.parent.name: p.read_text() for p in PREVIEWS}
        cls.latest = json.loads((ROOT / "data" / "latest.json").read_text())
        cls.sitemap = (SITE / "sitemap.xml").read_text()

    def test_preview_pages_exist_with_chrome_and_required_sections(self):
        for name, html in self.pages.items():
            self.assertIn('class="news-bar"', html, name)
            self.assertIn('<header class="top">', html, name)
            self.assertIn(">News</a>", html, name)
            self.assertIn('class="theme-toggle"', html, name)
            self.assertIn('id="popular"', html, name)
            self.assertIn("Most Popular Miners", html, name)
            self.assertIn('id="best-deals"', html, name)
            self.assertIn("Best Deals", html, name)
            self.assertIn('id="browse-category"', html, name)
            self.assertIn("Browse by Category", html, name)
            self.assertIn('id="alerts"', html, name)
            self.assertIn("Get an email when the price drops", html, name)
            self.assertIn("Deal of the Day", html, name)
            self.assertIn('data-theme="dark"', html.split("<head>", 1)[0], name)
            self.assertIn('content="noindex,follow"', html, name)
            self.assertNotIn(f"https://bitaxeradar.com/{name}/", self.sitemap)

    def test_cleanup_removed_hero_pills_older_models_and_midpage_disclosure(self):
        for name, html in self.pages.items():
            main = html.split("<main", 1)[1].split("</main>", 1)[0]
            self.assertNotIn("Home Bitcoin miners, price-checked across", html, name)
            self.assertNotIn('class="home-strip"', html, name)
            self.assertNotIn('class="home-links"', html, name)
            self.assertNotIn('class="quick-pills"', html, name)
            self.assertNotIn("Older models:", html, name)
            self.assertNotIn('class="aff-note"', main, name)
            self.assertNotIn("Find my miner</a>", main, name)
            self.assertNotIn("All miners</a>", main.split('id="popular"', 1)[0], name)
            foot = html.split("<footer", 1)[1]
            self.assertIn("Links marked with * are affiliate links", foot, name)

    def test_popular_section_has_no_filter_pills(self):
        for name, html in self.pages.items():
            block = html.split('id="popular"', 1)[1].split("</section>", 1)[0]
            self.assertNotIn("Quiet / Bedroom", block, name)
            self.assertNotIn("Best deals", block, name)
            self.assertNotIn('class="quick-pills"', block, name)
            self.assertIn("SEE ALL", block, name)

    def test_category_icons_keep_quiet_soundwave_and_upgrade_the_others(self):
        live = read("/").split('id="browse-category"', 1)[1].split("</section>", 1)[0]
        self.assertIn(QUIET_ICON, live)
        for name, html in self.pages.items():
            block = html.split('id="browse-category"', 1)[1].split("</section>", 1)[0]
            self.assertIn(QUIET_ICON, block, name)
            self.assertIn('href="/miners/?type=solo"', block, name)
            self.assertIn('href="/miners/?type=pool"', block, name)
            self.assertIn('href="/miners/?type=heat"', block, name)
            self.assertIn('href="/miners/?noise=bedroom"', block, name)
            for label in ("Solo Miners", "Pool Miners", "Home Heaters", "Quiet / Bedroom"):
                self.assertIn(label, block, name)
            self.assertIn('x="9" y="9" width="6" height="6"', block, name)          # solo chip
            self.assertIn('cx="12" cy="12.2"', block, name)                         # pool hub
            self.assertIn('x="4.2" y="10.2" width="15.6" height="9.2"', block, name)  # heater radiator
            self.assertNotEqual(
                re.search(r'class="cat-tile cat-solo".*?</a>', live, re.S).group(0),
                re.search(r'class="cat-tile cat-solo".*?</a>', block, re.S).group(0),
                name,
            )

    def test_best_deals_use_live_prices_and_affiliate_marks(self):
        live_prices = {
            f"{o['price_usd_approx']:,.2f}"
            for o in self.latest["offers"]
            if o.get("in_stock") and o.get("price_usd_approx") is not None
        }
        for name, html in self.pages.items():
            block = html.split('id="best-deals"', 1)[1].split('id="browse-category"', 1)[0]
            prices = re.findall(r'class="deal-now">(?:≈ )?\$([\d,]+\.\d{2})', block)
            self.assertGreaterEqual(len(prices), 3, name)
            for price in prices:
                self.assertIn(price, live_prices, f"{name} shows a price that is not a live offer: {price}")
            self.assertIn(">Buy", block, name)
            if 'rel="sponsored' in block:
                self.assertIn('class="aff"', block, name)

    def test_style_layouts_are_structurally_distinct(self):
        s1 = self.pages["home-preview-1"]
        s2 = self.pages["home-preview-2"]
        s3 = self.pages["home-preview-3"]
        self.assertIn('class="hp hp-1"', s1)
        self.assertIn('class="hp-deal-grid"', s1)
        self.assertIn('class="hp hp-2"', s2)
        self.assertIn('class="deal-feed"', s2)
        self.assertIn('class="hp-cat-cards"', s2)
        self.assertIn('class="hp-dotd hp-dotd-feature"', s2)
        self.assertLess(s2.find('id="deal-of-the-day"'), s2.find('id="popular"'))
        self.assertIn('class="hp hp-3"', s3)
        self.assertIn('class="hp-bento-grid"', s3)
        self.assertIn('class="hp-bento-deal"', s3)


if __name__ == "__main__":
    unittest.main()
