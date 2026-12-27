"""Load published mining-news posts from data/news.json for the banner and /news/ pages."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NEWS_PATH = ROOT / "data" / "news.json"


def load_news(path=None):
    """Return posts newest-first. Missing or broken files yield an empty list."""
    p = Path(path) if path else NEWS_PATH
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text())
    except (OSError, ValueError):
        return []
    posts = data.get("posts") if isinstance(data, dict) else data
    if not isinstance(posts, list):
        return []
    clean = [x for x in posts if isinstance(x, dict) and x.get("slug") and x.get("headline")]
    clean.sort(key=lambda x: (x.get("date") or "", x.get("slug") or ""), reverse=True)
    return clean


def latest_post(posts=None):
    posts = load_news() if posts is None else posts
    return posts[0] if posts else None


def banner_html(posts=None):
    """Slim top news bar. Empty string when there is no published post."""
    post = latest_post(posts)
    if not post:
        return ""
    slug = post["slug"]
    headline = post.get("headline") or post.get("title") or ""
    return (
        '<div class="news-bar" role="region" aria-label="Mining news">'
        '<div class="wrap news-bar-inner">'
        '<span class="news-pill">NEWS</span>'
        f'<a class="news-headline" href="/news/{slug}/">{_esc(headline)}</a>'
        f'<a class="news-read" href="/news/{slug}/">Read →</a>'
        "</div></div>"
    )


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))
