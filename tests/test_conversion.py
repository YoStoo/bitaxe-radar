"""Homepage signup CTA, 2nd-click prompt, and /advertise/ launch price. Run after `python3 build_site.py`."""
import re
import unittest
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class HomepageSignupCta(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = read("/")

    def test_signup_cta_is_near_the_bottom_after_miner_cards(self):
        strip = self.home.find('class="home-strip"')
        alerts = self.home.find('id="alerts"')
        cards = self.home.find('id="popular"')
        footer = self.home.find("<footer")
        self.assertGreater(strip, -1)
        self.assertGreater(alerts, -1)
        self.assertGreater(cards, -1)
        self.assertLess(strip, cards, "popular miners should sit under the compact strip")
        self.assertLess(cards, alerts, "signup CTA should appear after the popular miners")
        self.assertLess(alerts, footer, "signup CTA should sit just above the footer")
        self.assertIn('id="signup"', self.home)
        self.assertIn("signup-bottom", self.home)
        self.assertIn("Get an email when the price drops", self.home)

    def test_homepage_has_one_working_signup_form_and_unique_ids(self):
        ids = re.findall(r'\bid="([^"]+)"', self.home)
        dupes = [i for i, n in Counter(ids).items() if n > 1]
        self.assertEqual(dupes, [], f"duplicate ids on homepage: {dupes}")
        for form_id in ("signup", "email", "alertModel", "alertPrice", "website", "turnstile", "signupBtn", "signupMsg", "alerts"):
            self.assertEqual(ids.count(form_id), 1, form_id)
        self.assertEqual(self.home.count('id="signup"'), 1)
        self.assertEqual(self.home.count("<form "), 1)
        self.assertIn("signup.js", self.home)
        self.assertIn("window.RADAR_SIGNUP", self.home)


class SecondClickPrompt(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.home = read("/")
        cls.js = (SITE / "signup-prompt.js").read_text()
        cls.signup = (SITE / "signup.js").read_text()
        cls.nl = (SITE / "nl-signup.js").read_text()

    def test_prompt_script_is_included_on_the_homepage(self):
        self.assertIn("/signup-prompt.js", self.home)
        self.assertTrue((SITE / "signup-prompt.js").exists())

    def test_localstorage_is_wrapped_so_privacy_browsers_do_not_throw(self):
        self.assertIn("localStorage.getItem", self.js)
        self.assertIn("localStorage.setItem", self.js)
        self.assertGreaterEqual(self.js.count("try {"), 2)
        self.assertIn("catch (e)", self.js)
        self.assertIn("try { localStorage.setItem(\"bitaxeRadarSignedUp\", \"1\"); } catch (err) {}", self.signup)
        self.assertIn("try { localStorage.setItem(\"bitaxeRadarSignedUp\", \"1\"); } catch (err) {}", self.nl)

    def test_prompt_triggers_on_the_second_miner_or_deal_click(self):
        self.assertIn("bitaxeRadarDealClicks", self.js)
        self.assertIn("next >= 2", self.js)
        self.assertIn("article.card", self.js)
        self.assertIn("/models/", self.js)
        self.assertIn(".dotd", self.js)
        self.assertIn("nofollow", self.js)
        self.assertIn("showPrompt", self.js)

    def test_prompt_respects_dismissed_and_subscribed_state(self):
        self.assertIn("bitaxeRadarSignupPromptDismissed", self.js)
        self.assertIn("bitaxeRadarSignedUp", self.js)
        self.assertIn("function blocked()", self.js)
        self.assertIn("dismissPrompt", self.js)
        self.assertIn('storeSet(KEY_DISMISS, "1")', self.js)
        self.assertIn("#alerts", self.js)
        self.assertIn("/#alerts", self.js)
        # one prompt node, no second Turnstile form that would duplicate signup ids
        self.assertNotIn('id="signup"', self.js)
        self.assertNotIn("turnstile", self.js)
        self.assertIn("signupPromptDismiss", self.js)
        self.assertIn("dismissPrompt();", self.js)


class AdvertiseLaunchPrice(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.adv = read("/advertise/")

    def test_launch_price_and_mailto_are_listed(self):
        self.assertTrue("$49/month" in self.adv or "$49/mo" in self.adv)
        self.assertIn("mailto:contact@bitaxeradar.com", self.adv)
        self.assertIn("Sponsor", self.adv)

    def test_sponsored_and_ranking_disclosures_stay(self):
        self.assertIn('rel="sponsored"', self.adv)
        self.assertRegex(self.adv, r"never (change|affects) price rankings, sort order or stock data")
        self.assertIn("labelled", self.adv.lower())

    def test_no_stripe_or_checkout_links(self):
        low = self.adv.lower()
        self.assertNotIn("stripe", low)
        self.assertNotIn("checkout", low)
        self.assertNotIn("buy.stripe.com", low)
        self.assertNotRegex(self.adv, r"https?://[^\"']*stripe")


if __name__ == "__main__":
    unittest.main()
