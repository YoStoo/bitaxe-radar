"""Load published mining-news posts from data/news.json for the banner and /news/ pages."""
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent
NEWS_PATH = ROOT / "data" / "news.json"
IMG_DIR = ROOT / "site" / "img" / "models"
NEWS_IMG_DIR = ROOT / "site" / "img" / "news"
NEWS_IMG_EXTS = (".jpg", ".jpeg", ".webp", ".png")

# Product photos already in the repo. Specific models first, then brand / category fallbacks.
PRODUCT_COVERS = (
    (r"nerdqaxe\+\+|nerdqaxe plus|nerdqaxe", "nerdqaxe-pp", "NerdQaxe++ four-chip solo Bitcoin miner"),
    (r"nerdaxe gaia copper", "nerdaxe-gaia-copper-pro", "Nerdaxe Gaia Copper Pro Bitcoin miner"),
    (r"nerdaxe gaia", "nerdaxe-gaia", "Nerdaxe Gaia solo Bitcoin miner"),
    (r"nerdaxe", "nerdaxe-gamma", "Nerdaxe Gamma solo Bitcoin miner"),
    (r"bitaxe gamma duo|gamma duo", "bitaxe-gamma-duo", "Bitaxe Gamma Duo dual-chip solo Bitcoin miner"),
    (r"bitaxe gt|gamma turbo", "bitaxe-gt-801", "Bitaxe GT 801 solo Bitcoin miner"),
    (r"bitaxe gamma hex|gamma hex", "bitaxe-gamma-hex", "Bitaxe Gamma Hex solo Bitcoin miner"),
    (r"bitaxe touch", "bitaxe-touch", "Bitaxe Touch desk Bitcoin miner"),
    (r"bitaxe supra", "bitaxe-supra", "Bitaxe Supra solo Bitcoin miner"),
    (r"bitaxe ultra", "bitaxe-ultra", "Bitaxe Ultra solo Bitcoin miner"),
    (r"bitaxe", "bitaxe-gamma", "Bitaxe Gamma solo Bitcoin miner"),
    (r"avalon nano", "avalon-nano-3s", "Canaan Avalon Nano 3S desk Bitcoin miner"),
    (r"avalon mini", "avalon-mini-3", "Canaan Avalon Mini 3 heater Bitcoin miner"),
    (r"avalon q", "avalon-q", "Canaan Avalon Q home Bitcoin miner"),
    (r"avalon", "avalon-nano-3s", "Canaan Avalon Nano 3S desk Bitcoin miner"),
    (r"heatbit maxi", "heatbit-maxi", "Heatbit Maxi heater Bitcoin miner"),
    (r"heatbit trio", "heatbit-trio", "Heatbit Trio heater Bitcoin miner"),
    (r"heatbit canvas", "heatbit-canvas", "Heatbit Canvas heater Bitcoin miner"),
    (r"heatbit", "heatbit-trio", "Heatbit Trio heater Bitcoin miner"),
    (r"home heaters?|heater miners?|space heaters?", "heatbit-maxi", "Heatbit Maxi heater Bitcoin miner"),
    (r"solo miners?", "bitaxe-gamma", "Bitaxe Gamma solo Bitcoin miner"),
)

PHOTO_SIZE = {
    "bitaxe-gamma": (627, 864),
    "bitaxe-gamma-duo": (606, 824),
    "bitaxe-gt-801": (827, 864),
    "bitaxe-gamma-hex": (796, 697),
    "bitaxe-supra": (595, 864),
    "bitaxe-ultra": (481, 800),
    "bitaxe-touch": (463, 463),
    "nerdaxe-gamma": (644, 864),
    "nerdaxe-gaia": (752, 841),
    "nerdaxe-gaia-copper-pro": (733, 749),
    "nerdqaxe-pp": (463, 721),
    "avalon-nano-3s": (800, 377),
    "avalon-mini-3": (800, 560),
    "avalon-q": (443, 800),
    "heatbit-trio": (333, 800),
    "heatbit-maxi": (311, 800),
    "heatbit-canvas": (800, 714),
}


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


def pretty_date(day):
    from datetime import datetime
    try:
        d = datetime.strptime(day, "%Y-%m-%d")
        return f"{d:%b} {d.day}, {d.year}"
    except (TypeError, ValueError):
        return day or ""


