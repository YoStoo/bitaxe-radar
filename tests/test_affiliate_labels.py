"""Affiliate shop links use a * mark (Option A), not a repeated 'affiliate link' badge.
Run after `python3 build_site.py`."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
NOTE_HTML = ('<p class="aff-note"><span class="aff" aria-hidden="true">*</span> '
             "Affiliate link — we may earn a small commission at no extra cost to you. Never affects rankings.</p>")
AFF_MARK = ('<span class="aff" title="Affiliate link">'
            '<span aria-hidden="true">*</span><span class="sr">Affiliate link</span></span>')


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class AffiliateAsterisk(unittest.TestCase):
    def test_no_repeated_affiliate_link_badge(self):
        for f in SITE.rglob("*.html"):
            txt = f.read_text()
            self.assertNotIn('class="ph">affiliate link<', txt, f)
            self.assertNotIn(">affiliate link</", txt, f)

    def test_affiliate_buttons_carry_star_title_and_sponsored_rel(self):
        html = read("/models/bitaxe-gamma/")
        aff = re.findall(
            r'<a class="btn[^"]*" href="([^"]+)" target="_blank" rel="([^"]+)"[^>]*>([^<]*?)(?: ' + re.escape(AFF_MARK) + r')?</a>',
            html)
        self.assertTrue(aff)
        saw_aff = saw_plain = False
        for href, rel, _label in aff:
            block = re.search(re.escape(href) + r'" target="_blank" rel="' + re.escape(rel) + r'"[^>]*>(.*?)</a>', html)
            inner = block.group(1) if block else ""
            if "sponsored" in rel:
                saw_aff = True
                self.assertIn("nofollow", rel)
                self.assertIn(AFF_MARK, inner, href)
                self.assertIn('title="Affiliate link"', inner)
            else:
                saw_plain = True
                self.assertNotIn('class="aff"', inner, href)
                self.assertNotIn("sponsored", rel)
        self.assertTrue(saw_aff)
        self.assertTrue(saw_plain, "Gamma page should still list a non-affiliate shop with a plain button")

    def test_non_affiliate_shop_links_stay_plain(self):
        html = read("/models/bitaxe-gamma/")
        for m in re.finditer(r'<a class="btn[^"]*" href="([^"]*bitcoinmerch[^"]*)" target="_blank" rel="([^"]+)"[^>]*>(.*?)</a>', html, re.I):
            href, rel, inner = m.groups()
            self.assertNotIn("sponsored", rel, href)
            self.assertNotIn('class="aff"', inner, href)
            self.assertNotRegex(href, r"[?&](ref|aff|affiliate)=")

    def test_css_contrast_for_star_on_each_button_style(self):
        css = (SITE / "style.css").read_text()
        self.assertIn(".aff{color:var(--accent-text)", css)
        self.assertIn(".btn .aff{color:var(--accent-ink)}", css)
        self.assertIn(".btn.ghost .aff{color:var(--accent-text)}", css)

    def test_disclosure_line_above_price_lists(self):
        for path in ("/models/bitaxe-gamma/", "/", "/deals/", "/in-stock/", "/compare/",
                     "/best/beginners/", "/where-to-buy-bitaxe/", "/sellers/solosatoshi/"):
            html = read(path)
            self.assertIn(NOTE_HTML, html, path)
            self.assertEqual(html.count(NOTE_HTML), 1, path)

    def test_footer_and_how_we_track_explain_the_star(self):
        home = read("/")
        foot = home.split("<footer")[1]
        self.assertIn("Links marked with * are affiliate links", foot)
        self.assertNotIn('labelled "affiliate link"', foot)
        how = read("/how-we-track/")
        self.assertIn("marked with *", how)
        self.assertNotIn('labelled "affiliate link"', how)

    def test_compare_picker_js_uses_the_star(self):
        html = read("/compare/")
        self.assertIn('class="aff" title="Affiliate link"', html)
        self.assertNotIn("affiliate link</div>", html)

    def test_email_alert_disclosure_stays_explicit(self):
        src = (ROOT / "scripts" / "send_alerts.py").read_text()
        self.assertIn("affiliate link", src)
        self.assertIn("commission at no extra cost to you", src)


if __name__ == "__main__":
    unittest.main()
