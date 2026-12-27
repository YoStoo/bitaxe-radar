"""Sold-out hiding, demand ranking, popularity.json fallback, and signal scoring."""
import json
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_popularity as FP  # noqa: E402
import build_site as B  # noqa: E402


class FakeResp:
    def __init__(self, data, status=200):
        self.data = data if isinstance(data, bytes) else data.encode()
        self.status = status

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


SHOPIFY_HTML = """
<a href="/products/usb-hub">Nav hub</a>
<div data-handle="navidium-shipping-protection"></div>
<div data-handle="bitcoin-merch-bitaxe-601-gamma-power-supply-bitcoin-miner-1-5th-s"></div>
<div data-handle="bitcoin-merch%C2%AE-nerdaxe-gaia-2-4th-s-bm1373-home-miner-w-power-supply"></div>
<div data-handle="nerdqaxe-plus-plus"></div>
"""

WOO_JSON = json.dumps([
    {"slug": "cable", "name": "Cable"},
    {"slug": "bitaxe-gamma", "name": "Bitaxe Gamma"},
    {"slug": "nerdqaxe-plus-plus", "name": "NerdQaxe++"},
    {"slug": "avalon-nano-3s-bitcoin-solo-miner", "name": "Avalon Nano 3S"},
]).encode()

CLICKS_JSON = json.dumps({
    "days": 30, "from": "2026-11-28", "to": "2026-12-27", "total": 12,
    "by_miner": [{"model": "avalon-nano-3s", "clicks": 7}, {"model": "bitaxe-gamma", "clicks": 5}],
}).encode()


def sold_out_ids():
    latest = json.loads((ROOT / "data" / "latest.json").read_text())
    in_stock = {o["model"] for o in latest["offers"] if o.get("stock_status") == "in_stock"}
    tracked = {o["model"] for o in latest["offers"]}
    return {m for m in tracked if m not in in_stock}


class Scoring(unittest.TestCase):
    def test_shopify_html_maps_handles_and_awards_rank_points(self):
        handles = FP.parse_shopify_handles(SHOPIFY_HTML)
        ranks = FP.ranks_from_keys(handles, FP.shopify_handle_map(FP.C.BITCOINMERCH))
        self.assertEqual(ranks["bitaxe-gamma"]["mapped_rank"], 1)
        self.assertEqual(ranks["bitaxe-gamma"]["points"], 20)
        self.assertEqual(ranks["nerdaxe-gaia"]["mapped_rank"], 2)
        self.assertEqual(ranks["nerdqaxe-pp"]["mapped_rank"], 3)
        self.assertEqual(FP.rank_points(1), 20)
        self.assertEqual(FP.rank_points(21), 0)

    def test_clicks_add_two_points_each(self):
        stocking = {"bitaxe-gamma": {"shops_in_stock": 1, "sellers": 1, "stocking": 13, "live_tracked": True}}
        models = FP.score_models(stocking, {}, {"bitaxe-gamma": 5})
        self.assertEqual(models["bitaxe-gamma"]["clicks"], 10)
        self.assertEqual(models["bitaxe-gamma"]["score"], 23)

    def test_clicks_skip_cleanly_without_token(self):
        clicks, status = FP.fetch_clicks("")
        self.assertEqual(clicks, {})
        self.assertFalse(status["ok"])
        self.assertIn("CLICKS_TOKEN", status["reason"])

    def test_clicks_read_by_miner_when_token_works(self):
        def opener(req, timeout=0):
            self.assertIn("days=30", req.full_url)
            self.assertEqual(req.get_header("Authorization"), "Bearer test-token")
            return FakeResp(CLICKS_JSON)
        clicks, status = FP.fetch_clicks("test-token", opener=opener)
        self.assertTrue(status["ok"])
        self.assertEqual(clicks["avalon-nano-3s"], 7)
        self.assertEqual(clicks["bitaxe-gamma"], 5)


