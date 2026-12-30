"""Price per TH/s on /models/, model pages, and llms.txt. Run after `python3 build_site.py`."""
import json
import os
import re
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())
sys.path.insert(0, str(ROOT))


def read(path):
    return (SITE / path.strip("/") / "index.html").read_text() if path != "/" else (SITE / "index.html").read_text()


def usd(o):
    return o.get("price_usd_approx")


def hashrate_ths(model):
    if model.get("hashrate_ths"):
        return float(model["hashrate_ths"])
    if model.get("hashrate_ghs"):
        return float(model["hashrate_ghs"]) / 1000.0
    return None


class PricePerThModels(unittest.TestCase):
    def test_default_style_is_a_sortable_column(self):
        html = read("/models/")
        self.assertIn('data-pth-style="A"', html)
        self.assertIn('class="az az-style-a"', html)
        self.assertIn('data-az-sort="pth"', html)
        self.assertIn("/TH", html)

    def test_sort_script_binds_after_the_list_exists(self):
        """The live bug: the sort IIFE ran while parsing, before #az-list existed, and returned without binding clicks."""
        html = read("/models/")
        m = re.search(r"<script>(\(function\(\)\{.*?data-az-sort.*?)</script>", html, re.S)
        self.assertIsNotNone(m, "models page is missing the sort script")
        script = m.group(1)
        self.assertIn("addEventListener('click'", script)
        waits_for_dom = "DOMContentLoaded" in script or "document.readyState" in script
        list_at = html.find('id="az-list"')
        self.assertGreater(list_at, 0)
        self.assertTrue(
            waits_for_dom or m.start() > list_at,
            "sort script looks up #az-list before that element is parsed, so clicks never bind",
        )
        # Empty price / $/TH values must sort last (Infinity), matching the dash rows.
        self.assertIn("Infinity", script)

    def test_each_live_model_shows_in_stock_usd_over_hashrate(self):
        html = read("/models/")
        llms = (SITE / "llms.txt").read_text()
        live_models = {o["model"] for o in LATEST["offers"]}
        for mid, model in LATEST["models"].items():
            if mid not in live_models or mid in ("bitaxe-supra", "bitaxe-ultra"):
                continue
            ins = [o for o in LATEST["offers"] if o["model"] == mid and o.get("stock_status") == "in_stock" and usd(o) is not None]
            hr = hashrate_ths(model)
            block = re.search(rf'href="/models/{re.escape(mid)}/"[^>]*>.*?</li>', html, re.S)
            self.assertIsNotNone(block, mid)
            card = block.group(0)
            line = next(x for x in llms.splitlines() if f"/models/{mid}/" in x)
            if ins and hr:
                best = min(ins, key=usd)
                expect = usd(best) / hr
                shown = f"${expect:,.2f}/TH"
                self.assertIn(shown, card, mid)
                self.assertIn(f"${expect:,.2f} per TH/s", line, mid)
                page = read(f"/models/{mid}/")
                self.assertIn(f"${expect:,.2f}/TH", page, mid)
            else:
                self.assertRegex(card, r">–(?:/TH)?<", mid)
                self.assertIn("– per TH/s", line, mid)

    def test_hashrate_helper_accepts_ghs_and_missing(self):
        import build_site as B
        self.assertAlmostEqual(B.model_hashrate_ths({"hashrate_ths": 1.2}), 1.2)
        self.assertAlmostEqual(B.model_hashrate_ths({"hashrate_ghs": 650}), 0.65)
        self.assertAlmostEqual(B.model_hashrate_ths({"hashrate": "777 GH/s"}), 0.777)
        self.assertIsNone(B.model_hashrate_ths({}))
        self.assertEqual(B.fmt_pth(None), "–")
        self.assertEqual(B.fmt_pth(48.333), "$48.33/TH")

    def test_style_switch_values(self):
        import build_site as B
        self.assertIn(B.PRICE_TH_STYLE, ("A", "B", "C"))
        self.assertEqual((os.environ.get("PRICE_TH_STYLE") or "A").strip().upper() if (os.environ.get("PRICE_TH_STYLE") or "A").strip().upper() in ("A", "B", "C") else "A", B.PRICE_TH_STYLE)


if __name__ == "__main__":
    unittest.main()
