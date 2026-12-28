"""Visitor feedback prompt: delayed until real browsing, and kept clear of Ask on phones.
Run after `python3 build_site.py`."""
import unittest
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "site"


class FeedbackPrompt(unittest.TestCase):
    def test_prompt_waits_for_time_and_scroll_and_hides_for_ask(self):
        js = (SITE / "feedback.js").read_text()
        css = (SITE / "style.css").read_text()
        self.assertIn("DELAY_MS = 80000", js)
        self.assertIn("MIN_SCROLL_PX = 240", js)
        self.assertIn("MIN_SCROLL_RATIO = 0.28", js)
        self.assertNotIn("25000", js)
        self.assertNotIn("max * 0.5", js)
        self.assertIn("timeReady()", js)
        self.assertIn("scrollReady()", js)
        self.assertIn("askIsOpen()", js)
        self.assertIn("ra-open", js)
        self.assertIn("aria-expanded", js)
        self.assertIn("Did you find what you were looking for?", js)
        self.assertIn("html.ra-ask-lock #radar-feedback", css)
        self.assertIn("bottom:calc(118px + env(safe-area-inset-bottom,0px))", css)
        self.assertIn(".tablewrap{position:relative;overflow-x:auto;max-width:100%", css)
        self.assertIn(".ctag.now{left:auto;right:0;margin-left:0;transform:translateY(calc(-100% - 10px))", css)


if __name__ == "__main__":
    unittest.main()
