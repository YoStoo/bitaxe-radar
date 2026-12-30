"""Ask radar upgrades: PSU status, earnings figures, 15/min limiter, buy buttons, prompt chips.
Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def radar():
    raw = (SITE / "data.js").read_text()
    return json.loads(raw[len("window.RADAR = "):].rstrip().rstrip(";"))


class AskData(unittest.TestCase):
    def test_offers_have_psu_included_status(self):
        offers = radar()["latest"]["offers"]
        self.assertTrue(offers)
        for o in offers:
            self.assertIn(o.get("psu_included"), ("yes", "no", "unknown"), o.get("id"))
        gamma_ss = next(o for o in offers if o["id"] == "solosatoshi:bitaxe-gamma")
        self.assertIn("Power Supply: North America", gamma_ss.get("config") or "")
        self.assertEqual(gamma_ss["psu_included"], "unknown")
        merch = next((o for o in offers if o["seller"] == "bitcoinmerch" and o["model"] == "bitaxe-gamma"), None)
        if merch:
            self.assertEqual(merch["psu_included"], "yes")

    def test_models_have_earn_and_power_figures(self):
        latest = radar()["latest"]
        g = latest["models"]["bitaxe-gamma"]
        if "earn_usd_day" not in g:
            self.skipTest("network inputs stale; estimates hidden by design")
        self.assertIsInstance(g["earn_usd_day"], (int, float))
        self.assertIsInstance(g["earn_usd_month"], (int, float))
        self.assertIsInstance(g["power_usd_day"], (int, float))
        self.assertIsInstance(g["power_usd_month"], (int, float))
        self.assertEqual(g["power_rate"], 0.15)
        self.assertGreater(g["power_usd_day"], g["earn_usd_day"])
        self.assertAlmostEqual(g["power_usd_day"], 0.065, places=3)

    def test_radar_ask_includes_affiliate_map(self):
        html = (SITE / "index.html").read_text()
        i = html.index("window.RADAR_ASK=") + len("window.RADAR_ASK=")
        cfg, _ = json.JSONDecoder().raw_decode(html[i:])
        self.assertIn("affiliate", cfg)
        self.assertEqual(cfg["affiliate"].get("solosatoshi"), "aff/8840/")
        self.assertEqual(cfg["affiliate"].get("projecthash"), "ref=bitaxe-radar-b6c")


class AskWorkerConfig(unittest.TestCase):
    def test_ask_has_its_own_15_per_minute_limiter(self):
        toml = (ROOT / "worker" / "wrangler.toml").read_text()
        self.assertIn('name = "ASK_RATE_LIMITER"', toml)
        block = toml.split('name = "ASK_RATE_LIMITER"', 1)[1]
        self.assertRegex(block, r"limit = 15")
        signup = toml.split('name = "RATE_LIMITER"', 1)[1].split("[[", 1)[0]
        self.assertRegex(signup, r"limit = 5")
        ask = (ROOT / "worker" / "src" / "ask.js").read_text()
        self.assertIn("ASK_RATE_LIMITER", ask)
        self.assertNotIn("env.RATE_LIMITER", ask)


class AskFrontend(unittest.TestCase):
    def test_homepage_mobile_keeps_ask_visible(self):
        js = (SITE / "chat-widget.js").read_text()
        css = (SITE / "style.css").read_text()
        self.assertIn("isHome()", js)
        self.assertIn("keep the Ask button visible", js)
        self.assertIn("body:has(.home-hero) #radar-ask-bubble", css)

    def test_buy_buttons_skip_out_of_stock(self):
        api = (SITE / "ask-api.js").read_text()
        self.assertIn("o.in_stock && !o.stale", api)
        widget = (SITE / "chat-widget.js").read_text()
        self.assertIn("if (!buy) return", widget)


if __name__ == "__main__":
    unittest.main()
