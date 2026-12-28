"""Collector rules for the Oct 21 additions: strict title matching, stock (not overclock) specs, $0 placeholders skipped."""
import io
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))
import collect as C  # noqa: E402


class CollectorRules(unittest.TestCase):
    def test_title_matching_is_strict(self):
        ok = [("bitforge-nano", "Bitforge Nano Solo Bitcoin Miner | Open-Source 2.6TH/s"),
              ("nerdoctaxe", "Bitcoin Merch® - NerdOCTaxe 9-12TH/s BTC Miner w/ Power Supply"),
              ("hammer-thor-p2", "Thor P2 Bitcoin Miner – 10 TH/s Dual BM1373 ASIC Miner"),
              ("futurebit-apollo-iii", "Apollo III - Standard Version - Miner Only - Ships in 4-6 Weeks"),
              ("bitaxe-gamma-hex", "Bitaxe Gamma Hex Bitcoin Solo Miner (1300 Model)"),
              ("nmqaxe-nexus", "NMQAxe++ Nexus — Powerful Dual BM1373 Bitcoin Miner"),
              ("nerdqx", "Bitcoin Merch® - NerdQX 8TH/s Home Miner w/ Power Supply"),
              ("gekko-kbeast-50", "Bitcoin Merch® - GekkoScience KBeast 50+TH/s Bitcoin Miner & Heater"),
              ("gekko-kbox-22", "Bitcoin Merch® - GekkoScience KBox 22TH/s Bitcoin Miner & Heater"),
              ("bitaxe-touch", "Bitcoin Merch® - Bitaxe Touch - 1TH/s"),
              ("hammer-thor-x1", "Bitcoin Merch® - Hammer Miner Thor X1  3.2TH/s Lottery Miner w/ Power Supply"),
              ("hammer-thor-x1", "Hammer Miner Thor X1 Home Desktop Bitcoin Miner 3.2T"),
              ("hammer-bc01", "Bitcoin Merch® - Hammer Miner BC01 1.5TH/s Bitcoin Miner w/ Power Supply"),
              ("hammer-bc01", "Hammer Miner BC01 Home Bitcoin Miner"),
              ("gekko-terminus-a2x", "Bitcoin Merch® - GekkoScience Terminus A2X 7-8TH/s Pod BTC Miner"),
              ("gekko-terminus-a2x", "GekkoScience Terminus A2X Bitcoin Miner")]
        bad = [("bitforge-nano", "BitForge Nano Bitcoin Solo Miner (Ghost Edition)"),
               ("nerdoctaxe", "Bitcoin Merch® - NerdOCTaxe Stand"),
               ("nerdoctaxe", "Bitcoin Merch® - NerdOCTaxe Hydro 12TH/s BTC Miner"),
               ("hammer-thor-p2", "Hammer Miner Thor X1 3.2TH/s Lottery Miner"),
               ("futurebit-apollo-iii", "Apollo III – Sovereign Bitcoin Miner & Full Node"),
               ("bitaxe-gamma-hex", "Bitaxe Hex Heatsink"),
               ("hammer-bc08", "Hammer Miner BC08 Hydro 12TH/s Bitcoin Miner"),
               ("bitaxe-naja-duo", "Naja Duo Stand Free .STL Download"),
               ("nmqaxe-nexus", "NMQAxe++ Rev. 6.1 — NMMiner Powerful ASIC Crypto Miner 6T"),
               ("gekko-kbox-22", "Bitcoin Merch® - GekkoScience KBeast 50+TH/s Bitcoin Miner & Heater"),
               ("gekko-kbeast-50", "Bitcoin Merch® - GekkoScience KBox 22TH/s Bitcoin Miner & Heater"),
               ("bitaxe-touch", "Bitaxe Touch Bitcoin Solo Miner (Turbo Touch Edition)"),
               ("bitaxe-touch", "Bitaxe Touch Blockstream Edition"),
               ("bitaxe-touch", "Bitaxe Touch Jade"),
               ("hammer-thor-x1", "Thor P2 Bitcoin Miner – 10 TH/s Dual BM1373 ASIC Miner"),
               ("hammer-thor-x1", "Hammer Miner BC01 Home Bitcoin Miner"),
               ("hammer-thor-x1", "Hammer Miner Thor X1 Replacement Power Supply"),
               ("hammer-bc01", "Hammer Miner Thor X1 Home Desktop Bitcoin Miner 3.2T"),
               ("hammer-bc01", "Hammer Miner BC04 Home Bitcoin Miner"),
               ("hammer-bc01", "Hammer Miner BC01 Replacement Power Supply"),
               ("gekko-terminus-a2x", "Bitcoin Merch® - GekkoScience KBox 22TH/s Bitcoin Miner & Heater"),
               ("gekko-terminus-a2x", "Bitcoin Merch® - GekkoScience KBeast 50+TH/s Bitcoin Miner & Heater"),
               ("gekko-terminus-a2x", "GekkoScience Terminus A2X Replacement Power Supply")]
        for m, t in ok:
            self.assertTrue(C.title_ok(m, t), (m, t))
        for m, t in bad:
            self.assertFalse(C.title_ok(m, t), (m, t))

    def test_stock_specs_not_overclock(self):
        self.assertEqual(C.MODELS["bitaxe-naja-duo"]["hashrate_ths"], 4.4)     # 8 TH/s is the ~92 W overclock
        self.assertEqual(C.MODELS["nerdoctaxe"]["hashrate_ths"], 9.6)          # 12 TH/s is an overclock
        self.assertEqual(C.MODELS["bitaxe-gamma-hex"]["hashrate_ths"], 8.4)
        self.assertEqual(C.MODELS["bitaxe-touch"]["hashrate_ths"], 1.0)
        self.assertEqual(C.MODELS["bitaxe-touch"]["watts"], 17)
        self.assertEqual(C.MODELS["nmqaxe-nexus"]["hashrate_ths"], 8.5)
        self.assertEqual(C.MODELS["nerdqx"]["hashrate_ths"], 8.1)        # Normal mode; ~11 TH/s is Turbo
        self.assertEqual(C.MODELS["gekko-kbeast-50"]["hashrate_ths"], 50)
        self.assertEqual(C.MODELS["gekko-kbeast-50"]["watts"], 800)
        self.assertEqual(C.MODELS["hammer-thor-x1"]["hashrate_ths"], 3.2)
        self.assertEqual(C.MODELS["hammer-thor-x1"]["watts"], 35)
        self.assertEqual(C.MODELS["hammer-bc01"]["hashrate_ths"], 1.2)
        self.assertEqual(C.MODELS["hammer-bc01"]["watts"], 22)
        self.assertEqual(C.MODELS["gekko-terminus-a2x"]["hashrate_ths"], 7.2)
        self.assertEqual(C.MODELS["gekko-terminus-a2x"]["watts"], 110)
        for m in ("dtv", "futurebit", "nmminer", "projecthash"):
            self.assertIn(m, C.SELLERS)
            self.assertIn(m, C.ADAPTERS)

    def test_ship_wait(self):
        self.assertEqual(C.ship_wait("Apollo III - Standard Version - Miner Only - Ships in 4-6 Weeks")[0], "backorder")
        self.assertEqual(C.ship_wait("GekkoScience KBox 22TH Quiet Bitcoin Miner Pre-order: Shipping within 6-10 weeks")[0], "preorder")
        self.assertEqual(C.ship_wait("Ships as soon as 4 weeks."), ("backorder", "Ships as soon as 4 weeks (per the shop)"))
        self.assertIsNone(C.ship_wait("FutureBit Apollo 200W Power Supply - Ships in 2-3 Days"))
        long = ("Meet the KBeast. " * 40) + "Ships in December 2026"
        self.assertEqual(C.ship_wait(long), ("preorder", "Ships in December 2026 (per the shop)"))


