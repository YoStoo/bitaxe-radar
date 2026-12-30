"""Shop info pages, news banner/blog, and sitemap coverage. Run after `python3 build_site.py`."""
import json
import unittest
from pathlib import Path

import shop_info as SHOPS

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
LATEST = json.loads((ROOT / "data" / "latest.json").read_text())
NEWS = json.loads((ROOT / "data" / "news.json").read_text())


def read(path):
    return (SITE / "index.html").read_text() if path == "/" else (SITE / path.strip("/") / "index.html").read_text()


class ShopPages(unittest.TestCase):
    def test_all_tracked_shops_have_pages(self):
        self.assertEqual(len(LATEST["sellers"]), len(SHOPS.SHOP_SLUGS))
        self.assertIn("projecthash", LATEST["sellers"])
        self.assertEqual(set(SHOPS.SHOP_SLUGS), set(LATEST["sellers"]))
        index = read("/shops/")
        self.assertIn("<h1>Shops</h1>", index)
        for sid, seller in LATEST["sellers"].items():
            slug = SHOPS.slug_for(sid)
            self.assertTrue(slug, sid)
            self.assertIn(f'href="/shops/{slug}/"', index)
            page = read(f"/shops/{slug}/")
            self.assertIn(f"<h1>{seller['name']}</h1>", page)
            self.assertIn("Shipping, warranty, and returns", page)
            self.assertIn("+ shipping (varies by region)", page)
            self.assertIn("Official site:", page)
            self.assertIn(seller["url"].replace("https://", "").rstrip("/").split("/")[0], page)

    def test_solo_satoshi_uses_only_verified_facts(self):
        page = read("/shops/solo-satoshi/")
        self.assertIn("Houston, Texas", page)
        self.assertIn("Not stated", page)  # warranty and returns were not found
        self.assertIn("affiliate", page.lower())
        self.assertIn("aff/8840/", page)
        self.assertNotIn("lifetime warranty", page.lower())
        self.assertIn("Solo Satoshi — Shipping, Returns &amp; Live Miner Prices | Bitaxe Radar", page)

    def test_project_hash_page_uses_verified_facts_and_affiliate_links(self):
        page = read("/shops/project-hash/")
        self.assertIn("<h1>Project Hash</h1>", page)
        self.assertIn("Not stated", page)  # ships-from was not published
        self.assertIn("Manufacturer warranty", page)
        self.assertIn("Final once the order is processed", page)
        self.assertIn("card, bank transfer, or crypto", page)
        article = page.split("<article>", 1)[1].split("</article>", 1)[0]
        self.assertIn("affiliate", article.lower())
        self.assertIn('class="aff"', article)
        self.assertIn('data-shop="projecthash"', page)
        self.assertIn('data-aff="1"', page)
        offers = [o for o in LATEST["offers"] if o["seller"] == "projecthash"]
        self.assertTrue(offers)
        gamma = next(o for o in offers if o["model"] == "bitaxe-gamma")
        self.assertIn(gamma["url"] + "?ref=bitaxe-radar-b6c", page)
        if gamma.get("shipping_fee"):
            self.assertIn(gamma["shipping_fee"], page)

    def test_shop_page_lists_live_miners_with_buy_and_model_link(self):
        page = read("/shops/solo-satoshi/")
        offers = [o for o in LATEST["offers"] if o["seller"] == "solosatoshi"]
        self.assertTrue(offers)
        self.assertIn("/models/", page)
        self.assertIn("+ shipping (varies by region)", page)
        self.assertIn(">Buy", page)
        for o in offers[:3]:
            self.assertIn(f'href="/models/{o["model"]}/"', page)

    def test_model_page_has_shop_info_links_and_no_about_shops_block(self):
        h = read("/models/bitaxe-gamma/")
        self.assertNotIn("About these shops", h)
        self.assertNotIn('class="about-shops"', h)
        table = h.split('class="offers slim"', 1)[1].split("</table>", 1)[0]
        self.assertIn('class="shop-info"', table)
        self.assertIn("Shop info", table)
        self.assertRegex(table, r'href="/shops/[a-z0-9-]+/"')

    def test_shops_in_footer_and_sitemap(self):
        home = read("/")
        foot = home.split("<footer")[1]
        self.assertIn('href="/shops/"', foot)
        sitemap = (SITE / "sitemap.xml").read_text()
        self.assertIn("https://bitaxeradar.com/shops/</loc>", sitemap)
        for slug in SHOPS.SHOP_SLUGS.values():
            self.assertIn(f"https://bitaxeradar.com/shops/{slug}/</loc>", sitemap)