def post_blob(post):
    parts = [post.get("headline"), post.get("title"), post.get("summary"), post.get("source_title")]
    parts.extend(post.get("body") or [])
    return " ".join(str(p) for p in parts if p)


def lead_blob(post):
    parts = [post.get("headline"), post.get("title"), post.get("summary"), post.get("source_title")]
    return " ".join(str(p) for p in parts if p)


def topic_for(post):
    """Short topic pill for a news tile."""
    rules = (
        (r"stratum|hijack|security alert|unencrypted", "Security"),
        (r"regulat|draft notice|comment period|wider definition|proposes treating", "Regulation"),
        (r"mining difficulty|difficulty (fell|falls|drop|cut|adjust)|difficult", "Difficulty"),
        (r"hashrate|hash rate|exahash|petahash", "Hashrate"),
        (r"mining pool|pool links?|\bpools?\b", "Pools"),
        (r"energy|electric|power grid|\bgrid\b", "Energy"),
        (r"block reward|halving", "Network"),
        (r"heatbit|heater|avalon", "Home mining"),
        (r"bitaxe|nerdqaxe|solo min", "Hardware"),
    )
    for blob in (lead_blob(post).lower(), post_blob(post).lower()):
        for pat, label in rules:
            if re.search(pat, blob):
                return label
    return "Mining"


def match_product(post):
    """Return (stem, alt) when a story names a tracked home miner or category."""
    blob = post_blob(post)
    best = None
    for pat, stem, alt in PRODUCT_COVERS:
        if not (IMG_DIR / f"{stem}.webp").exists():
            continue
        m = re.search(pat, blob, re.I)
        if m and (best is None or m.start() < best[0]):
            best = (m.start(), stem, alt)
    return (best[1], best[2]) if best else None


def art_kind(post):
    for blob in (lead_blob(post).lower(), post_blob(post).lower()):
        if re.search(r"stratum|hijack|security alert|unencrypted", blob):
            return "pools"
        if re.search(r"regulat|draft notice|comment period|wider definition|proposes treating", blob):
            return "policy"
        if re.search(r"mining difficulty|difficulty (fell|falls|drop|cut|adjust)|difficult", blob):
            return "difficulty"
        if re.search(r"\bpools?\b", blob):
            return "pools"
        if re.search(r"energy|electric|\bgrid\b", blob):
            return "energy"
        if re.search(r"hashrate|hash rate|\bblock\b", blob):
            return "hash"
    return "radar"


def custom_cover_path(post):
    """Return a site URL for a custom cover, or None.

    Uses post['image'] when it names a file in site/img/news/, otherwise
    auto-detects site/img/news/<slug>.jpg|.jpeg|.webp|.png.
    """
    names = []
    raw = str(post.get("image") or "").strip()
    if raw:
        names.append(Path(raw).name)
    slug = str(post.get("slug") or "").strip()
    if slug:
        names.extend(f"{slug}{ext}" for ext in NEWS_IMG_EXTS)
    seen = set()
    for name in names:
        if not name or name in seen or name.startswith("."):
            continue
        seen.add(name)
        path = NEWS_IMG_DIR / name
        if path.is_file() and path.parent.resolve() == NEWS_IMG_DIR.resolve():
            return f"/img/news/{name}"
    return None


def cover_html(post, *, eager=False):
    """Custom generated photo first, then a repo product photo, then SVG art."""
    load = 'fetchpriority="high" decoding="async"' if eager else 'loading="lazy" decoding="async"'
    custom = custom_cover_path(post)
    if custom:
        alt = post.get("title") or post.get("headline") or "News cover"
        return (
            f'<div class="news-cover news-cover-custom">'
            f'<img src="{_esc(custom)}" width="1280" height="720" alt="{_esc(alt)}" {load}>'
            f"</div>"
        )
    product = match_product(post)
    if product:
        stem, alt = product
        w, h = PHOTO_SIZE.get(stem, (800, 800))
        return (
            f'<div class="news-cover news-cover-photo">'
            f'<img src="/img/models/{stem}.webp" width="{w}" height="{h}" alt="{_esc(alt)}" {load}>'
            f"</div>"
        )
    kind = art_kind(post)
    return f'<div class="news-cover news-cover-art" data-art="{kind}">{_svg_art(kind, post.get("slug") or "news")}</div>'