if __name__ == "__main__":
    unittest.main()


class PowerMiningUsPrices(unittest.TestCase):
    """Power Mining serves EU (LV) prices incl. 21% VAT unless asked for the US storefront."""
    PRODUCT = {"handle": "bitcube", "title": "Bitcube", "variants": [{"title": "US", "price": "97.11", "available": True, "compare_at_price": None}]}

    def run_with(self, country, seen):
        page = f'<script>Shopify.country = "{country}";</script><p>PRE-ORDERS OPEN · CHRISTMAS DELIVERY</p>'
        orig = (C.http_get, C.fetch_shopify_all, C.POWERMINING, C.time.sleep)
        def fake_get(url, accept="*/*", headers=None):
            seen.append(headers); return page
        def fake_all(base, headers=None):
            seen.append(headers); return [self.PRODUCT]
        C.http_get, C.fetch_shopify_all, C.POWERMINING, C.time.sleep = fake_get, fake_all, {"bitcube": "bitcube"}, lambda s: None
        try:
            return C.collect_powermining("2026-10-21T16:00:00Z")
        finally:
            C.http_get, C.fetch_shopify_all, C.POWERMINING, C.time.sleep = orig

    def test_requests_us_storefront_and_notes_vat(self):
        seen = []
        out, missing = self.run_with("US", seen)
        self.assertTrue(seen and all(h == C.POWERMINING_US for h in seen))   # every request asks for the US storefront
        o = out[0]
        self.assertEqual((o["price"], o["currency"], o["stock_status"]), (97.11, "EUR", "preorder"))
        self.assertIn("EU buyers pay 21% VAT on top", o["config"])
        self.assertEqual(o["ship_note"], "Seller says delivery by Christmas")

    def test_refuses_eu_vat_storefront(self):
        with self.assertRaises(RuntimeError):   # seller fails -> previous US offers carry forward, never overwritten with EU VAT prices
            self.run_with("LV", [])