class NewsPages(unittest.TestCase):
    def test_banner_on_home_when_posts_exist(self):
        posts = NEWS["posts"]
        self.assertGreaterEqual(len(posts), 2)
        newest = sorted(posts, key=lambda p: p["date"], reverse=True)[0]
        home = read("/")
        self.assertIn('class="news-bar"', home)
        self.assertIn(">NEWS</span>", home)
        self.assertIn(newest["headline"], home)
        self.assertIn(f'href="/news/{newest["slug"]}/"', home)
        self.assertIn("Read →", home)
        # banner sits above the header
        self.assertLess(home.find('class="news-bar"'), home.find('<header class="top">'))

    def test_news_index_and_article(self):
        index = read("/news/")
        self.assertIn("<h1>News</h1>", index)
        self.assertNotIn("Home mining desk", index)
        self.assertIn('class="news-grid"', index)
        self.assertIn('data-cols="4"', index)
        self.assertIn('data-news-view="4"', index)
        self.assertIn('data-news-view="3"', index)
        self.assertIn('data-news-view="1"', index)
        self.assertIn('aria-label="Four-column grid"', index)
        self.assertIn('aria-label="Three-column grid"', index)
        self.assertIn('aria-label="List view"', index)
        self.assertIn('title="Four-column grid"', index)
        self.assertNotRegex(index, r'data-news-view="4"[^>]*>4<')
        self.assertNotIn("news-tile-featured", index)
        self.assertIn('class="news-hub news-style-1"', index)
        self.assertIn('class="news-hub-bar"', index)
        self.assertNotIn("original wording", index)
        self.assertNotIn("not a copy of the article", index)
        posts = sorted(NEWS["posts"], key=lambda p: p["date"], reverse=True)
        positions = [index.find(p["title"]) for p in posts]
        self.assertTrue(all(x >= 0 for x in positions))
        self.assertEqual(positions, sorted(positions))
        post = posts[0]
        self.assertIn(post["summary"], index)
        self.assertIn(post["source_name"], index)
        self.assertIn(f'Read at {post["source_name"]}', index)
        self.assertIn(post["date"], index)
        self.assertIn('class="news-cover', index)
        self.assertNotRegex(index, r'<img[^>]+src="https?://')
        for p in posts:
            self.assertIn(f'href="/news/{p["slug"]}/"', index)
            self.assertIn(p["source_url"], index)
            self.assertIn(f'/img/news/{p["slug"]}.jpg', index)
            self.assertTrue((SITE / "img" / "news" / f'{p["slug"]}.jpg').is_file())
            self.assertNotIn("This recap is original wording", index)
        article = read(f"/news/{post['slug']}/")
        self.assertIn(post["title"], article)
        self.assertIn(post["source_url"], article)
        self.assertIn(post["source_name"], article)
        self.assertNotIn("original wording", article)
        self.assertNotIn("not a copy of that article", article)
        self.assertIn('class="news-article-cover"', article)
        self.assertIn(f'/img/news/{post["slug"]}.jpg', article)
        words = len(" ".join(post["body"]).split())
        self.assertGreaterEqual(words, 280)
        self.assertLessEqual(words, 480)
        if post.get("tie_in"):
            self.assertIn(post["tie_in"]["href"], article)
        china = next(p for p in posts if p["slug"] == "china-wider-mining-definition")
        china_page = read(f"/news/{china['slug']}/")
        self.assertNotIn('class="news-tie"', china_page)
        self.assertNotIn("original wording", china_page)

    def test_news_tab_in_top_nav(self):
        for path in ("/", "/news/", "/miners/", "/deals/", "/guides/"):
            html = read(path)
            nav = html.split('<nav aria-label="Main">', 1)[1].split("</nav>", 1)[0]
            self.assertIn('href="/news/"', nav)
            self.assertIn(">News</a>", nav)
        news = read("/news/")
        self.assertRegex(news, r'<a href="/news/"[^>]*aria-current="page"')
        article = read(f"/news/{NEWS['posts'][0]['slug']}/")
        self.assertRegex(article, r'<a href="/news/"[^>]*aria-current="page"')

    def test_news_previews_are_removed(self):
        for n in (1, 2, 3):
            self.assertFalse((SITE / f"news-preview-{n}.html").exists())
        index = read("/news/")
        self.assertNotIn("Preview", index)
        self.assertNotIn("news-style-2", index)
        self.assertNotIn("news-style-3", index)
        self.assertNotIn("data-topic-filter", index)

    def test_news_in_footer_and_sitemap(self):
        foot = read("/").split("<footer")[1]
        self.assertIn('href="/news/"', foot)
        sitemap = (SITE / "sitemap.xml").read_text()
        self.assertIn("https://bitaxeradar.com/news/</loc>", sitemap)
        for post in NEWS["posts"]:
            self.assertIn(f"https://bitaxeradar.com/news/{post['slug']}/</loc>", sitemap)
            self.assertTrue(post["source_url"].startswith("https://"))
            self.assertNotIn("example.com", post["source_url"])


if __name__ == "__main__":
    unittest.main()
