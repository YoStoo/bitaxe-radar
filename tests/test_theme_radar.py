"""Homepage radar is fully visible, and every chrome page has a light/dark toggle.
Run after `python3 build_site.py`."""
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


def chrome_pages():
    pages = []
    for f in SITE.rglob("*.html"):
        html = f.read_text()
        if 'http-equiv="refresh"' in html or "This page moved" in html:
            continue
        pages.append((f, html))
    return pages


class RadarUnclipped(unittest.TestCase):
    def test_hero_radar_markup_is_present(self):
        home = read("/")
        self.assertIn('class="radar-bg"', home)
        self.assertIn('viewBox="0 0 200 200"', home)
        self.assertIn('class="radar-sweep"', home)

    def test_hero_css_keeps_the_full_circle_inside_the_hero(self):
        css = (SITE / "style.css").read_text()
        hero = re.search(r"\.home-hero\{[^}]+\}", css).group(0)
        radar = re.search(r"\.home-hero \.radar-bg\{[^}]+\}", css).group(0)
        self.assertIn("overflow:visible", hero)
        self.assertNotIn("overflow:hidden", hero)
        self.assertIn("min-height:352px", hero)
        self.assertNotRegex(radar, r"right:-")
        self.assertNotRegex(radar, r"top:-")
        self.assertNotIn("right:-120px", css)
        self.assertNotIn("top:-40px", css)
        self.assertIn("width:128px;height:128px;right:0;top:8px", css)


class ThemeToggle(unittest.TestCase):
    def test_boot_script_runs_before_css_and_defaults_to_dark(self):
        home = read("/")
        self.assertIn('data-theme="dark"', home.split("<head>", 1)[0])
        head = home.split("</head>", 1)[0]
        boot = head.find('localStorage.getItem("radar-theme")')
        css = head.find('href="/style.css"')
        self.assertGreater(boot, -1)
        self.assertGreater(css, boot)
        self.assertIn('t==="light"?"light":"dark"', head)

    def test_toggle_and_theme_script_on_every_chrome_page(self):
        missing = []
        for path, html in chrome_pages():
            if 'class="theme-toggle"' not in html or 'src="/theme.js"' not in html:
                missing.append(str(path.relative_to(SITE)))
            if 'src="/feedback.js"' not in html and 'class="ask-app"' not in html:
                missing.append(str(path.relative_to(SITE)) + " (no feedback)")
            if 'localStorage.getItem("radar-theme")' not in html:
                missing.append(str(path.relative_to(SITE)) + " (no boot)")
        self.assertEqual(missing, [])

    def test_ask_page_keeps_its_own_chrome_and_still_has_the_toggle(self):
        ask = read("/ask/")
        self.assertNotIn('class="top"', ask)
        self.assertIn('class="theme-toggle"', ask)
        self.assertIn('src="/theme.js"', ask)

    def test_theme_js_persists_choice_and_light_palette_exists(self):
        js = (SITE / "theme.js").read_text()
        css = (SITE / "style.css").read_text()
        self.assertIn('radar-theme', js)
        self.assertIn("localStorage.setItem", js)
        self.assertIn('html[data-theme="light"]', css)
        self.assertIn("--bg:#f4f6fb", css)
        self.assertIn("--accent:#f7931a", css)
        self.assertIn("--accent-text:#c05600", css)
        self.assertIn(".theme-toggle", css)


if __name__ == "__main__":
    unittest.main()
