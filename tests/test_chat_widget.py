"""Floating Ask chat widget: every built page loads it; /ask/ still builds. Run after `python3 build_site.py`."""
import json
import re
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"
SKIP_DIRS = {"img"}  # binary assets only


def html_pages():
    pages = []
    for p in SITE.rglob("*.html"):
        if any(part in SKIP_DIRS for part in p.parts):
            continue
        pages.append(p)
    return pages


def radar_ask_cfg(html):
    i = html.index("window.RADAR_ASK=") + len("window.RADAR_ASK=")
    cfg, _ = json.JSONDecoder().raw_decode(html[i:])
    return cfg


class ChatWidget(unittest.TestCase):
    def test_widget_assets_exist(self):
        self.assertTrue((SITE / "ask-api.js").is_file())
        self.assertTrue((SITE / "chat-widget.js").is_file())
        self.assertTrue((SITE / "ask.js").is_file())
        css = (SITE / "style.css").read_text()
        self.assertIn("#radar-ask-bubble", css)
        self.assertIn("prefers-reduced-motion", css)

    def test_every_page_includes_widget_script(self):
        pages = html_pages()
        self.assertGreater(len(pages), 50)
        missing = []
        for p in pages:
            # Tiny redirect stubs don't need the chat bubble.
            html = p.read_text()
            if "This page moved" in html or '<meta http-equiv="refresh"' in html.lower():
                continue
            if 'src="/chat-widget.js"' not in html or 'src="/ask-api.js"' not in html:
                missing.append(str(p.relative_to(SITE)))
            elif "window.RADAR_ASK=" not in html:
                missing.append(str(p.relative_to(SITE)) + " (no RADAR_ASK)")
        self.assertEqual(missing, [], "pages missing chat widget:\n" + "\n".join(missing[:20]))

    def test_ask_page_still_builds(self):
        html = (SITE / "ask" / "index.html").read_text()
        self.assertIn('id="ask-form"', html)
        self.assertIn('src="/ask.js"', html)
        self.assertIn('src="/ask-api.js"', html)
        self.assertIn('src="/chat-widget.js"', html)
        self.assertIn('maxlength="300"', html)
        cfg = radar_ask_cfg(html)
        self.assertTrue(cfg["url"].startswith("https://") and cfg["url"].endswith("/ask"))
        self.assertIn('content="noindex', html)

    def test_home_and_model_have_widget(self):
        home = (SITE / "index.html").read_text()
        self.assertIn('src="/chat-widget.js"', home)
        gamma = (SITE / "models" / "bitaxe-gamma" / "index.html").read_text()
        self.assertIn('src="/chat-widget.js"', gamma)

    def test_no_innerhtml_for_answers(self):
        # User/AI text must go through textContent, not innerHTML.
        api = (SITE / "ask-api.js").read_text()
        ask = (SITE / "ask.js").read_text()
        widget = (SITE / "chat-widget.js").read_text()
        self.assertIn("textContent", ask)
        self.assertNotIn("innerHTML", ask)
        self.assertIn("RadarAsk", api)
        # Widget may use innerHTML for its own static chrome; answers use textContent via el(..., text).
        self.assertIn("textContent", widget)
        self.assertIn("models_mentioned", widget)
        self.assertIn("radarAskTeaserDismissed", widget)
        self.assertIn("sessionStorage", widget)
        self.assertIn("What's the cheapest Bitaxe Gamma right now?", widget)
        self.assertIn("Which miner is quiet enough for a bedroom?", widget)
        self.assertIn("Do I need a separate power supply for a Bitaxe?", widget)
        self.assertIn("good first solo miner", widget)
        self.assertIn("240V or a normal wall outlet", widget)
        self.assertIn("openPanel(q, true)", widget)
        self.assertIn("paintWait", widget)
        self.assertIn("restored history can redraw miner links and Buy buttons", widget)
        self.assertIn("keep the Ask button visible", widget)
        self.assertIn("renderMarkdown", widget)
        self.assertIn("escapeHtml", widget)
        self.assertIn("cheapestBuy", widget)
        self.assertIn("Cheapest:", (SITE / "ask-api.js").read_text())
        self.assertIn("Retrying", widget)
        self.assertIn("ASK_TIMEOUT_MS", widget)
        self.assertIn("28000", widget)
        self.assertIn("Stop", widget)
        self.assertIn("models_mentioned", widget)
        api = (SITE / "ask-api.js").read_text()
        self.assertIn("page_model", api)
        self.assertIn("429", api)
        self.assertIn("onRetry", api)
        self.assertIn("cheapestBuy", api)
        self.assertIn("modelName", api)
        self.assertIn("modelName", widget)
        self.assertIn("prefers-reduced-motion", widget)
        self.assertNotIn("General knowledge", widget)
        self.assertNotIn("not from our price data", widget)
        self.assertIn("From our price data", widget)
        self.assertIn("From our guides", widget)

    def test_radar_ask_includes_names(self):
        cfg = radar_ask_cfg((SITE / "index.html").read_text())
        self.assertIn("names", cfg)
        self.assertEqual(cfg["names"].get("bitaxe-gamma"), "Bitaxe Gamma")
        ask_cfg = radar_ask_cfg((SITE / "ask" / "index.html").read_text())
        self.assertEqual(ask_cfg["names"].get("bitaxe-gamma"), "Bitaxe Gamma")

    def test_mobile_chip_css_keeps_dismiss_on_screen(self):
        css = (SITE / "style.css").read_text()
        self.assertIn("justify-content:flex-end", css)
        self.assertIn("order:2", css)
        self.assertIn("text-overflow:ellipsis", css)
        self.assertIn("--ask-chip:#243a5e", css)
        self.assertIn("background:var(--ask-chip)", css)
        self.assertIn("#radar-ask-root button.ra-chip", css)
        self.assertIn("box-shadow:0 10px 28px", css)
        self.assertIn("ra-chip-anim", css)

    def test_mobile_keyboard_css(self):
        css = (SITE / "style.css").read_text()
        self.assertIn("100dvh", css)
        self.assertIn("body.ra-ask-lock", css)
        self.assertIn("overscroll-behavior:contain", css)
        # iOS zoom guard: input font-size must be at least 16px on small screens.
        self.assertRegex(css, r"\.ra-form textarea\{[^}]*font-size:16px")

    def test_widget_js_viewport_and_scroll_lock(self):
        js = (SITE / "chat-widget.js").read_text()
        self.assertIn("visualViewport", js)
        self.assertIn("ra-ask-lock", js)
        self.assertIn("fitPanelToViewport", js)
        self.assertIn("scrollLatest", js)
        self.assertIn("radarAskHistory", js)
        self.assertIn("clearChat", js)
        self.assertIn("ra-new", js)
        api = (SITE / "ask-api.js").read_text()
        self.assertIn("history", api)
        self.assertIn("Retrying", (SITE / "chat-widget.js").read_text())

    def test_enter_submits_question(self):
        # Enter sends; Shift+Enter keeps a newline. IME composition is ignored.
        js = (SITE / "chat-widget.js").read_text()
        self.assertIn('enterkeyhint="send"', js)
        self.assertIn("isComposing", js)
        self.assertIn("keyCode === 229", js)
        self.assertIn('e.key !== "Enter" || e.shiftKey', js)
        self.assertIn("requestSubmit", js)
        self.assertIn("busy", js)
        self.assertIn('!(input.value || "").trim()', js)


if __name__ == "__main__":
    unittest.main()