def tile_html(post, *, index=0):
    slug = post["slug"]
    href = f"/news/{_esc(slug)}/"
    title = post.get("title") or post["headline"]
    source = post.get("source_name") or "the source"
    src_url = post.get("source_url") or ""
    date = post.get("date") or ""
    topic = topic_for(post)
    src_link = ""
    if src_url:
        src_link = (
            f'<a class="news-src-link" href="{_esc(src_url)}" rel="nofollow noopener" target="_blank">'
            f"Read at {_esc(source)} →</a>"
        )
    return (
        f'<article class="news-tile" style="--i:{index}">'
        f'<a class="news-tile-main" href="{href}">'
        f"{cover_html(post, eager=index < 4)}"
        f'<div class="news-tile-body">'
        f'<p class="news-tile-meta"><span class="news-topic">{_esc(topic)}</span>'
        f'<time datetime="{_esc(date)}">{_esc(pretty_date(date))}</time></p>'
        f"<h2>{_esc(title)}</h2>"
        f'<p class="news-tile-recap">{_esc(post.get("summary") or "")}</p>'
        f"</div></a>"
        f'<p class="news-tile-src"><span>{_esc(source)}</span>{src_link}</p>'
        f"</article>"
    )


VIEW_ICONS = {
    "4": (
        '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
        '<rect x="1.4" y="2.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="6.1" y="2.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="10.8" y="2.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="15.5" y="2.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="1.4" y="11.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="6.1" y="11.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="10.8" y="11.2" width="3.4" height="6.6" rx="0.8"/>'
        '<rect x="15.5" y="11.2" width="3.4" height="6.6" rx="0.8"/>'
        "</svg>"
    ),
    "3": (
        '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
        '<rect x="1.6" y="2.2" width="4.6" height="6.6" rx="0.8"/>'
        '<rect x="7.7" y="2.2" width="4.6" height="6.6" rx="0.8"/>'
        '<rect x="13.8" y="2.2" width="4.6" height="6.6" rx="0.8"/>'
        '<rect x="1.6" y="11.2" width="4.6" height="6.6" rx="0.8"/>'
        '<rect x="7.7" y="11.2" width="4.6" height="6.6" rx="0.8"/>'
        '<rect x="13.8" y="11.2" width="4.6" height="6.6" rx="0.8"/>'
        "</svg>"
    ),
    "1": (
        '<svg viewBox="0 0 20 20" aria-hidden="true" focusable="false">'
        '<rect x="1.6" y="2.4" width="5.2" height="4.2" rx="0.8"/>'
        '<rect x="8.2" y="3.1" width="10.2" height="1.3" rx="0.6"/>'
        '<rect x="8.2" y="5.3" width="7.4" height="1.3" rx="0.6"/>'
        '<rect x="1.6" y="7.9" width="5.2" height="4.2" rx="0.8"/>'
        '<rect x="8.2" y="8.6" width="10.2" height="1.3" rx="0.6"/>'
        '<rect x="8.2" y="10.8" width="7.4" height="1.3" rx="0.6"/>'
        '<rect x="1.6" y="13.4" width="5.2" height="4.2" rx="0.8"/>'
        '<rect x="8.2" y="14.1" width="10.2" height="1.3" rx="0.6"/>'
        '<rect x="8.2" y="16.3" width="7.4" height="1.3" rx="0.6"/>'
        "</svg>"
    ),
}
VIEW_LABELS = {"4": "Four-column grid", "3": "Three-column grid", "1": "List view"}


def view_switcher_html():
    buttons = []
    for key in ("4", "3", "1"):
        on = key == "4"
        label = VIEW_LABELS[key]
        buttons.append(
            f'<button type="button" data-news-view="{key}" aria-pressed="{"true" if on else "false"}" '
            f'aria-label="{label}" title="{label}" class="{"on" if on else ""}">{VIEW_ICONS[key]}</button>'
        )
    return f'<div class="viewtog news-viewtog" role="group" aria-label="News view">{"".join(buttons)}</div>'


NEWS_VIEW_JS = """<script>
(function(){
var grid=document.getElementById('news-grid');if(!grid)return;
var KEY='radar-news-view';
function norm(v){return v==='3'||v==='1'?v:'4';}
function setView(v){v=norm(v);try{localStorage.setItem(KEY,v);}catch(e){}
 grid.setAttribute('data-cols',v);
 [].forEach.call(document.querySelectorAll('[data-news-view]'),function(b){
  var on=b.getAttribute('data-news-view')===v;b.setAttribute('aria-pressed',on?'true':'false');b.classList.toggle('on',on);});}
var saved='4';try{saved=localStorage.getItem(KEY)||'4';}catch(e){}
setView(saved);
[].forEach.call(document.querySelectorAll('[data-news-view]'),function(b){
 b.addEventListener('click',function(){setView(b.getAttribute('data-news-view'));});});
})();
</script>
"""


