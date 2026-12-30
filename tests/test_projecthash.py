"""Project Hash Google Merchant XML parser and model matcher."""
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import collect as C  # noqa: E402

FEED = (ROOT / "tests" / "fixtures" / "projecthash-feed.xml").read_text()


class ProjectHashFeed(unittest.TestCase):
    def test_parser_reads_price_stock_and_shipping(self):
        items = {it["id"]: it for it in C.parse_merchant_feed(FEED)}
        gamma = items["bitaxe-gamma-1-2th"]
        self.assertEqual(gamma["title"], "Bitaxe Gamma 1.2 TH/s")
        self.assertEqual(gamma["price"], "57.00 USD")
        self.assertEqual(gamma["availability"], "in_stock")
        self.assertEqual(gamma["link"], "https://projecthash.net/miners/bitaxe-gamma-1-2th/")
        self.assertEqual(C.parse_merchant_price(gamma["price"]), (57.0, "USD"))
        ships = {s["country"]: s["price"] for s in gamma["shipping"]}
        self.assertEqual(ships["US"], "15.00 USD")
        self.assertEqual(ships["DE"], "45.00 USD")

    def test_shipping_notes_follow_the_feed(self):
        items = {it["id"]: it for it in C.parse_merchant_feed(FEED)}
        self.assertEqual(
            C.merchant_shipping_note(items["bitaxe-gamma-1-2th"]["shipping"]),
            "$15 shipping within the USA, $45 to other countries",
        )
        self.assertEqual(
            C.merchant_shipping_note(items["bitaxe-supra-650gh"]["shipping"]),
            "$45 shipping per machine",
        )
        self.assertEqual(
            C.merchant_shipping_note(items["canaan-avalon-q-90th"]["shipping"]),
            "$499 shipping to the USA; other countries differ",
        )
        self.assertIsNone(C.merchant_shipping_note([]))

    def test_matcher_keeps_stock_miners_and_rejects_lookalikes(self):
        items = {it["id"]: it for it in C.parse_merchant_feed(FEED)}
        self.assertTrue(C.projecthash_item_ok("bitaxe-gamma", items["bitaxe-gamma-1-2th"]))
        self.assertFalse(C.projecthash_item_ok("bitaxe-gamma", items["bitaxe-gamma-1-5th"]))
        self.assertTrue(C.projecthash_item_ok("nerdqaxe-pp", items["nerdminer-nerdqaxe-plus-plus-4-8th"]))
        self.assertFalse(C.projecthash_item_ok("nerdqaxe-pp", items["nerdminer-nerdqaxe-plus-plus-hydro-4-8th"]))
        self.assertTrue(C.projecthash_item_ok("futurebit-apollo-iii", items["futurebit-apollo-iii-standard-12th"]))
        self.assertFalse(C.projecthash_item_ok("futurebit-apollo-iii", items["futurebit-apollo-iii-full-node-12th"]))
        self.assertFalse(C.projecthash_item_ok("bitaxe-touch", items["bitaxe-turbo-touch-2-15th"]))
        self.assertFalse(C.projecthash_item_ok("avalon-nano-3s", items["canaan-avalon-nano-3-4th"]))
        self.assertFalse(C.projecthash_item_ok("avalon-q", items["canaan-fan-df1202512rfun-standard"]))
        self.assertFalse(C.projecthash_item_ok("braiins-bmm-101", items["braiins-bcb100-standard"]))
        self.assertFalse(C.projecthash_title_ok("bitaxe-gamma", "Bitaxe Gamma Duo 650 1.63 TH/s"))
        self.assertFalse(C.projecthash_title_ok("bitaxe-supra", "Bitaxe Supra Hex 701 4.2 TH/s"))
        self.assertTrue(C.projecthash_title_ok("supra-hex-701", "Bitaxe Supra Hex 701 4.2 TH/s"))
        self.assertFalse(C.projecthash_title_ok("supra-hex-701", "Bitaxe 702 4.2 TH/s"))
        self.assertNotIn("bitaxe-702", C.PROJECTHASH)

    def test_collector_emits_mapped_offers_only(self):
        offers, missing = C.collect_projecthash("2026-12-28T12:00:00Z", xml_text=FEED)
        by_model = {o["model"]: o for o in offers}
        self.assertEqual(set(by_model), {"bitaxe-gamma", "bitaxe-supra", "nerdqaxe-pp", "futurebit-apollo-iii", "avalon-q", "supra-hex-701"})
        self.assertNotIn("bitaxe-702", by_model)
        hex701 = by_model["supra-hex-701"]
        self.assertEqual(hex701["title"], "Bitaxe Supra Hex 701 4.2 TH/s")
        self.assertEqual(hex701["price"], 203.0)
        self.assertEqual(hex701["url"], "https://projecthash.net/miners/bitaxe-supra-hex-701-4-2th/")
        self.assertNotIn("701 revision of the same", hex701.get("config") or "")
        gamma = by_model["bitaxe-gamma"]
        self.assertEqual(gamma["price"], 57.0)
        self.assertEqual(gamma["currency"], "USD")
        self.assertEqual(gamma["stock_status"], "in_stock")
        self.assertTrue(gamma["in_stock"])
        self.assertEqual(gamma["url"], "https://projecthash.net/miners/bitaxe-gamma-1-2th/")
        self.assertEqual(gamma["shipping_fee"], "$15 shipping within the USA, $45 to other countries")
        self.assertEqual(by_model["avalon-q"]["shipping_fee"], "$499 shipping to the USA; other countries differ")
        self.assertNotIn("bitaxe-touch", by_model)
        self.assertIn("bitaxe-gt-801", missing)
        self.assertNotIn("projecthash", C.AFFILIATE if hasattr(C, "AFFILIATE") else {})

    def test_shop_is_registered_with_affiliate_program(self):
        self.assertIn("projecthash", C.SELLERS)
        self.assertIn("projecthash", C.ADAPTERS)
        self.assertEqual(C.SELLERS["projecthash"]["url"], "https://projecthash.net")
        aff = C.SELLERS["projecthash"]["affiliate"]
        self.assertIn("ref=bitaxe-radar-b6c", aff)
        self.assertIn("3%", aff)
        self.assertIn("60-day", aff)
        self.assertNotIn("plain links", aff)


if __name__ == "__main__":
    unittest.main()
