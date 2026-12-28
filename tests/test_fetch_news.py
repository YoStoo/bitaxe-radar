"""fetch_news: RSS parse, relevance, dedup, daily cap, and graceful fallbacks. No network."""
import json
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import patch

import sys
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts"))
import fetch_news as FN  # noqa: E402

RSS = b"""<?xml version="1.0"?>
<rss version="2.0"><channel>
<item>
  <title>Bitcoin mining difficulty drops after a slow week</title>
  <link>https://example-news.test/difficulty?utm_source=rss</link>
  <description>Home miners earn a bit more after the adjustment.</description>
  <pubDate>Sun, 27 Dec 2026 16:00:00 +0000</pubDate>
</item>
<item>
  <title>Celebrity launches a new NFT collection</title>
  <link>https://example-news.test/nft</link>
  <description>Unrelated culture story.</description>
  <pubDate>Sun, 27 Dec 2026 12:00:00 +0000</pubDate>
</item>
</channel></rss>
"""

STORE = {
    "updated_at": "2026-12-26T00:00:00Z",
    "posts": [{
        "slug": "old-story",
        "date": "2026-12-20",
        "headline": "Older mining headline here",
        "title": "Older story",
        "summary": "Already published.",
        "source_name": "Example",
        "source_url": "https://example-news.test/already",
        "body": ["Already published."],
        "tie_in": None,
    }],
}


def draft_body():
    sentence = "Home miners should read the original report and treat solo mining as a lottery, not income. "
    para = (sentence * 6).strip()
    return [para, para, para, para]


class FakeClient:
    def __init__(self, api_key="test-key", draft=None, error=None):
        self.api_key = api_key
        self.draft = draft
        self.error = error
        self.calls = 0

    def call(self, body):
        self.calls += 1
        if self.error:
            raise self.error
        payload = self.draft or {
            "headline": "Difficulty drops after a slow week",
            "title": "Bitcoin difficulty drops after a slow week",
            "summary": "A slower week led to an easier difficulty adjustment.",
            "body": draft_body(),
            "tie_in": {"href": "/solo-odds/", "label": "Check solo odds", "text": "See today's odds."},
        }
        return {"content": [{"type": "text", "text": json.dumps(payload)}]}


class FakeResp:
    def __init__(self, data):
        self.data = data

    def read(self):
        return self.data

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False


class ParseAndFilter(unittest.TestCase):
    def test_parse_rss_and_relevance(self):
        items = FN.parse_feed(RSS, "Example")
        self.assertEqual(len(items), 2)
        self.assertTrue(FN.is_relevant(items[0]))
        self.assertFalse(FN.is_relevant(items[1]))

    def test_canonical_url_strips_utm(self):
        self.assertEqual(
            FN.canonical_url("https://Example-News.test/difficulty/?utm_source=rss"),
            "https://example-news.test/difficulty",
        )

    def test_dedup_skips_published_source(self):
        items = FN.parse_feed(RSS, "Example")
        store = {"posts": [{"source_url": "https://example-news.test/difficulty", "date": "2026-12-01", "slug": "x", "headline": "h"}]}
        self.assertIsNone(FN.pick_candidate(items, store))

    def test_pick_newest_relevant(self):
        items = FN.parse_feed(RSS, "Example")
        pick = FN.pick_candidate(items, STORE)
        self.assertIsNotNone(pick)
        self.assertIn("difficulty", pick["title"].lower())