def index_body(posts):
    if not posts:
        grid = '<p class="news-empty">No news posts yet.</p>'
        switcher = ""
    else:
        tiles = "".join(tile_html(p, index=i) for i, p in enumerate(posts))
        grid = f'<div class="news-grid" id="news-grid" data-cols="4">{tiles}</div>'
        switcher = view_switcher_html()
    return f"""<article class="news-hub news-style-1">
<header class="hero news-hub-hero">
<div class="news-hub-bar">
<div class="news-hub-copy">
<h1>News</h1>
<p class="lede">Short recaps of Bitcoin and home-mining stories, with the original source on every tile.</p>
</div>
{switcher}
</div>
</header>
{grid}
</article>"""


def article_cover(post):
    return f'<div class="news-article-cover">{cover_html(post, eager=True)}</div>'


def preview_tile_html(post, *, index=0, style=1):
    slug = post["slug"]
    href = f"/news/{_esc(slug)}/"
    title = post.get("title") or post["headline"]
    source = post.get("source_name") or "the source"
    src_url = post.get("source_url") or ""
    date = post.get("date") or ""
    topic = topic_for(post)
    src_link = ""
    if src_url:
        arrow = "→" if style != 2 else ""
        src_link = (
            f'<a class="news-src-link" href="{_esc(src_url)}" rel="nofollow noopener" target="_blank">'
            f"Read at {_esc(source)} {arrow}</a>"
        )
    cover = cover_html(post, eager=index < 4)
    if style == 2:
        cover = cover.replace(
            '<div class="news-cover news-cover-custom">',
            f'<div class="news-cover news-cover-custom"><span class="news-cover-pill">{_esc(topic)}</span>',
            1,
        )
        meta = f'<p class="news-tile-meta"><time datetime="{_esc(date)}">{_esc(pretty_date(date))}</time></p>'
        foot = (
            f'<p class="news-tile-src news-tile-hairline"><span>{_esc(source)}</span>'
            f'{src_link}<span class="news-src-arrow" aria-hidden="true">→</span></p>'
        )
    elif style == 3:
        meta = (
            f'<p class="news-tile-meta"><span class="news-topic">{_esc(topic)}</span>'
            f'<time datetime="{_esc(date)}">{_esc(pretty_date(date))}</time></p>'
        )
        foot = f'<p class="news-tile-src"><span>{_esc(source)}</span>{src_link}</p>'
    else:
        meta = (
            f'<p class="news-tile-meta"><span class="news-topic">{_esc(topic)}</span>'
            f'<time datetime="{_esc(date)}">{_esc(pretty_date(date))}</time></p>'
        )
        foot = f'<p class="news-tile-src"><span>{_esc(source)}</span>{src_link}</p>'
    return (
        f'<article class="news-tile" style="--i:{index}" data-topic="{_esc(topic)}">'
        f'<a class="news-tile-main" href="{href}">'
        f"{cover}"
        f'<div class="news-tile-body">{meta}'
        f"<h2>{_esc(title)}</h2>"
        f'<p class="news-tile-recap">{_esc(post.get("summary") or "")}</p>'
        f"</div></a>"
        f"{foot}"
        f"</article>"
    )


NEWS_FILTER_JS = """<script>
(function(){
var pills=[].slice.call(document.querySelectorAll('[data-topic-filter]'));
var tiles=[].slice.call(document.querySelectorAll('.news-tile[data-topic]'));
if(!pills.length)return;
function setFilter(topic){
 pills.forEach(function(b){var on=b.getAttribute('data-topic-filter')===topic;b.setAttribute('aria-pressed',on?'true':'false');b.classList.toggle('on',on);});
 tiles.forEach(function(t){t.hidden=topic!=='All'&&t.getAttribute('data-topic')!==topic;});
}
pills.forEach(function(b){b.addEventListener('click',function(){setFilter(b.getAttribute('data-topic-filter'));});});
})();
</script>
"""


