"""Should I mine? calculator at /calculator/. Run after `python3 build_site.py`."""
import json
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
NET = json.loads((ROOT / "data" / "network.json").read_text())

JS = r"""
const fs = require('fs');
global.window = {};
eval(fs.readFileSync(process.argv[1], 'utf8'));
const inp = JSON.parse(fs.readFileSync(0, 'utf8'));
const M = window.RadarMine;
const hp = M.hashpriceUsdPerThDay(inp.net);
const out = M.estimate(inp.miner, inp.net, inp.kwh, inp.opts || {});
process.stdout.write(JSON.stringify({hp, out}));
"""


def run_js(miner, kwh, opts=None, net=None):
    payload = {"miner": miner, "net": net or NET, "kwh": kwh, "opts": opts or {}}
    raw = subprocess.run(["node", "-e", JS, str(SITE / "mine.js")], input=json.dumps(payload),
                         capture_output=True, text=True, check=True).stdout
    return json.loads(raw)


class MiningCalc(unittest.TestCase):
    def test_s21_revenue_is_hashrate_times_hashprice(self):
        got = run_js({"ths": 234, "watts": 3510, "price": 3300, "solo": False}, 0.08)
        hp = got["hp"]
        self.assertGreater(hp, 0)
        self.assertAlmostEqual(got["out"]["revDay"], 234 * hp, places=6)
        power = 3510 / 1000 * 24 * 0.08
        self.assertAlmostEqual(got["out"]["powerDay"], power, places=6)
        self.assertAlmostEqual(got["out"]["netDay"], 234 * hp - power, places=6)

    def test_doubling_btc_doubles_revenue(self):
        base = run_js({"ths": 1.2, "watts": 18, "price": 100, "solo": True}, 0.15)
        doubled = run_js({"ths": 1.2, "watts": 18, "price": 100, "solo": True}, 0.15, {"doubleBtc": True})
        self.assertAlmostEqual(doubled["out"]["revDay"], base["out"]["revDay"] * 2, places=6)
        self.assertAlmostEqual(doubled["out"]["powerDay"], base["out"]["powerDay"], places=6)

    def test_gamma_solo_wait_uses_network_hashrate(self):
        got = run_js({"ths": 1.2, "watts": 18, "price": 100, "solo": True}, 0.15)
        years = (NET["network_hashrate_hs"] / 1.2e12) * 600 / (365.25 * 24 * 3600)
        self.assertAlmostEqual(got["out"]["soloYears"], years, places=4)
        hosted = run_js({"ths": 234, "watts": 3510, "price": 3300, "solo": False}, 0.08)
        self.assertIsNone(hosted["out"]["soloYears"])

    def test_page_nav_sitemap_and_fallback(self):
        page = SITE / "calculator" / "index.html"
        self.assertTrue(page.exists(), "run build_site.py first")
        html = page.read_text()
        self.assertIn('id="mine-form"', html)
        self.assertIn('src="/mine.js"', html)
        self.assertIn("DOMContentLoaded", (SITE / "mine.js").read_text())
        self.assertIn("mempool.space/api/v1/prices", (SITE / "mine.js").read_text())
        self.assertIn("mempool.space/api/v1/mining/hashrate/3d", (SITE / "mine.js").read_text())
        self.assertIn("bitaxe-gamma", html)
        self.assertIn("s21-pro", html)
        self.assertIn("s21-xp", html)
        self.assertIn("What if BTC doubles?", html)
        self.assertIn("2028", html)
        self.assertIn("Not financial advice", html)
        self.assertIn("ref=bitaxe-radar-b6c", html)
        self.assertIn("Affiliate link", html)
        self.assertIn('data-mine-style="A"', html)
        self.assertIn("/calculator/", (SITE / "sitemap.xml").read_text())
        self.assertIn("/calculator/", (SITE / "llms.txt").read_text())
        home = (SITE / "index.html").read_text()
        self.assertIn('href="/calculator/"', home)
        self.assertIn("window.RADAR_MINE=", html)
        self.assertIn('"subsidy_btc"', html)

    def test_shop_sort_headers_still_present(self):
        html = (SITE / "shops" / "project-hash" / "index.html").read_text()
        self.assertIn('data-shop-sort="price"', html)
        self.assertIn("DOMContentLoaded", html)


if __name__ == "__main__":
    unittest.main()
