"""Supra Hex 701 is its own model, not a Bitaxe 702 listing. Run after `python3 build_site.py`."""
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())


def read(path):
    return (SITE / path.strip("/") / "index.html").read_text()


class SupraHex701(unittest.TestCase):
    def test_offer_is_not_on_the_702(self):
        offers_702 = [o for o in LATEST["offers"] if o["model"] == "bitaxe-702"]
        self.assertTrue(offers_702)
        for o in offers_702:
            self.assertNotIn("701", o.get("title") or "")
            self.assertNotEqual(o["seller"], "projecthash")
            self.assertNotIn("supra-hex-701", o.get("url") or "")
        page = read("/models/bitaxe-702/")
        self.assertNotIn("Supra Hex 701 4.2", page)
        self.assertNotIn("projecthash.net/miners/bitaxe-supra-hex-701", page)
        self.assertIn("Bitaxe.de", page)

    def test_701_has_its_own_page_and_specs(self):
        self.assertIn("supra-hex-701", LATEST["models"])
        model = LATEST["models"]["supra-hex-701"]
        self.assertEqual(model["hashrate_ths"], 4.2)
        self.assertEqual(model["watts"], 75)
        self.assertEqual(model["chip"], "6x BM1368")
        offers = [o for o in LATEST["offers"] if o["model"] == "supra-hex-701"]
        self.assertTrue(offers)
        self.assertTrue(all(o["seller"] == "projecthash" for o in offers))
        page = read("/models/supra-hex-701/")
        self.assertIn("<h1>Supra Hex 701</h1>", page)
        self.assertIn("75 W", page)
        self.assertIn("4.2 TH/s", page)
        self.assertIn("not the Bitaxe 702", page)
        self.assertIn("ref=bitaxe-radar-b6c", page)
        self.assertIn('class="aff"', page)
        models = read("/models/")
        self.assertIn('href="/models/supra-hex-701/"', models)
        self.assertIn('href="/models/bitaxe-702/"', models)


if __name__ == "__main__":
    unittest.main()