def preview_body(posts, style):
    tiles = "".join(preview_tile_html(p, index=i, style=style) for i, p in enumerate(posts))
    grid = f'<div class="news-grid" id="news-grid" data-cols="4">{tiles}</div>'
    switcher = view_switcher_html()
    lede = "Short recaps of Bitcoin and home-mining stories, with the original source on every tile."
    if style == 2:
        filters = "".join(
            f'<button type="button" data-topic-filter="{name}" aria-pressed="{"true" if name == "All" else "false"}" '
            f'class="{"on" if name == "All" else ""}">{name}</button>'
            for name in ("All", "Difficulty", "Regulation", "Security")
        )
        toolbar = (
            f'<div class="news-hub-bar news-hub-bar-split">'
            f'<div class="news-filters" role="group" aria-label="Filter news by topic">{filters}</div>'
            f"{switcher}</div>"
        )
        return f"""<article class="news-hub news-style-2">
<header class="hero news-hub-hero">
<h1>News</h1>
<p class="lede">{lede}</p>
{toolbar}
</header>
{grid}
</article>"""
    return f"""<article class="news-hub news-style-{style}">
<header class="hero news-hub-hero">
<div class="news-hub-bar">
<div class="news-hub-copy">
<h1>News</h1>
<p class="lede">{lede}</p>
</div>
{switcher}
</div>
</header>
{grid}
</article>"""


def _svg_art(kind, slug):
    sid = re.sub(r"[^a-z0-9]+", "", (slug or "news").lower())[:24] or "news"
    arts = {
        "difficulty": _svg_difficulty,
        "pools": _svg_pools,
        "policy": _svg_policy,
        "energy": _svg_energy,
        "hash": _svg_hash,
        "radar": _svg_radar,
    }
    return arts.get(kind, _svg_radar)(sid)


def _svg_difficulty(sid):
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="nd-{sid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#13203a"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
<linearGradient id="nw-{sid}" x1="0" y1="0" x2="1" y2="0"><stop offset="0" stop-color="#f7931a"/><stop offset="1" stop-color="#ffb04d"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#nd-{sid})"/>
<g fill="none" stroke="#2a3b5f" stroke-width="1">
<path d="M48 72h544M48 132h544M48 192h544M48 252h544M48 312h544"/>
<path d="M112 48v272M208 48v272M304 48v272M400 48v272M496 48v272"/>
</g>
<path class="news-wave" d="M56 118 C 120 108, 150 96, 196 128 S 280 210, 332 188 S 420 92, 476 148 S 560 250, 592 214" fill="none" stroke="url(#nw-{sid})" stroke-width="4" stroke-linecap="round"/>
<path d="M56 118 C 120 108, 150 96, 196 128 S 280 210, 332 188 S 420 92, 476 148 S 560 250, 592 214 L592 312 L56 312 Z" fill="#f7931a" fill-opacity=".12"/>
<g fill="#f7931a"><circle cx="196" cy="128" r="5"/><circle cx="332" cy="188" r="5"/><circle cx="476" cy="148" r="5"/><circle class="news-pulse" cx="592" cy="214" r="6"/></g>
<g fill="none" stroke="#5b74a6" stroke-opacity=".45"><circle cx="548" cy="78" r="34"/><circle cx="548" cy="78" r="20"/><circle cx="548" cy="78" r="8"/></g>
<path d="M548 78 L572 52 A34 34 0 0 1 580 70 Z" fill="#f7931a" fill-opacity=".45"/>
</svg>'''


def _svg_pools(sid):
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="np-{sid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#152444"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#np-{sid})"/>
<g class="news-links" fill="none" stroke="#f7931a" stroke-opacity=".55" stroke-width="1.8" stroke-dasharray="6 8">
<path d="M320 180 L168 96"/><path d="M320 180 L492 108"/><path d="M320 180 L142 250"/><path d="M320 180 L508 262"/><path d="M320 180 L320 78"/><path d="M320 180 L326 292"/>
</g>
<g fill="#1c2b4d" stroke="#5b74a6" stroke-width="2">
<circle cx="168" cy="96" r="18"/><circle cx="492" cy="108" r="18"/><circle cx="142" cy="250" r="18"/>
<circle cx="508" cy="262" r="18"/><circle cx="320" cy="78" r="16"/><circle cx="326" cy="292" r="16"/>
</g>
<circle cx="320" cy="180" r="34" fill="#18243f" stroke="#f7931a" stroke-width="3"/>
<circle class="news-pulse" cx="320" cy="180" r="10" fill="#f7931a"/>
<g fill="#8fb0ff"><circle cx="168" cy="96" r="5"/><circle cx="492" cy="108" r="5"/><circle cx="142" cy="250" r="5"/><circle cx="508" cy="262" r="5"/></g>
</svg>'''


