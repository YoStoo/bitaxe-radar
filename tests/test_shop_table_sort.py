"""Sortable miner tables on /shops/<shop>/. Run after `python3 build_site.py`."""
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
import shop_info as SHOPS  # noqa: E402


def read(path):
    return (SITE / path.strip("/") / "index.html").read_text()


class ShopTableSort(unittest.TestCase):
    def test_every_shop_miner_table_has_sortable_headers(self):
        seen = 0
        for sid, slug in SHOPS.SHOP_SLUGS.items():
            page_path = SITE / "shops" / slug / "index.html"
            if not page_path.exists():
                continue
            html = page_path.read_text()
            offers = [o for o in LATEST["offers"] if o["seller"] == sid]
            if not offers:
                self.assertNotIn('id="shop-offers"', html, slug)
                continue
            seen += 1
            self.assertIn('id="shop-offers"', html, slug)
            self.assertIn('data-sort-style="A"', html, slug)
            for key, label in (("miner", "Miner"), ("price", "Price"), ("stock", "Stock")):
                self.assertRegex(
                    html,
                    rf'<th[^>]*aria-sort="none"[^>]*>\s*<button type="button" class="shop-sort" data-shop-sort="{key}">{label}',
                    f"{slug} {key}",
                )
            self.assertNotIn('data-shop-sort="buy"', html, slug)
            self.assertEqual(html.count("<tr data-miner="), len(offers), slug)
            for o in offers:
                price = "" if o.get("price_usd_approx") is None else f'{o["price_usd_approx"]:.4f}'
                self.assertIn(f'data-price="{price}"', html, o["id"])
        self.assertGreater(seen, 3)

    def test_non_usd_rows_sort_on_converted_usd(self):
        html = read("/shops/bitaxe-de/")
        euro = [o for o in LATEST["offers"] if o["seller"] == "bitaxede" and o["currency"] == "EUR"]
        self.assertTrue(euro)
        for o in euro:
            self.assertIsNotNone(o.get("price_usd_approx"))
            self.assertIn(f'data-price="{o["price_usd_approx"]:.4f}"', html)
            self.assertNotIn(f'data-price="{o["price"]:.4f}"', html)

    def test_sort_script_waits_for_the_table(self):
        html = read("/shops/project-hash/")
        table_at = html.find('id="shop-offers"')
        script_at = html.find("getElementById('shop-offers')")
        self.assertGreater(table_at, 0)
        self.assertGreater(script_at, table_at, "sort script must come after the shop table")
        script = html[script_at - 80: html.find("</script>", script_at)]
        self.assertIn("DOMContentLoaded", script)
        self.assertIn("addEventListener('click'", script)
        self.assertIn("aria-sort", html)

    def test_style_switch_default_and_env(self):
        import build_site as B
        self.assertEqual(B.SHOP_SORT_STYLE, "A" if (os.environ.get("SHOP_SORT_STYLE") or "A").strip().upper() not in ("B", "C") else os.environ.get("SHOP_SORT_STYLE").strip().upper())
        self.assertIn(B.SHOP_SORT_STYLE, ("A", "B", "C"))


if __name__ == "__main__":
    unittest.main()
