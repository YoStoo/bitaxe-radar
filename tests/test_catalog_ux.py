"""UX & transparency upgrades: shipping notes, outlet helper, catalog filters, variants, glossary.
Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

import catalog_ux as UX
import glossary as GLOSS

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())
MODELS = LATEST["models"]


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class OutletAndNoise(unittest.TestCase):
    def test_1500w_threshold(self):
        self.assertEqual(UX.OUTLET_120V_MAX_W, 1500)
        self.assertEqual(UX.outlet_kind({"watts": 18}), "120")
        self.assertEqual(UX.outlet_kind({"watts": 1500}), "120")
        self.assertEqual(UX.outlet_kind({"watts": 1500.1}), "240")
        self.assertEqual(UX.outlet_kind({"watts": 400, "heat_watts": 1500}), "120")
        self.assertEqual(UX.outlet_kind({"watts": 1674}), "240")

    def test_avalon_q_is_the_240v_miner_in_live_data(self):
        q = MODELS["avalon-q"]
        self.assertGreater(q["watts"], 1500)
        self.assertEqual(UX.outlet_kind(q), "240")
        self.assertEqual(UX.outlet_kind(MODELS["bitaxe-gamma"]), "120")
        self.assertEqual(UX.outlet_kind(MODELS["heatbit-maxi"]), "120")

    def test_noise_buckets(self):
        self.assertEqual(UX.noise_class(0), "whisper")
        self.assertEqual(UX.noise_class(29), "whisper")
        self.assertEqual(UX.noise_class(30), "whisper")
        self.assertEqual(UX.noise_class(36), "quiet")
        self.assertEqual(UX.noise_class(45), "quiet")
        self.assertEqual(UX.noise_class(51), "loud")
        self.assertEqual(UX.noise_class(None), "")


class ShippingNotes(unittest.TestCase):
    def test_never_invents_dollar_shipping(self):
        for sid in LATEST["sellers"]:
            note = UX.shipping_note(sid)
            self.assertIn("+ shipping (varies by region)", note)
            self.assertNotRegex(note, r"\$\d")

    def test_cards_and_price_tables_show_shipping_and_ships_from(self):
        miners = read("/miners/")
        self.assertIn("+ shipping (varies by region)", miners)
        self.assertIn("Ships from", miners)
        gamma = read("/models/bitaxe-gamma/")
        self.assertIn("+ shipping (varies by region)", gamma)
        self.assertIn("Ships from Houston, Texas", gamma)
        self.assertIn("Affiliate link", gamma)
        self.assertIn("*", gamma)

    def test_canada_shop_keeps_import_caveat(self):
        self.assertIn("US import costs may apply", UX.shipping_note("dcentral"))
        self.assertIn("EU delivery only", UX.shipping_note("bitaxede"))


class CatalogFiltersAndTable(unittest.TestCase):
    def test_outlet_noise_price_filters_and_sorts(self):
        h = read("/miners/")
        self.assertIn("Which outlet do you have?", h)
        self.assertIn('name="outlet"', h)
        self.assertIn('name="noise"', h)
        self.assertIn('name="max"', h)
        self.assertIn('name="stock"', h)
        self.assertIn("Lowest price", h)
        self.assertIn("Quietest", h)
        self.assertIn("Highest hashrate", h)
        self.assertIn("Best efficiency", h)
        self.assertNotIn("A miner at or under 1,500 W fits a normal", h)
        self.assertIn("120V wall outlet", h)
        self.assertIn("data-outlet=", h)
        self.assertIn("data-noise=", h)
        self.assertIn("data-jth=", h)

    def test_cards_table_toggle_defaults_to_cards(self):
        h = read("/miners/")
        self.assertIn('data-view="5"', h)
        self.assertIn('data-view="3"', h)
        self.assertIn('data-view="1"', h)
        self.assertIn('data-view="table"', h)
        self.assertIn('id="mtable"', h)
        self.assertIn("radar-miners-view", h)
        self.assertIn('id="grid"', h)
        self.assertRegex(h, r'id="mtable"[^>]*hidden')
        self.assertIn("Lowest price", h)
        table = h.split('id="mtable"', 1)[1]
        for col in ("Miner", "Hashrate", "Watts", "Outlet", "Noise", "Lowest price"):
            self.assertIn(col, table)


class Variants(unittest.TestCase):
    def test_gamma_family_switcher_links_siblings(self):
        h = read("/models/bitaxe-gamma/")
        self.assertIn("TH/s version", h)
        self.assertIn('class="variants"', h)
        self.assertIn("/models/bitaxe-gamma-duo/", h)
        self.assertIn("/models/bitaxe-gt-801/", h)
        self.assertIn("/models/bitaxe-gamma-hex/", h)
        self.assertIn('aria-current="page"', h)

    def test_single_model_still_gets_hashrate_badge(self):
        # Bitaxe Touch is not in a multi-variant family.
        h = read("/models/bitaxe-touch/")
        self.assertIn("TH/s version", h)
        self.assertNotIn('<nav class="variants"', h)

    def test_family_helper_needs_two_live_members(self):
        name, sibs = UX.live_siblings("bitaxe-gamma", {"bitaxe-gamma", "bitaxe-gt-801"})
        self.assertEqual(name, "Bitaxe Gamma")
        self.assertEqual(sibs, ["bitaxe-gamma", "bitaxe-gt-801"])
        name, sibs = UX.live_siblings("bitaxe-touch", {"bitaxe-touch"})
        self.assertEqual(sibs, [])


class GlossaryAndHowWeCalculate(unittest.TestCase):
    def test_glossary_page_search_pills_and_term_count(self):
        self.assertGreaterEqual(len(GLOSS.TERMS), 25)
        self.assertLessEqual(len(GLOSS.TERMS), 35)
        h = read("/glossary/")
        self.assertIn("<h1>Beginner glossary</h1>", h)
        self.assertIn('id="g-q"', h)
        self.assertIn("data-gcat=", h)
        self.assertIn("/glossary.js", h)
        for word in ("Hashrate", "ASIC", "Solo mining", "Pool mining", "Stratum", "120V vs 240V", "J/TH"):
            self.assertIn(word, h)
        ids = [t["id"] for t in GLOSS.TERMS]
        self.assertEqual(len(ids), len(set(ids)))

    def test_glossary_in_nav_footer_guides_and_sitemap(self):
        self.assertIn('href="/glossary/"', read("/"))
        self.assertIn('href="/glossary/"', read("/guides/"))
        sitemap = (SITE / "sitemap.xml").read_text()
        self.assertIn("https://bitaxeradar.com/glossary/", sitemap)
        self.assertIn("/glossary/", (SITE / "llms.txt").read_text())

    def test_slim_price_table_before_you_buy_and_shop_info_links(self):
        h = read("/models/bitaxe-gamma/")
        self.assertIn('class="offers slim"', h)
        table = h.split('class="offers slim"', 1)[1].split("</table>", 1)[0]
        self.assertIn(">Stock<", table)
        self.assertNotIn(">Details<", table)
        self.assertIn("In stock", table)
        self.assertIn("Ships from Houston, Texas", table)
        self.assertIn("Before you buy", h)
        self.assertIn("120V wall outlet", h)
        self.assertIn("Wi-Fi web UI setup", h)
        self.assertNotIn("About these shops", h)
        self.assertIn('class="shop-info"', table)
        self.assertIn('href="/shops/solo-satoshi/"', table)
        data = (SITE / "data.js").read_text()
        self.assertIn('"ships":"Houston, Texas"', data)
        self.assertIn('"outlet_label":"120V wall outlet"', data)
        self.assertIn("/feedback.js", read("/"))

    def test_how_we_calculate_on_model_and_calculators(self):
        for path in ("/models/bitaxe-gamma/", "/models/avalon-q/", "/solo-odds/", "/faq/", "/heat-calculator/"):
            h = read(path)
            self.assertIn("How we calculate this", h, path)
            self.assertIn("howcalc", h, path)
        gamma = read("/models/bitaxe-gamma/")
        self.assertIn("Block subsidy", gamma)
        self.assertIn("mempool.space", gamma)
        self.assertIn("/kWh", gamma)


class ThemeStillHolds(unittest.TestCase):
    def test_new_pages_keep_theme_toggle_and_css_vars(self):
        css = (SITE / "style.css").read_text()
        self.assertIn("html[data-theme=\"light\"]", css)
        self.assertIn(".ship-note", css)
        self.assertIn(".howcalc", css)
        self.assertIn(".gterm", css)
        self.assertIn(".cards[hidden]", css)
        self.assertIn("#mtable[hidden]", css)
        for path in ("/miners/", "/glossary/", "/models/bitaxe-gamma/"):
            h = read(path)
            self.assertIn('class="theme-toggle"', h)
            self.assertIn('src="/theme.js"', h)


if __name__ == "__main__":
    unittest.main()