def _svg_policy(sid):
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="nl-{sid}" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1a2b4d"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#nl-{sid})"/>
<g fill="#18243f" stroke="#3a4d77" stroke-width="2">
<rect x="92" y="78" width="150" height="204" rx="10"/>
<rect x="246" y="58" width="150" height="224" rx="10"/>
<rect x="400" y="96" width="150" height="186" rx="10"/>
</g>
<g fill="#f7931a" fill-opacity=".85">
<rect x="116" y="112" width="102" height="8" rx="4"/><rect x="116" y="136" width="78" height="8" rx="4"/>
<rect x="270" y="96" width="102" height="8" rx="4"/><rect x="270" y="120" width="86" height="8" rx="4"/>
<rect x="424" y="130" width="102" height="8" rx="4"/>
</g>
<g fill="#5b74a6" fill-opacity=".55">
<rect x="116" y="168" width="102" height="6" rx="3"/><rect x="116" y="186" width="90" height="6" rx="3"/>
<rect x="270" y="152" width="102" height="6" rx="3"/><rect x="270" y="170" width="74" height="6" rx="3"/>
<rect x="424" y="162" width="96" height="6" rx="3"/><rect x="424" y="180" width="70" height="6" rx="3"/>
</g>
<circle class="news-pulse" cx="320" cy="292" r="7" fill="#f7931a"/>
</svg>'''


def _svg_energy(sid):
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="ne-{sid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#14233f"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#ne-{sid})"/>
<g fill="none" stroke="#2f446c" stroke-width="2">
<path d="M80 80h480M80 140h480M80 200h480M80 260h480"/>
<path d="M140 50v260M240 50v260M340 50v260M440 50v260M540 50v260"/>
</g>
<path class="news-wave" d="M80 200 C 140 200, 150 120, 210 120 S 280 250, 340 210 S 410 90, 470 140 S 540 230, 560 180" fill="none" stroke="#f7931a" stroke-width="3.5" stroke-linecap="round"/>
<g fill="#f7931a"><circle cx="210" cy="120" r="5"/><circle cx="340" cy="210" r="5"/><circle class="news-pulse" cx="470" cy="140" r="6"/></g>
</svg>'''


def _svg_hash(sid):
    cells = []
    for r in range(4):
        for c in range(8):
            x, y = 72 + c * 64, 68 + r * 58
            glow = (r + c) % 5 == 0
            fill = "#f7931a" if glow else "#1c2b4d"
            op = ".9" if glow else "1"
            cls = ' class="news-pulse"' if glow and r == 1 else ""
            cells.append(f'<rect{cls} x="{x}" y="{y}" width="48" height="42" rx="8" fill="{fill}" fill-opacity="{op}" stroke="#3a4d77"/>')
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="nh-{sid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#152444"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#nh-{sid})"/>
{"".join(cells)}
</svg>'''


def _svg_radar(sid):
    return f'''<svg class="news-svg" viewBox="0 0 640 360" role="img" aria-hidden="true" focusable="false">
<defs>
<linearGradient id="nr-{sid}" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#13203a"/><stop offset="1" stop-color="#0b1222"/></linearGradient>
</defs>
<rect width="640" height="360" fill="url(#nr-{sid})"/>
<g fill="none" stroke="#5b74a6" stroke-width="2" transform="translate(320 180)">
<circle r="128"/><circle r="92"/><circle r="56"/><circle r="22"/>
<path d="M0-128v256M-128 0h256" stroke-opacity=".45"/>
</g>
<path class="news-sweep" d="M320 180 L392 68 A128 128 0 0 1 438 118 Z" fill="#f7931a" fill-opacity=".5"/>
<circle class="news-pulse" cx="392" cy="92" r="7" fill="#f7931a"/>
</svg>'''


def _esc(s):
    return (str(s).replace("&", "&amp;").replace("<", "&lt;")
            .replace(">", "&gt;").replace('"', "&quot;"))