class FetchRun(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.out = Path(self.tmp.name) / "popularity.json"

    def tearDown(self):
        self.tmp.cleanup()

    def test_daily_guard_skips_when_today_exists(self):
        day = "2026-12-27"
        self.out.write_text(json.dumps({"date_et": day, "models": {"bitaxe-gamma": {"score": 1}}}))
        rc = FP.run([], out_path=self.out, now=datetime(2026, 12, 27, 18, tzinfo=timezone.utc),
                    shopify_shops={}, woo_shops={})
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.out.read_text())["models"]["bitaxe-gamma"]["score"], 1)

    def test_shop_http_error_does_not_fail_and_other_signals_still_score(self):
        def opener(req, timeout=0):
            url = req.full_url
            if "bitcoinmerch.com" in url:
                raise OSError("offline")
            if "solosatoshi.com" in url and "wc/store" in url:
                return FakeResp(WOO_JSON)
            if "futurebit.io" in url:
                return FakeResp('<a href="/products/apollo-iii-standard">Apollo</a>')
            raise OSError("skip")
        shops = {
            "bitcoinmerch": FP.SHOPIFY_HTML_SHOPS["bitcoinmerch"],
            "futurebit": FP.SHOPIFY_HTML_SHOPS["futurebit"],
        }
        woo = {"solosatoshi": FP.WOO_SHOPS["solosatoshi"]}
        with patch.object(FP.time, "sleep", lambda *_: None):
            rc = FP.run(["--force"], opener=opener, out_path=self.out,
                        now=datetime(2026, 12, 27, 18, tzinfo=timezone.utc),
                        token="", shopify_shops=shops, woo_shops=woo)
        self.assertEqual(rc, 0)
        data = json.loads(self.out.read_text())
        self.assertFalse(data["shops"]["bitcoinmerch"]["ok"])
        self.assertTrue(data["shops"]["solosatoshi"]["ok"])
        self.assertTrue(data["shops"]["futurebit"]["ok"])
        self.assertGreater(data["models"]["bitaxe-gamma"]["best_selling"], 0)
        self.assertGreater(data["models"]["futurebit-apollo-iii"]["best_selling"], 0)
        self.assertEqual(data["clicks"]["ok"], False)

    def test_all_external_failures_keep_last_good_file(self):
        previous = {"date_et": "2026-12-26", "models": {"bitaxe-gamma": {"score": 99}}, "ranked": ["bitaxe-gamma"]}
        self.out.write_text(json.dumps(previous))

        def opener(req, timeout=0):
            raise OSError("offline")

        with patch.object(FP.time, "sleep", lambda *_: None):
            rc = FP.run(["--force"], opener=opener, out_path=self.out,
                        now=datetime(2026, 12, 27, 18, tzinfo=timezone.utc),
                        token="", shopify_shops=FP.SHOPIFY_HTML_SHOPS, woo_shops=FP.WOO_SHOPS)
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(self.out.read_text())["models"]["bitaxe-gamma"]["score"], 99)


class CarouselRanking(unittest.TestCase):
    def test_sold_out_models_are_excluded(self):
        picks = B.popular_miners()
        sold = sold_out_ids()
        self.assertTrue(picks)
        self.assertLessEqual(len(picks), 15)
        for mid in picks:
            self.assertNotIn(mid, sold, mid)
            self.assertGreater(B.shops_stocking(mid), 0)
            offer = B.pick_price(mid)
            self.assertIsNotNone(offer)
            self.assertIsNotNone(B.usd(offer))
        for mid in sold:
            if mid in B.LIVE_TRACKED:
                self.assertNotIn(mid, picks)

    def test_ranks_by_popularity_json_score(self):
        live = [m for m in B.LIVE_TRACKED if B.carousel_available(m)]
        self.assertGreaterEqual(len(live), 3)
        high, mid, low = live[0], live[1], live[2]
        fake = {"models": {m: {"score": 1} for m in live}}
        fake["models"][high] = {"score": 10}
        fake["models"][mid] = {"score": 50}
        fake["models"][low] = {"score": 30}
        ranked = B.popular_miners(limit=15, popularity=fake)
        self.assertEqual(ranked[0], mid)
        self.assertLess(ranked.index(mid), ranked.index(low))
        self.assertLess(ranked.index(low), ranked.index(high))

    def test_fallback_when_popularity_json_missing_or_empty(self):
        missing = B.popular_miners(popularity={})
        empty = B.popular_miners(popularity={"models": {}})
        self.assertEqual(missing, empty)
        self.assertTrue(missing)
        scores = [B.demand_score(m, {}) for m in missing]
        self.assertEqual(scores, sorted(scores, reverse=True))
        for mid in missing:
            self.assertEqual(
                B.demand_score(mid, {}),
                B.shops_stocking(mid) * 10 + B.STATS[mid]["sellers"] * 3,
            )

    def test_unknown_model_falls_back_to_stocking(self):
        live = [m for m in B.LIVE_TRACKED if B.carousel_available(m)]
        target = live[-1]
        fake = {"models": {live[0]: {"score": 1}}}
        self.assertEqual(
            B.demand_score(target, fake),
            B.shops_stocking(target) * 10 + B.STATS[target]["sellers"] * 3,
        )

    def test_popular_default_is_only_a_tie_breaker(self):
        live = [m for m in B.LIVE_TRACKED if B.carousel_available(m)]
        pinned = next(m for m in B.POPULAR_DEFAULT if m in live)
        other = next((m for m in live if m not in B.POPULAR_DEFAULT), None)
        self.assertIsNotNone(other)
        fake = {"models": {m: {"score": 1} for m in live}}
        fake["models"][pinned] = {"score": 5}
        fake["models"][other] = {"score": 50}
        ranked = B.popular_miners(popularity=fake)
        self.assertEqual(ranked[0], other)
        tied = {"models": {m: {"score": 1} for m in live}}
        tied["models"][pinned] = {"score": 20}
        tied["models"][other] = {"score": 20}
        ranked_tied = B.popular_miners(popularity=tied)
        self.assertLess(ranked_tied.index(pinned), ranked_tied.index(other))


if __name__ == "__main__":
    unittest.main()