class Fallbacks(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "news.json"
        self.path.write_text(json.dumps(STORE))

    def tearDown(self):
        self.tmp.cleanup()

    def test_no_api_key_keeps_posts(self):
        def opener(req, timeout=0):
            return FakeResp(RSS)
        rc = FN.run([], client=FakeClient(api_key=""), opener=opener, news_path=self.path,
                    now=datetime(2026, 12, 28, 15, tzinfo=timezone.utc),
                    feeds=[("Example", "https://example-news.test/rss")])
        self.assertEqual(rc, 0)
        data = json.loads(self.path.read_text())
        self.assertEqual(len(data["posts"]), 1)

    def test_unreachable_feed_is_non_fatal(self):
        def opener(req, timeout=0):
            raise OSError("offline")
        rc = FN.run([], client=FakeClient(), opener=opener, news_path=self.path,
                    now=datetime(2026, 12, 28, 15, tzinfo=timezone.utc),
                    feeds=[("Example", "https://example-news.test/rss")])
        self.assertEqual(rc, 0)
        self.assertEqual(len(json.loads(self.path.read_text())["posts"]), 1)

    def test_daily_cap_skips_when_today_exists(self):
        store = json.loads(self.path.read_text())
        store["posts"][0]["date"] = "2026-12-28"
        self.path.write_text(json.dumps(store))
        client = FakeClient()
        rc = FN.run([], client=client, opener=lambda req, timeout=0: FakeResp(RSS), news_path=self.path,
                    now=datetime(2026, 12, 28, 15, tzinfo=timezone.utc),
                    feeds=[("Example", "https://example-news.test/rss")])
        self.assertEqual(rc, 0)
        self.assertEqual(client.calls, 0)

    def test_publishes_one_new_post(self):
        rc = FN.run([], client=FakeClient(), opener=lambda req, timeout=0: FakeResp(RSS), news_path=self.path,
                    now=datetime(2026, 12, 28, 15, tzinfo=timezone.utc),
                    feeds=[("Example", "https://example-news.test/rss")])
        self.assertEqual(rc, 0)
        data = json.loads(self.path.read_text())
        self.assertEqual(len(data["posts"]), 2)
        self.assertEqual(data["posts"][0]["date"], "2026-12-28")
        self.assertIn("difficulty", data["posts"][0]["source_url"])

    def test_main_never_raises(self):
        with patch.object(FN, "run", side_effect=RuntimeError("boom")):
            self.assertEqual(FN.main(), 0)


class ClaudePayload(unittest.TestCase):
    def test_ask_claude_omits_temperature(self):
        recorded = {}

        class Recorder(FakeClient):
            def call(self, body):
                recorded["body"] = body
                return super().call(body)

        item = {
            "title": "Bitcoin mining difficulty drops after a slow week",
            "url": "https://example-news.test/difficulty",
            "source_name": "Example",
            "summary": "Home miners earn a bit more after the adjustment.",
        }
        FN.ask_claude(item, Recorder())
        body = recorded["body"]
        self.assertNotIn("temperature", body)
        self.assertEqual(body["model"], FN.MODEL)
        self.assertEqual(body["max_tokens"], 1800)
        self.assertEqual(body["messages"][0]["role"], "user")
        self.assertIn("difficulty", body["messages"][0]["content"].lower())


class BannerHelper(unittest.TestCase):
    def test_banner_empty_without_posts(self):
        import news_pages as NEWS
        self.assertEqual(NEWS.banner_html([]), "")
        html = NEWS.banner_html([{"slug": "x", "headline": "Short mining headline"}])
        self.assertIn("NEWS", html)
        self.assertIn("/news/x/", html)


class NewsCovers(unittest.TestCase):
    def test_product_photo_when_story_names_a_home_miner(self):
        import news_pages as NEWS
        post = {"slug": "bitaxe-desk", "headline": "A Bitaxe on a desk", "title": "Home Bitaxe notes",
                "summary": "A short recap.", "body": ["Collectors watched Bitaxe Gamma prices."]}
        html = NEWS.cover_html(post)
        self.assertIn("/img/models/bitaxe-gamma.webp", html)
        self.assertIn("news-cover-photo", html)
        self.assertNotIn("<svg", html)

    def test_svg_cover_for_difficulty_story(self):
        import news_pages as NEWS
        post = {"slug": "diff-drop", "headline": "Difficulty falls", "title": "Network difficulty drops",
                "summary": "The adjustment made mining easier.", "body": ["Difficulty fell after a slow stretch."]}
        self.assertIsNone(NEWS.match_product(post))
        html = NEWS.cover_html(post)
        self.assertIn("news-cover-art", html)
        self.assertIn("<svg", html)
        self.assertEqual(NEWS.topic_for(post), "Difficulty")
        tile = NEWS.tile_html({**post, "date": "2026-12-27", "source_name": "The Block",
                               "source_url": "https://www.theblock.co/example"})
        self.assertIn("Read at The Block", tile)
        self.assertIn("Dec 27, 2026", tile)
        self.assertNotIn("original wording", tile)

    def test_custom_cover_photo_wins_over_fallback(self):
        import news_pages as NEWS
        post = {"slug": "difficulty-drops-2026-first-down-year", "headline": "Difficulty falls",
                "title": "Bitcoin difficulty drops", "summary": "A cut.", "body": ["Difficulty fell."]}
        html = NEWS.cover_html(post)
        self.assertIn("/img/news/difficulty-drops-2026-first-down-year.jpg", html)
        self.assertIn("news-cover-custom", html)
        self.assertNotIn("<svg", html)


if __name__ == "__main__":
    unittest.main()
