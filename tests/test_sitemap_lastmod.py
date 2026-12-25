"""Content fingerprints ignore clock times and keep lastmod stable when the page did not change."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import sitemap_lastmod as S


class SitemapLastmod(unittest.TestCase):
    def test_fingerprint_ignores_checked_time_and_title_day(self):
        a = '<title>Bitaxe Gamma price: $67.00 in stock (Dec 24) | Bitaxe Radar</title><p>checked Dec 24, 2026 8:17 PM ET</p><time datetime="2026-12-24T20:17:00Z"></time>'
        b = '<title>Bitaxe Gamma price: $67.00 in stock (Dec 25) | Bitaxe Radar</title><p>checked Dec 25, 2026 2:17 AM ET</p><time datetime="2026-12-25T02:17:00Z"></time>'
        self.assertEqual(S.fingerprint(a), S.fingerprint(b))

    def test_fingerprint_changes_when_price_changes(self):
        a = "<p>Cheapest right now: $67.00</p>"
        b = "<p>Cheapest right now: $69.00</p>"
        self.assertNotEqual(S.fingerprint(a), S.fingerprint(b))

    def test_unchanged_hash_keeps_lastmod(self):
        state = {}
        html = "<p>same copy $10.00</p>"
        first = S.resolve(state, "/x/", html, "2026-12-25")
        second = S.resolve(state, "/x/", html, "2026-12-26")
        self.assertEqual(first, "2026-12-25")
        self.assertEqual(second, "2026-12-25")
        changed = S.resolve(state, "/x/", "<p>same copy $11.00</p>", "2026-12-26")
        self.assertEqual(changed, "2026-12-26")


if __name__ == "__main__":
    unittest.main()
