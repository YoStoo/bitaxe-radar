"""Verified Bitaxe wins fact box on /solo-wins/. Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
PAGE = SITE / "solo-wins" / "index.html"
DATA = ROOT / "data" / "bitaxe_wins.json"
SOLO = ROOT / "data" / "solo_wins.json"


def box():
    t = PAGE.read_text()
    m = re.search(r'<section class="bitaxe-wins".*?</section>', t, re.S)
    assert m, "Bitaxe wins fact box missing"
    return m.group(0), t


class BitaxeWinsBox(unittest.TestCase):
    def test_box_sits_above_recent_wins(self):
        b, page = box()
        self.assertIn("Has a Bitaxe ever found a Bitcoin block?", b)
        self.assertLess(page.index('class="bitaxe-wins"'), page.index('id="h-list"'))
        self.assertLess(page.index("</header>"), page.index('class="bitaxe-wins"'))

    def test_count_matches_documented_entries(self):
        b, _ = box()
        wins = json.loads(DATA.read_text())["wins"]
        n = len(wins)
        word = "block" if n == 1 else "blocks"
        self.assertIn(f"Yes — {n} documented Bitcoin {word}.", b)
        self.assertEqual(b.count("on mempool.space"), n)

    def test_each_entry_matches_on_chain_solo_wins(self):
        b, _ = box()
        curated = json.loads(DATA.read_text())["wins"]
        solo = {w["height"]: w for w in json.loads(SOLO.read_text())["wins"]}
        for w in curated:
            live = solo[w["height"]]
            self.assertEqual(live["hash"], w["hash"])
            self.assertEqual(live["time"], w["time"])
            self.assertEqual(live["pool"], w["pool"])
            self.assertAlmostEqual(live["reward_btc"], w["reward_btc"])
            self.assertIn(f'https://mempool.space/block/{w["height"]}', b)
            self.assertIn(f'Block {w["height"]:,} on mempool.space', b)
            self.assertIn(w["pool"], b)
            self.assertIn(f'{w["reward_btc"]:.3f} BTC', b)
            self.assertIn(w["source_url"], b)
            self.assertIn(w["source_label"], b)
            self.assertIn(w["note"], b)

    def test_omits_unverified_gamma_claim(self):
        b, _ = box()
        self.assertNotIn("889975", b)
        self.assertNotIn("889,975", b)
        heights = [w["height"] for w in json.loads(DATA.read_text())["wins"]]
        self.assertNotIn(889975, heights)

    def test_explains_unknown_devices(self):
        b, page = box()
        self.assertIn("The blockchain does not record the mining device", b)
        self.assertIn("pool logs, pool operators, or owner reports", b)
        self.assertIn("Most rows below still say Device: unknown", b)
        self.assertIn("the blockchain never stores miner hardware", b)
        self.assertIn('<span class="dev unk">Device: unknown</span>', page)

    def test_no_internal_or_hype_text(self):
        b, _ = box()
        self.assertIsNone(re.search(r"TODO|placeholder|lorem|guaranteed|you will win", b, re.I))
        css = (SITE / "style.css").read_text()
        self.assertIn(".bitaxe-wins", css)
        self.assertIn('html[data-theme="light"]', css)


if __name__ == "__main__":
    unittest.main()