CHALLENGE_HTML = (
    '<html><head><link rel="icon" href="data:;"><meta http-equiv="refresh" '
    'content="0;/.well-known/sgcaptcha/?r=%2Fproduct"></meta></head></html>'
    '<script>challenge-platform</script>'
)
BITAXE_PRODUCT_HTML = """<!DOCTYPE html><html><head>
<title>Bitaxe Gamma 601</title>
<script type="application/ld+json">{"@type":["Organization","OnlineStore"],"name":"Bitaxe.de"}</script>
<script type="application/ld+json" id="product">
{"@context":"https://schema.org","@type":"Product","name":"Bitaxe Gamma | 1.3 TH/s",
 "offers":{"@type":"Offer","price":"139.00","priceCurrency":"EUR","availability":"https://schema.org/InStock"}}
</script>
</head><body></body></html>"""
BITAXE_GRAPH_HTML = """<!DOCTYPE html><html><head>
<script type='application/ld+json'>
{"@graph":[{"@type":"WebPage"},{"@type":"Product","name":"Bitaxe GT | 2.15 TH/s",
 "offers":[{"price":"229.00","priceCurrency":"EUR","availability":"https://schema.org/InStock"}]}]}
</script>
</head></html>"""


class FakeResp:
    def __init__(self, body, status=200, encoding=None):
        self._body = body if isinstance(body, bytes) else body.encode()
        self.status = status
        self.headers = {"Content-Encoding": encoding} if encoding else {}

    def read(self):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class MatcherAndFallback(unittest.TestCase):
    def test_product_from_html_reads_bitaxe_de_jsonld(self):
        prod = C.product_from_html(BITAXE_PRODUCT_HTML)
        self.assertEqual(prod["name"], "Bitaxe Gamma | 1.3 TH/s")
        offer = C.offer_from_product(prod)
        self.assertEqual((offer["price"], offer["priceCurrency"]), ("139.00", "EUR"))

    def test_product_from_html_reads_graph_and_offer_list(self):
        prod = C.product_from_html(BITAXE_GRAPH_HTML)
        offer = C.offer_from_product(prod)
        self.assertEqual(offer["price"], "229.00")

    def test_challenge_page_is_not_a_product_match(self):
        self.assertTrue(C.is_challenge(CHALLENGE_HTML))
        self.assertTrue(C.is_challenge("error code: 1010\n"))
        self.assertIsNone(C.product_from_html(CHALLENGE_HTML))
        self.assertFalse(C.is_challenge(BITAXE_PRODUCT_HTML))

    def test_zero_matches_keep_previous_listings_stale(self):
        prev = [{"id": "bitaxede:bitaxe-gamma", "seller": "bitaxede", "price": 139.0, "stale": False}]
        kept, fallback = C.merge_seller_offers([], prev)
        self.assertTrue(fallback)
        self.assertEqual(len(kept), 1)
        self.assertTrue(kept[0]["stale"])
        self.assertEqual(kept[0]["price"], 139.0)
        fresh, fallback = C.merge_seller_offers([{"id": "x", "stale": False}], prev)
        self.assertFalse(fallback)
        self.assertEqual(fresh[0]["id"], "x")

    def test_collect_bitaxede_matches_live_shaped_pages(self):
        pages = {
            "bitaxe-gamma-601": BITAXE_PRODUCT_HTML,
            "bitaxe-gt": BITAXE_GRAPH_HTML,
        }
        orig = (C.http_get, C.BITAXEDE, C.time.sleep)

        def fake_get(url, accept="*/*", headers=None):
            for slug, html in pages.items():
                if slug in url:
                    return html
            raise urllib.error.HTTPError(url, 404, "missing", {}, io.BytesIO(b""))

        C.http_get, C.BITAXEDE, C.time.sleep = fake_get, {"bitaxe-gamma": "bitaxe-gamma-601", "bitaxe-gt-801": "bitaxe-gt"}, lambda s: None
        try:
            out, missing = C.collect_bitaxede("2026-12-28T13:44:38Z")
        finally:
            C.http_get, C.BITAXEDE, C.time.sleep = orig
        self.assertEqual(missing, [])
        self.assertEqual({o["model"] for o in out}, {"bitaxe-gamma", "bitaxe-gt-801"})
        self.assertEqual(out[0]["price"], 139.0)

    def test_collect_bitaxede_raises_when_pages_have_no_product_match(self):
        orig = (C.http_get, C.BITAXEDE, C.time.sleep)
        C.http_get = lambda url, accept="*/*", headers=None: "<html><head><title>Shop</title></head><body>catalog</body></html>"
        C.BITAXEDE, C.time.sleep = {"bitaxe-gamma": "bitaxe-gamma-601"}, lambda s: None
        try:
            with self.assertRaises(RuntimeError):
                C.collect_bitaxede("2026-12-28T13:44:38Z")
        finally:
            C.http_get, C.BITAXEDE, C.time.sleep = orig

    def test_collect_altair_unreadable_page_raises_instead_of_crashing(self):
        orig = (C.http_get, C.ALTAIR, C.time.sleep)
        C.http_get = lambda url, accept="*/*", headers=None: CHALLENGE_HTML
        C.ALTAIR, C.time.sleep = {"avalon-nano-3s": ("canaan-avalon-nano-3s", None)}, lambda s: None
        try:
            with self.assertRaises(RuntimeError):
                C.collect_altair("2026-12-28T13:44:38Z")
        finally:
            C.http_get, C.ALTAIR, C.time.sleep = orig

    def test_http_get_retries_403_and_202_challenge(self):
        calls = {"n": 0}

        def fake_open(req, timeout=0):
            calls["n"] += 1
            if calls["n"] == 1:
                raise urllib.error.HTTPError(req.full_url, 403, "Forbidden", {}, io.BytesIO(b"error code: 1010\n"))
            if calls["n"] == 2:
                return FakeResp(CHALLENGE_HTML, status=202)
            return FakeResp('[{"id":1}]')

        with patch("urllib.request.urlopen", side_effect=fake_open), patch.object(C.time, "sleep", lambda s: None):
            body = C.http_get("https://www.solosatoshi.com/wp-json/wc/store/v1/products?slug=bitaxe-gamma", "application/json")
        self.assertEqual(body, '[{"id":1}]')
        self.assertEqual(calls["n"], 3)
        headers = C.request_headers("https://www.solosatoshi.com/wp-json/wc/store/v1/products?slug=bitaxe-gamma", "application/json")
        self.assertEqual(headers["User-Agent"], C.UA)
        self.assertEqual(headers["Accept"], "application/json")
        self.assertIn("en-US", headers["Accept-Language"])
        self.assertEqual(headers["Referer"], "https://www.solosatoshi.com/")
