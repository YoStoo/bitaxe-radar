"""Indexing content: unique model copy, distinct category pages, sitemap dates, schema cleanup."""
import json
import re
import unittest
from html.parser import HTMLParser
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"

PRIORITY = [
    "avalon-mini-3", "avalon-nano-3s", "bitaxe-gamma-hex", "bitaxe-naja-duo", "bitforge-nano",
    "braiins-bmm-101", "dcentral-stealthminer", "gekko-kbox-22", "gekko-terminus-a2x",
    "hammer-bc04", "hammer-bc08", "hammer-thor-p2", "hammer-thor-x1", "heatbit-bitair", "nerdoctaxe",
]
NEVER = [
    "/deals/", "/price-per-th/", "/how-we-track/",
    "/models/bitaxe-gt-801/", "/models/nerdaxe-gaia/", "/models/nerdqaxe-pp/", "/models/nmqaxe-nexus/",
    "/sellers/bitcoinmerch/", "/sellers/bitaxede/", "/sellers/powermining/",
    "/compare/bitaxe-gamma-vs-bitaxe-gt-801/", "/compare/nerdqaxe-pp-vs-nerdaxe-gaia/",
    "/guides/bitcoin-mining-heat-your-home/",
]


class Text(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts, self.skip = [], 0

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self.skip += 1

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self.skip:
            self.skip -= 1

    def handle_data(self, data):
        if not self.skip:
            self.parts.append(data)


def words(path):
    html = (SITE / path.strip("/") / "index.html").read_text()
    main = re.search(r"<main[\s\S]*?</main>", html)
    p = Text()
    p.feed(main.group(0) if main else html)
    return re.findall(r"[A-Za-z0-9']+", " ".join(p.parts))


def shingles(ws, n=5):
    return {tuple(ws[i:i + n]) for i in range(max(0, len(ws) - n + 1))}


class IndexingContent(unittest.TestCase):
    def test_solar_guide_answers_the_question(self):
        html = (SITE / "guides/solar-bitcoin-mining/index.html").read_text()
        self.assertIn("Can solar power a Bitcoin miner?", html)
        self.assertIn("Worked example", html)
        self.assertIn("peak sun hours", html)
        self.assertIn("Daytime-only", html)
        self.assertGreater(len(words("/guides/solar-bitcoin-mining/")), 800)
        gamma = (SITE / "models/bitaxe-gamma/index.html").read_text()
        heat = (SITE / "models/avalon-mini-3/index.html").read_text()
        calc = (SITE / "heat-calculator/index.html").read_text()
        for page in (gamma, heat, calc):
            self.assertIn("/guides/solar-bitcoin-mining/", page)

    def test_priority_models_have_unique_sections(self):
        for mid in PRIORITY:
            html = (SITE / "models" / mid / "index.html").read_text()
            self.assertIn("fit, rivals, and price log", html, mid)
            self.assertIn("SQLite price log", html, mid)
            self.assertIn("Skip ", html, mid)

    def test_solo_and_pool_are_not_card_copies(self):
        solo = (SITE / "solo-miners/index.html").read_text()
        pool = (SITE / "pool-miners/index.html").read_text()
        self.assertIn("Solo mining at home, in plain words", solo)
        self.assertIn("Pool mining at home, in plain words", pool)
        miners = shingles(words("/miners/"))
        solo_j = len(shingles(words("/solo-miners/")) & miners) / len(shingles(words("/solo-miners/")) | miners)
        pool_j = len(shingles(words("/pool-miners/")) & miners) / len(shingles(words("/pool-miners/")) | miners)
        self.assertLess(solo_j, 0.45, solo_j)
        self.assertLess(pool_j, 0.28, pool_j)

    def test_best_pages_have_buying_advice(self):
        for slug, needle in (("beginners", "How to choose a first miner"),
                             ("quiet", "What quiet actually means here"),
                             ("under-100", "Buying under $100")):
            html = (SITE / "best" / slug / "index.html").read_text()
            self.assertIn(needle, html)
            self.assertGreaterEqual(html.count("<details>"), 4)

    def test_heating_page_answers_search_questions(self):
        html = (SITE / "best/heating-a-room/index.html").read_text()
        self.assertIn("Which Bitcoin miners double as safe space heaters for a bedroom?", html)
        self.assertIn("Recommended Bitcoin mining heaters safe around kids and pets", html)
        self.assertIn('"FAQPage"', html)
        self.assertIn("/best/heating-a-room/", (SITE / "best/index.html").read_text())
        self.assertIn("/best/heating-a-room/", (SITE / "guides/how-heater-miners-work/index.html").read_text())
        self.assertIn("/guides/bitcoin-mining-heat-your-home/", html)

    def test_never_crawled_pages_have_contextual_links(self):
        corpus = "\n".join([
            (SITE / "index.html").read_text(),
            (SITE / "models/bitaxe-gamma/index.html").read_text(),
            (SITE / "where-to-buy-bitaxe/index.html").read_text(),
            (SITE / "miners/index.html").read_text(),
            (SITE / "best/heating-a-room/index.html").read_text(),
            (SITE / "models/nerdaxe-gaia/index.html").read_text(),
            (SITE / "models/nerdqaxe-pp/index.html").read_text(),
        ])
        for path in NEVER:
            self.assertIn(f'href="{path}"', corpus, path)

    def test_sitemap_lastmod_is_a_date_not_a_refresh_timestamp(self):
        sm = (SITE / "sitemap.xml").read_text()
        mods = re.findall(r"<lastmod>(.*?)</lastmod>", sm)
        self.assertTrue(mods)
        for lm in mods:
            self.assertRegex(lm, r"^\d{4}-\d{2}-\d{2}$")
        state = json.loads((ROOT / "data/sitemap_state.json").read_text())
        self.assertEqual(len(state), len(mods))

    def test_compare_pages_drop_product_type(self):
        html = (SITE / "compare/avalon-nano-3s-vs-hammer-bc04/index.html").read_text()
        lds = re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        types = []
        for raw in lds:
            obj = json.loads(raw)
            types.append(obj.get("@type"))
            for node in obj.get("about") or []:
                types.append(node.get("@type"))
        self.assertNotIn("Product", types)

    def test_merchant_images_when_file_exists(self):
        checked = []
        for page in sorted((SITE / "models").glob("*/index.html")):
            mid = page.parent.name
            if not (SITE / "img/models" / f"{mid}.webp").exists():
                continue
            html = page.read_text()
            if 'http-equiv="refresh"' in html:
                continue      # no listings today: the URL redirects, so there is no Product schema
            lds = [json.loads(raw) for raw in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]
            ld = next((obj for obj in lds if obj.get("@type") == "Product"), None)
            self.assertIsNotNone(ld, mid)
            image = ld["image"]
            url = image["url"] if isinstance(image, dict) else image
            self.assertTrue(url.endswith(f"/img/models/{mid}.webp"), mid)
            checked.append(mid)
        self.assertTrue(checked, "expected at least one built model page with a merchant photo")
        for mid in ("gekko-kbeast-50", "nerdqx", "bitaxe-gamma"):
            if (SITE / "models" / mid / "index.html").exists() and 'http-equiv="refresh"' not in (SITE / "models" / mid / "index.html").read_text():
                self.assertIn(mid, checked)


if __name__ == "__main__":
    unittest.main()
