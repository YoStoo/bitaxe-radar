"""Homepage Most Popular Miners carousel and All miners density views.
Run after `python3 build_site.py`."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class PopularCarousel(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = read("/")
        cls.block = cls.home.split('id="popular"', 1)[1].split("</section>", 1)[0]

    def test_header_has_see_all_and_carousel_buttons(self):
        self.assertIn("Most Popular Miners", self.block)
        self.assertIn('class="see-all"', self.block)
        self.assertIn("SEE ALL", self.block)
        self.assertIn('href="/miners/"', self.block)
        self.assertIn("data-pop-prev", self.block)
        self.assertIn("data-pop-next", self.block)
        self.assertIn("←", self.block)
        self.assertIn("→", self.block)
        self.assertIn('id="pop-track"', self.block)
        self.assertIn("/popular.js", self.home)

    def test_cards_are_ranked_from_prices_without_extra_buttons(self):
        cards = re.findall(r'<article class="card pop-card">.*?</article>', self.block, re.S)
        self.assertGreaterEqual(len(cards), 10)
        self.assertLessEqual(len(cards), 15)
        for i, card in enumerate(cards, 1):
            self.assertIn(f'<span class="pop-rank">#{i}</span>', card)
            self.assertIn("From:", card)
            self.assertRegex(card, r'href="/models/[a-z0-9-]+/"')
            self.assertNotIn(">Compare</a>", card)
            self.assertNotIn(">Buy", card)
            self.assertNotIn("In stock", card)
        self.assertRegex(cards[0], r'<b class="from-price">(?:≈ )?\$[\d,]+\.\d{2}</b>')
        self.assertNotIn("Sold out", self.block)

    def test_discount_pills_use_a_minus_percent_when_present(self):
        pills = re.findall(r'<span class="pct-pill">([^<]+)</span>', self.block)
        for pill in pills:
            self.assertRegex(pill, r"^-\d+%$")

    def test_carousel_css_shows_five_cards_on_desktop(self):
        css = (SITE / "style.css").read_text()
        self.assertIn(".pop-track{", css)
        self.assertIn("calc((100% - 48px) / 5)", css)
        self.assertIn(".pop-rank{", css)
        self.assertIn(".see-all{", css)
        js = (SITE / "popular.js").read_text()
        self.assertIn("data-pop-prev", js)
        self.assertIn("scrollBy", js)


class MinersRevamp(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.page = read("/miners/")

    def test_verbose_outlet_helper_is_gone_and_rate_box_is_compact(self):
        self.assertNotIn("A miner at or under 1,500 W fits a normal", self.page)
        self.assertNotIn('class="hint outlet-help"', self.page)
        self.assertIn('class="ratebox ratebox-sm"', self.page)
        self.assertIn("Electricity", self.page)
        css = (SITE / "style.css").read_text()
        self.assertIn(".ratebox.ratebox-sm{", css)
        self.assertIn("body.miners-page .filters{", css)

    def test_view_switcher_has_five_three_detailed_and_table(self):
        self.assertIn('data-view="5"', self.page)
        self.assertIn('data-view="3"', self.page)
        self.assertIn('data-view="1"', self.page)
        self.assertIn(">1 Detailed</button>", self.page)
        self.assertIn('data-view="table"', self.page)
        self.assertIn("radar-miners-view", self.page)
        self.assertIn("miners-5", self.page)
        css = (SITE / "style.css").read_text()
        self.assertIn("body.miners-5 #grid{", css)
        self.assertIn("body.miners-3 #grid{", css)
        self.assertIn("body.miners-1 #grid{", css)

    def test_detailed_cards_include_a_mini_price_table(self):
        cards = re.findall(r'<article class="card miner-card".*?</article>', self.page, re.S)
        self.assertGreaterEqual(len(cards), 10)
        with_table = [c for c in cards if 'class="mini-prices"' in c]
        self.assertGreaterEqual(len(with_table), 8)
        sample = with_table[0]
        self.assertIn("<th>Shop</th>", sample)
        self.assertIn("<th>Stock</th>", sample)
        self.assertIn(">Buy", sample)
        self.assertRegex(sample, r'class="badge b-(in_stock|out_of_stock|preorder|backorder)"')
        self.assertIn("From:", sample)
        self.assertIn('href="/models/', sample)


if __name__ == "__main__":
    unittest.main()
