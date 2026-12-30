#!/usr/bin/env python3
"""Build the Bitaxe Radar static site from data/latest.json + data/history.json. Stdlib only.

Run after the collector (the GitHub Actions workflow does: collect -> build_site.py -> deploy `site/`).

Outputs
  site/data.js                      data for the interactive home page tables/chart (app.js)
  site/index.html                   home page = templates/home.html + pre-rendered summary, canonical, OG, JSON-LD
  site/models/<id>/index.html       one pre-rendered page per tracked model
  site/compare/<a>-vs-<b>/          model-vs-model pages
  site/sellers/<id>/                one page per tracked seller
  site/shops/, site/shops/<slug>/   shop directory and per-shop info pages
  site/news/, site/news/<slug>/     mining news list and recap articles (data/news.json)
  site/where-to-buy-bitaxe/, site/in-stock/, site/deals/, site/how-we-track/, site/evals/, site/advertise/
  site/deals/daily/                 deal of the day archive (data/deals_history.json, written by `python3 -m deal_agent`)
  site/sitemap.xml, site/robots.txt, site/404.html

Every number on every page comes from the data files (nothing is invented); the hand-written text is
spec context, buying checklists and honest caveats. Pages that would be thin are marked noindex.
"""
import html as _html
import json
import os
import sys
import math
import re
from zoneinfo import ZoneInfo
from datetime import datetime, timedelta, timezone
from pathlib import Path

import catalog_ux as UX
import earnings as E
import glossary as GLOSS
import guide_kit as G
import model_unique
import news_pages as NEWS
import newsletter as NL
import newlows
import shop_info as SHOPS
import sitemap_lastmod
from deal_agent import render as DOTD   # deal of the day (AI agent output, checked; docs/DEAL_AGENT.md)

ROOT = Path(__file__).resolve().parent
SITE = ROOT / "site"
BASE = "https://bitaxeradar.com"
CONTACT = "contact@bitaxeradar.com"
METHODOLOGY_UPDATED = "2026-12-24"      # bump when the hand-written methodology text changes
NETWORK_EH_ILLUSTRATION = 1000          # EH/s, round number for the lottery illustration only (labelled as such on pages)
BLOCKS_PER_YEAR = 52560                 # 144 blocks/day * 365
ELEC_RATES = (0.10, 0.15, 0.25)         # $/kWh scenarios (assumptions, labelled as such)

latest = json.loads((ROOT / "data" / "latest.json").read_text())
history = json.loads((ROOT / "data" / "history.json").read_text())
latest = dict(latest, unscrapable=[u for u in latest["unscrapable"] if not u.get("internal")])

# ---------------------------------------------------------------------------------------------
# 1) data.js for the interactive home page (unchanged behaviour)
# ---------------------------------------------------------------------------------------------
_PUBLIC_SELLER_KEYS = ("name", "url", "currency")
_public_latest = {k: v for k, v in latest.items() if k not in ("unscrapable", "errors", "unmapped_products")}
_public_latest["sellers"] = {sid: {k: s[k] for k in _PUBLIC_SELLER_KEYS if k in s} for sid, s in latest["sellers"].items()}
payload = {"latest": _public_latest, "history": history}
(SITE / "data.js").write_text("window.RADAR = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")
print("wrote site/data.js:", len(latest["offers"]), "offers,", len(history), "history series")

# 1b) prices.db: the SQL price history as a real SQLite file, for the Ask chat's get_price_history tool.
# Built from the text copy in git (data/prices.sql, updated by collector/price_db.py). See docs/SQL.md.
import sqlite3 as _sqlite3
_dump = ROOT / "data" / "prices.sql"
_db_path = SITE / "prices.db"
if _dump.exists():
    _db_path.unlink(missing_ok=True)
    _con = _sqlite3.connect(_db_path)
    _con.executescript(_dump.read_text())
    _con.execute("VACUUM")
    _con.close()
    print("wrote site/prices.db:", _db_path.stat().st_size, "bytes")

# ---------------------------------------------------------------------------------------------
# 2) shared config parsed from app.js (single source of truth for affiliate params + signup Worker)
# ---------------------------------------------------------------------------------------------
_app = (SITE / "app.js").read_text()
AFFILIATE = dict(re.findall(r'(\w+)\s*:\s*"([^"]+)"', re.search(r"var AFFILIATE\s*=\s*\{(.*?)\};", _app, re.S).group(1)))
_aff_skip = re.search(r"var AFFILIATE_SKIP\s*=\s*\[(.*?)\];", _app, re.S)
AFFILIATE_SKIP = re.findall(r'"([^"]+)"', _aff_skip.group(1)) if _aff_skip else []
WORKER_URL = re.search(r'var WORKER_URL\s*=\s*"([^"]+)"', _app).group(1)
TURNSTILE_SITEKEY = re.search(r'var TURNSTILE_SITEKEY\s*=\s*"([^"]+)"', _app).group(1)
SIGNUP_ENABLED = re.search(r"var SIGNUP_ENABLED\s*=\s*(true|false)", _app).group(1) == "true"
_cfb = re.search(r'var CF_BEACON_TOKEN\s*=\s*"([^"]*)"', _app)
CF_BEACON_TOKEN = _cfb.group(1) if _cfb else ""     # Cloudflare Web Analytics site token (public); empty = no analytics tag
ANALYTICS = (f"<script defer src=\"https://static.cloudflareinsights.com/beacon.min.js\" data-cf-beacon='{{\"token\": \"{CF_BEACON_TOKEN}\"}}'></script>\n"
             if re.fullmatch(r"[0-9a-f]{32}", CF_BEACON_TOKEN or "") else "")
# Floating Ask chat bubble on every page (POST /ask Worker). Also powers the /ask/ page form via ask-api.js.
ASK_URL = WORKER_URL.rsplit("/", 1)[0] + "/ask"
CLICK_SCRIPT = '<script src="/clicks.js" defer></script>\n'
FEEDBACK_SCRIPT = '<script src="/feedback.js" defer></script>\n'
# Models-list $/TH appearance. A is the default. Rebuild with PRICE_TH_STYLE=B or C to preview the other two.
PRICE_TH_STYLE = (os.environ.get("PRICE_TH_STYLE") or "A").strip().upper()
if PRICE_TH_STYLE not in ("A", "B", "C"):
    PRICE_TH_STYLE = "A"
# Shop-page sortable headers. A is the default. Rebuild with SHOP_SORT_STYLE=B or C to preview the other two.
SHOP_SORT_STYLE = (os.environ.get("SHOP_SORT_STYLE") or "A").strip().upper()
if SHOP_SORT_STYLE not in ("A", "B", "C"):
    SHOP_SORT_STYLE = "A"
# Mining profit calculator look. A is the default. Rebuild with MINE_STYLE=B or C to preview the other two.
MINE_STYLE = (os.environ.get("MINE_STYLE") or "A").strip().upper()
if MINE_STYLE not in ("A", "B", "C"):
    MINE_STYLE = "A"
STOCK_SORT_RANK = {"in_stock": 0, "preorder": 1, "backorder": 2, "out_of_stock": 3, "unknown": 4}
# Apply a saved light theme before first paint so returning visitors never flash dark.
THEME_BOOT = ('<script>(function(){try{var t=localStorage.getItem("radar-theme");'
              'document.documentElement.setAttribute("data-theme",t==="light"?"light":"dark");}'
              'catch(e){document.documentElement.setAttribute("data-theme","dark");}})();</script>\n')
THEME_SCRIPT = '<script src="/theme.js" defer></script>\n'
THEME_TOGGLE = (
    '<button type="button" class="theme-toggle" aria-label="Switch to light mode" title="Switch to light mode" aria-pressed="false">'
    '<svg class="theme-ico theme-ico-sun" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
    '<circle cx="12" cy="12" r="4" fill="none" stroke="currentColor" stroke-width="1.8"/>'
    '<path d="M12 3v2.2M12 18.8V21M3 12h2.2M18.8 12H21M5.6 5.6l1.6 1.6M16.8 16.8l1.6 1.6M18.4 5.6l-1.6 1.6M7.2 16.8l-1.6 1.6" '
    'fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>'
    '<svg class="theme-ico theme-ico-moon" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
    '<path d="M15.2 3.4A8.6 8.6 0 1 0 20.6 14 6.8 6.8 0 0 1 15.2 3.4z" fill="none" stroke="currentColor" '
    'stroke-width="1.8" stroke-linejoin="round"/></svg>'
    '</button>'
)

# ---------------------------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------------------------
MODELS = latest["models"]
SELLERS = latest["sellers"]
OFFERS = latest["offers"]
FX = latest.get("fx") or {}
GEN = datetime.strptime(latest["generated_at"], "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)
STATUS = {"in_stock": "In stock", "out_of_stock": "Out of stock", "preorder": "Pre-order", "backorder": "Backorder", "unknown": "Unknown"}
_dotd_file, _dotd_hist = ROOT / "data" / "deal_of_the_day.json", ROOT / "data" / "deals_history.json"
DEAL = json.loads(_dotd_file.read_text()) if _dotd_file.exists() else None             # newest deal of the day (or None)
DEAL_HISTORY = json.loads(_dotd_hist.read_text()) if _dotd_hist.exists() else []       # every day's record, newest first
REAL_DEALS = DOTD.real_deals(DEAL_HISTORY)   # only real deal days are public; no-deal days stay in the data file only
NET, NET_OK = E.load_network(ROOT / "data" / "network.json")   # live mining inputs (mempool.space), cached; hidden if older than 48h
AVAIL = {"in_stock": "https://schema.org/InStock", "out_of_stock": "https://schema.org/OutOfStock",
         "preorder": "https://schema.org/PreOrder", "backorder": "https://schema.org/BackOrder"}


def esc(s):
    return _html.escape(str(s), quote=True)


def parse_t(iso):
    return datetime.strptime(iso, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=timezone.utc)


def money(v, cur="USD"):
    return {"USD": "$", "EUR": "€", "CAD": "CA$"}.get(cur, cur + " ") + f"{v:,.2f}"


ET = ZoneInfo("America/New_York")


def fmt_time(iso):
    """Shown in US Eastern, where most visitors are: 'Oct 23, 2026 8:44 AM ET'."""
    d = parse_t(iso).astimezone(ET)
    return f"{d:%b} {d.day}, {d.year} {d.hour % 12 or 12}:{d:%M} {'AM' if d.hour < 12 else 'PM'} ET"


def fmt_day(iso_or_dt):
    d = iso_or_dt if isinstance(iso_or_dt, datetime) else parse_t(iso_or_dt)
    return f"{d:%b} {d.day}"


def tag_time(iso):
    return f'<time datetime="{esc(iso)}">{esc(fmt_time(iso))}</time>'


def shorten(text, n):
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= n:
        return text
    cut = text[: n - 1].rsplit(" ", 1)[0].rstrip(",;:-– ")
    return cut + "…"


def jsonld_tag(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + "</script>"


def plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def sig2(x):
    """round to 2 significant figures, with thousands separators"""
    if x <= 0:
        return "0"
    d = 10 ** (int(math.floor(math.log10(x))) - 1)
    return f"{int(round(x / d) * d):,}"


def sname(sid):
    return (SELLERS.get(sid) or {}).get("name", sid)


def aff_param(sid):
    return AFFILIATE.get(sid)


def aff_url_key(url):
    """Normalize a shop URL for skip-list matching: drop query/fragment, trailing slash, and a trailing /aff/N."""
    base = (url or "").split("#", 1)[0].split("?", 1)[0].rstrip("/")
    return re.sub(r"/aff/\d+$", "", base)


AFFILIATE_SKIP_KEYS = {aff_url_key(u) for u in AFFILIATE_SKIP}


def skip_affiliate(url):
    """True when this shop URL must stay a plain link (see AFFILIATE_SKIP in site/app.js)."""
    return aff_url_key(url) in AFFILIATE_SKIP_KEYS


def is_affiliate_link(sid, url):
    """Shop has an affiliate code and this URL is not on the skip list."""
    return bool(aff_param(sid)) and not skip_affiliate(url)


def with_aff(url, code):
    """Add a shop's affiliate code to a URL. Codes ending in "/" are path style (Solo Satoshi: .../product/x/aff/8840/),
    appended to the path with exactly one slash, keeping any query string; anything else is a query param (?ref=...).
    URLs on AFFILIATE_SKIP stay unchanged."""
    if not code or skip_affiliate(url):
        return url
    if code.endswith("/"):
        base, sep, rest = url.partition("?")
        frag = ""
        if not sep:
            base, sep2, f = base.partition("#")
            frag = sep2 + f
        code = code.strip("/") + "/"
        if not base.rstrip("/").endswith("/" + code.rstrip("/")):
            base = base.rstrip("/") + "/" + code
        return base + (sep + rest if sep else "") + frag
    return url + ("&" if "?" in url else "?") + code


def offer_href(o):
    return with_aff(o["url"], aff_param(o["seller"]))


def click_attrs(sid, mid=None, url=None):
    """data-* on outbound shop links so clicks.js can count the click without changing the href."""
    aff = "1" if is_affiliate_link(sid, url) else "0"
    extra = f' data-model="{esc(mid)}"' if mid else ""
    return f' data-shop="{esc(sid)}"{extra} data-aff="{aff}"'


# Visible * on affiliate shop links, with a screen-reader name. Contrast is set in CSS:
# orange on dark/ghost buttons and text links, dark navy on the orange primary .btn.
AFF_MARK = ('<span class="aff" title="Affiliate link">'
            '<span aria-hidden="true">*</span><span class="sr">Affiliate link</span></span>')
AFF_NOTE = ('<p class="aff-note"><span class="aff" aria-hidden="true">*</span> '
            "Affiliate link — we may earn a small commission at no extra cost to you. Never affects rankings.</p>")


def aff_mark(aff):
    return f" {AFF_MARK}" if aff else ""


def aff_note_for(offers):
    """One quiet disclosure line, only when this list actually has an affiliate shop link."""
    rows = offers if isinstance(offers, (list, tuple)) else [offers]
    return AFF_NOTE if any(
        o and is_affiliate_link(o["seller"], o.get("url")) if isinstance(o, dict) else aff_param(o)
        for o in rows) else ""


def store_link(sid):
    """Link to a shop's home page, with its affiliate code when it has one (same logic as product links)."""
    s = SELLERS[sid]
    aff = is_affiliate_link(sid, s["url"])
    rel = "sponsored nofollow noopener" if aff else "nofollow noopener"
    href = offer_href(dict(seller=sid, url=s["url"]))
    return (f'<a href="{esc(href)}" rel="{rel}" target="_blank"{click_attrs(sid, url=s["url"])}>{esc(s["url"].replace("https://", "").rstrip("/"))}'
            f'{aff_mark(aff)}</a>')


def offer_link(o, text=None, cls="btn"):
    aff = is_affiliate_link(o["seller"], o["url"])
    rel = "sponsored nofollow noopener" if aff else "nofollow noopener"
    t = text or f"View at {sname(o['seller'])} ↗"
    return (f'<a class="{cls}" href="{esc(offer_href(o))}" target="_blank" rel="{rel}"{click_attrs(o["seller"], o.get("model"), o["url"])}>'
            f'{esc(t)}{aff_mark(aff)}</a>')


def buy_row(mid, o):
    """Card buttons once a miner is picked: the main button goes straight to the cheapest in-stock shop (same affiliate
    link, rel and new tab as every shop button), with "See all prices" on our miner page as the secondary link."""
    aff = is_affiliate_link(o["seller"], o["url"])
    rel = "sponsored nofollow noopener" if aff else "nofollow noopener"
    price = ("≈" if o["currency"] != "USD" else "") + chart_money(usd(o))
    label = f"View at {sname(o['seller'])}, {price} ↗"
    return (f'<div class="buyrow"><a class="btn buy" href="{esc(offer_href(o))}" target="_blank" rel="{rel}"{click_attrs(o["seller"], mid, o["url"])}>{esc(label)}{aff_mark(aff)}</a>'
            f'<div class="sub"><a href="/models/{mid}/">See all prices</a></div></div>')


def best_cta(st):
    """Above-the-fold 'go to the best deal' box: cheapest in-stock listing, plus the cheapest USD-priced one if different."""
    best, usd_best = st["best"], st["best_usd"]
    if not best:
        return ""
    picks = [("Cheapest in stock", best)]
    if usd_best and usd_best["id"] != best["id"]:
        picks.append(("Cheapest at a US shop", usd_best))
    items = "".join(
        f'<div><small>{esc(lbl)}</small><b>{money(o["price"], o["currency"])}</b>'
        + f'<p class="hint">at <strong>{esc(sname(o["seller"]))}</strong>'
        + (f' · ≈ {money(usd(o))}' if o["currency"] != "USD" and usd(o) is not None else "") + ' ' + badge(o["stock_status"]) + '</p>'
        + f'{offer_link(o, "Go to " + sname(o["seller"]) + " ↗")}</div>'
        for lbl, o in picks)
    return f'<div class="cta" role="region" aria-label="Best deal right now">{items}</div>'


def preorder_cta(st):
    """No stock anywhere, but someone takes pre-orders: show the cheapest pre-order, clearly labelled as not in stock."""
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    if not pre:
        return ""
    o = min(pre, key=usd)
    return (f'<div class="cta" role="region" aria-label="Pre-order"><div><small>{esc(STATUS[o["stock_status"]])} (not in stock yet)</small><b>{money(o["price"], o["currency"])}</b>'
            f'<p class="hint">at <strong>{esc(sname(o["seller"]))}</strong> {badge(o["stock_status"])}</p>'
            f'{offer_link(o, "Go to " + sname(o["seller"]) + " ↗")}</div></div>')


SPONSOR_SLOT = ('<aside class="sponsor" aria-label="Sponsor spot"><small>Sponsor</small> '
                '<span>Sell miners or accessories? Featured shop spots from $49/month. '
                '<a href="/advertise/">Your shop could be featured here</a>.</span></aside>')


def badge(status):
    label = "Sold out" if status == "out_of_stock" else STATUS.get(status, status)
    return f'<span class="badge b-{esc(status)}">{esc(label)}</span>'


# ---------------------------------------------------------------------------------------------
# model & seller metadata (hand-written; numbers are computed, not typed)
# ---------------------------------------------------------------------------------------------
SHORT = {"bitaxe-supra": "Bitaxe Supra", "bitaxe-ultra": "Bitaxe Ultra", "bitaxe-gamma": "Bitaxe Gamma",
         "bitaxe-gamma-duo": "Bitaxe Gamma Duo", "bitaxe-gt-801": "Bitaxe GT 801", "nerdaxe-gamma": "Nerdaxe Gamma",
         "nerdaxe-gaia": "Nerdaxe Gaia", "nerdqaxe-pp": "NerdQaxe++",
         "avalon-nano-3s": "Avalon Nano 3S", "avalon-mini-3": "Avalon Mini 3", "avalon-q": "Avalon Q", "heatbit-trio": "Heatbit Trio",
         "heatbit-maxi": "Heatbit Maxi", "heatbit-canvas": "Heatbit Canvas", "braiins-bmm-101": "Braiins Mini Miner", "hammer-bc04": "Hammer BC04",
         "bitaxe-gamma-hex": "Bitaxe Gamma Hex", "bitaxe-naja-duo": "Bitaxe Naja Duo", "nerdoctaxe": "NerdOCTaxe Gamma", "bitforge-nano": "BitForge Nano",
         "heatbit-bitair": "Heatbit Bitair", "futurebit-apollo-iii": "FutureBit Apollo III", "hammer-thor-p2": "Hammer Thor P2", "hammer-bc08": "Hammer BC08",
         "gekko-kbox-22": "GekkoScience KBox 22", "dcentral-stealthminer": "D-Central StealthMiner", "bitcube": "Bitcube", "heatbit-bitwater": "Heatbit Bitwater", "nmqaxe-nexus": "NMQAxe++ Nexus", "nerdqx": "NerdQX", "bitaxe-702": "Bitaxe 702", "supra-hex-701": "Supra Hex 701", "nerdaxe-gaia-copper-pro": "Gaia Copper Pro", "gekko-kbeast-50": "GekkoScience KBeast 50", "bitaxe-touch": "Bitaxe Touch", "hammer-thor-x1": "Hammer Thor X1", "hammer-bc01": "Hammer BC01", "gekko-terminus-a2x": "GekkoScience Terminus A2X"}
NOINDEX_MODELS = {"bitaxe-supra", "bitaxe-ultra"}   # older generations: pages exist for completeness but stay out of the index/sitemap

MODEL_COPY = {
    "bitaxe-gamma": dict(
        intro="The Bitaxe Gamma is a single-chip open-source home miner built around the BM1370 ASIC. Sellers state roughly 1.1–1.5 TH/s depending on clock settings, cooling and power supply, at about 15–18 W. The name covers the 601 and 602 board revisions; boards with two chips are sold separately as the Gamma Duo and the GT 801, and we track those on their own pages.",
        who="Someone who wants a low-cost first ASIC to learn on or to run quietly on a desk, and who understands the payoff is a lottery ticket, not income.",
        check=["Power supply: some listings include one and some do not, and the plug type depends on the region option you pick (Solo Satoshi lists a North America option).",
               "Revision and extras: 601 vs 602, and whether a stand or fan is part of the price.",
               "Status: Pre-order and Backorder mean it is not in stock yet, even if the page has an Add to cart button."]),
    "bitaxe-gamma-duo": dict(
        intro="The Gamma Duo (model 650) puts two BM1370 chips into the same footprint as the single-chip Gamma. Sellers state about 1.6 TH/s at roughly 26 W, so it adds hashrate without moving to a larger case. It is a different board from the GT 801, which also has two BM1370 chips but is tuned for higher output.",
        who="Gamma owners who want more hashrate in the same small footprint and are fine paying for it.",
        check=["Confirm the listing is the 650 Duo, not a Gamma or GT with a similar name.",
               "Power supply: a two-chip board draws more than a Gamma, so check the supplied adapter's rating.",
               "Stand and fan options differ by seller and change the price."]),
    "bitaxe-gt-801": dict(
        intro="The Bitaxe GT (also sold as Gamma Turbo, model 801) is a two-chip BM1370 board. Sellers state 2.0–2.4 TH/s at about 43 W, which makes it the fastest of the Bitaxe-branded boards we track but also one of the hungrier ones. Because it runs hotter than a single-chip Gamma, the cooling that comes with it matters.",
        who="People who want the most hashrate from a Bitaxe-style open-source board and are comfortable with higher power draw and heat.",
        check=["Whether a power supply is included: Bitcoin Merch's listing doesn't say, so check before ordering.",
               "Cooling: look for the fan and heatsink setup the seller ships.",
               "Seller-quoted hashrate ranges are optimistic ranges, not guarantees."]),
    "nerdaxe-gamma": dict(
        intro="The Nerdaxe Gamma is a Gamma-class board (one BM1370 chip) with a color display, from the Nerdaxe line rather than the Bitaxe line. Sellers state the same ballpark hashrate and power as the Bitaxe Gamma, about 1.2 TH/s at 18 W, so the question is mainly whether the display and enclosure are worth the price difference.",
        who="Buyers who like the Gamma's numbers but want a built-in screen to see status at a glance.",
        check=["Compare against the Bitaxe Gamma's price: the silicon is the same class, so you are paying for display and case.",
               "Region variant: Power Mining lists a US version; Bitaxe.de prices include VAT.",
               "Stock changes quickly, so check the stock badge before planning around it."]),
    "nerdaxe-gaia": dict(
        intro="The Nerdaxe Gaia uses a newer BM1373 chip. Sellers state 2.4–2.6 TH/s at about 25 W, which is the best hashrate-per-watt of the miners we track on paper. It is also one of the pricier small miners, and as a newer design it has fewer long-term user reports than the Gamma family.",
        who="Buyers who care most about efficiency and are willing to pay a premium for a newer chip.",
        check=["Efficiency figures are seller-stated; treat them as targets rather than measurements.",
               "Pre-order listings may ship weeks later: read the shipping note on the seller's page.",
               "Prices can differ a lot between sellers, so compare what each listing includes."]),
    "nerdqaxe-pp": dict(
        intro="The NerdQaxe++ combines four BM1370 chips on one board. The standard version is stated at about 4.8 TH/s and 80 W; some sellers also list newer revisions (Rev 6.1 at roughly 6 TH/s and about 100 W, and Rev 7) that are not the same product at the same price. It is the highest-hashrate miner on this site, and it is closer to a small space heater than the single-chip boards.",
        who="Hobbyists who want the most hashrate from a compact open-source miner and have somewhere to put the heat and fan noise.",
        check=["Revision: 4.8 TH/s standard, Rev 6.1 and Rev 7 are different configurations, so read each listing's details before comparing prices.",
               "Fan and stand options change the price (Solo Satoshi lists them as separate choices).",
               "Power: at around 80 W or more it needs a proper supply rated for it."]),
    "bitaxe-supra": dict(
        intro="The Bitaxe Supra uses the older BM1368 chip at about 0.6–0.7 TH/s and 15 W. It has largely been superseded by the Gamma, which our data shows is available for similar money, so this page exists mostly for people who find an old listing and want to know what it is.",
        who="Mostly people who already own one. A new buyer will usually get more hashrate per dollar from a Gamma.",
        check=["Compare against a current Gamma listing before buying an older board.",
               "Make sure a power supply is included."]),
    "bitaxe-ultra": dict(
        intro="The Bitaxe Ultra uses the older BM1366 chip at about 0.4–0.5 TH/s and 12 W. It is slower than the current Gamma at a similar price, so this page is for reference.",
        who="Collectors and people who already own one.",
        check=["Compare against a current Gamma listing before buying an older board.",
               "Make sure a power supply is included."]),
}

HOME_COPY = {
    "avalon-nano-3s": dict(
        intro="The Avalon Nano 3S is Canaan's small desk miner. Sellers state about 6 TH/s at up to 140 W, roughly five times a Bitaxe Gamma's hashrate, in a finished case with an included power adapter and Wi-Fi. At 140 W it gives off about as much warmth as a small personal heater, so it doubles as a desk or foot warmer.",
        who="Someone who wants more hashrate than a Bitaxe in a finished, quiet box, for a desk, office or bedroom.",
        check=["Color: black and white are usually the same price.",
               "Solo or pool: it can do either. Pick in its settings (see our solo vs pool guide).",
               "Prices are before shipping and sales tax."]),
    "avalon-mini-3": dict(
        intro="The Avalon Mini 3 is a heater miner shaped like a baseboard heater. Sellers state 37.5 TH/s at up to 800 W, so it heats a room like a mid-size electric heater while it mines. Sellers list app control and several modes (for example a quieter night mode and an extra-heat mode).",
        who="Someone who already heats a room with electricity in winter and would rather that heat also mine Bitcoin.",
        check=["At about 800 W it runs on a normal household outlet, but don't share that circuit with other big heaters.",
               "Noise depends on the mode: sellers list roughly 33 to 55 dB.",
               "D-Central prices it in Canadian dollars and ships from Canada, so US import costs may apply. Our dollar figure is an estimate."]),
    "avalon-q": dict(
        intro="The Avalon Q is Canaan's big home miner, a tower that sellers state at 90 TH/s and about 1,674 W. That's as much heat as a full-size space heater on high, so it suits a large room, garage or basement in winter.",
        who="Someone who wants the most hashrate from a plug-in home unit and has a room that can use about 1.7 kW of heat.",
        check=["Power: about 1,674 W is close to the limit of a standard 15 A, 120 V household circuit. Check the maker's circuit guidance, use a lower power mode, or run it on a dedicated circuit.",
               "Its plug option should match your country (Altair lists a USA plug).",
               "Mine in a pool if you want small, steady payouts rather than a lottery ticket."]),
    "heatbit-trio": dict(
        intro="The Heatbit Trio is a space heater, an air purifier and a Bitcoin miner in one tall cylinder. Heatbit states 10 TH/s from 400 W of mining heat, plus another 1,100 W of ordinary electric heating for 1,500 W in total. That means only part of its heat comes from mining.",
        who="Someone who wants a room heater and air purifier anyway and likes the idea of it earning a few sats.",
        check=["It's a pre-order right now. Heatbit says this season's stock is sold out, so read the ship timing on its page.",
               "HEPA filters are a running cost. Heatbit sells replacement filters separately.",
               "Pick the US / 120 V version."]),
    "heatbit-maxi": dict(
        intro="The Heatbit Maxi is Heatbit's larger heater miner. Heatbit states 39 TH/s with 1,500 W of mining heat, so all of its heat comes from mining, plus air purification. A Maxi Pro version is listed at 60 TH/s for more money.",
        who="Someone heating a bigger room who wants the heat itself to do the mining.",
        check=["It's a pre-order right now. Heatbit says this season's stock is sold out, so read the ship timing on its page.",
               "1,500 W is the most a standard 15 A, 120 V outlet should power continuously, so give it its own circuit.",
               "Maxi and Maxi Pro look the same but differ in hashrate and price. We track the Maxi."]),
    "heatbit-canvas": dict(
        intro="The Heatbit Canvas is a flat heater miner you hang on a wall or stand up, with art on the front. Heatbit states 10 TH/s at 300 W, about 1,020 BTU of heat, for a room of up to about 150 sq ft.",
        who="Someone who wants a little warmth in a small room and a miner that looks like decor.",
        check=["It's a pre-order right now. Heatbit says this season's stock is sold out, so read the ship timing on its page.",
               "At 300 W it adds heat but won't heat a large room on its own.",
               "Color and artwork options can change the price."]),
    "braiins-bmm-101": dict(
        intro="The Braiins Mini Miner (BMM 101) is a desk lottery miner from Braiins, the company behind the Braiins Pool. Braiins states about 1 TH/s at 35–40 W, in a metal case with a touchscreen. That's a similar class to a Bitaxe Gamma, in a more finished box.",
        who="Someone who wants a solo lottery miner that looks good on a desk and doesn't need tinkering.",
        check=["It's sold direct by Braiins on its own store.",
               "At about 1 TH/s, solo mining is a long-shot lottery, and pool payouts are tiny.",
               "Prices are before shipping and sales tax."]),
    "hammer-bc04": dict(
        intro="The Hammer Miner BC04 is a compact desk miner that sellers state at 6 TH/s and 96 W, in the same hashrate class as the Avalon Nano 3S but at a lower stated power draw.",
        who="Someone comparing small 6 TH/s desk miners on price and power use.",
        check=["Compare it with the Avalon Nano 3S: same stated hashrate, different power, noise and price.",
               "Check what power supply comes in the box.",
               "Prices are before shipping and sales tax."]),
}
MODEL_COPY.update(HOME_COPY)

NEW_COPY = {   # added 2026-10-21 (docs/MINER_CATALOG.md). Stock settings only; overclock figures are named as such.
    "bitaxe-gamma-hex": dict(
        intro="The Bitaxe Gamma Hex (model 1300) puts six BM1370 chips on one Bitaxe board and comes with an all-in-one liquid cooler. Solo Satoshi states about 8.4 TH/s at 140 W at stock settings. Bitcoin Merch's listing states 10.5 TH/s at the same 140 W; we use the lower figure.",
        who="Bitaxe fans who want the most hashrate from a single open-source board and don't mind a cooler and radiator on the desk.",
        check=["Hashrate claims differ by seller (8.4 vs 10.5 TH/s at 140 W). Higher numbers need overclocking.",
               "Power supply: pick the North America option where offered, or check one is included.",
               "It has RGB lighting on the cooler; Solo Satoshi notes it can't be switched off."]),
    "bitaxe-naja-duo": dict(
        intro="The Bitaxe Naja Duo (model 1201) uses two of Bitmain's newer BM1373 chips. Sellers state about 4.4 TH/s at roughly 42 W at stock, about the power of a GT 801 for twice the hashrate. Listings that say 8 TH/s are quoting an overclock at about 92 W.",
        who="Bitaxe owners who want a big efficiency jump in a small, quiet board.",
        check=["8 TH/s is an overclock, not the stock figure.",
               "Some listings are pre-orders with multi-week shipping. Check the badge.",
               "Power supply: pick the North America option where offered."]),
    "nerdoctaxe": dict(
        intro="The NerdOCTaxe Gamma is the biggest open-source board in the Nerd family: eight BM1370 chips on one board. Sellers state 9.6 TH/s as the standard setting at about 160 W (D-Central measured nearer 208 W at the wall). 12 TH/s is an overclock.",
        who="Hobbyists who want about ten Bitaxe Gammas' worth of hashrate in one open-source box.",
        check=["12 TH/s listings are overclocked; the standard setting is about 9.6 TH/s.",
               "It needs a 12 V supply rated for about 216-240 W. Check one is included.",
               "Hydro versions are a different product and are not tracked here."]),
    "bitforge-nano": dict(
        intro="The BitForge Nano is a compact two-chip (BM1370) miner in a fully enclosed case. Sellers state 2.6 TH/s at the factory default and about 15 J/TH, so roughly 40 W. Bitcoin Merch lists it at about 29 dB.",
        who="Someone who wants a GT-class lottery miner in a closed, quiet case rather than a bare board.",
        check=["The Ghost Edition is a different listing at a different price and is not tracked here.",
               "Power supply included per the listings.",
               "Prices are before shipping and sales tax."]),
    "heatbit-bitair": dict(
        intro="The Heatbit Bitair is a tabletop HEPA air purifier with a small Bitcoin miner inside. Heatbit states 1.2 TH/s and 25 W in total at max (17 W for the mining chip), USB-C powered, for rooms up to about 200 sq ft.",
        who="Someone who wants an air purifier anyway and likes the idea of it taking a tiny solo-mining shot.",
        check=["At 1.2 TH/s it's a solo lottery ticket. Pool payouts would be tiny.",
               "Replacement filters are a running cost.",
               "Some shops list it as a pre-order. Check the badge."]),
    "futurebit-apollo-iii": dict(
        intro="The FutureBit Apollo III is a 6-inch cube home miner designed and assembled in the USA, with a built-in power supply. FutureBit states about 10-12 TH/s in Eco mode at around 15 W per TH/s (so about 180 W), and about 16-18 TH/s in Turbo mode with more power and noise. A Full Node version adds a Bitcoin node.",
        who="Someone who wants a polished, quiet US-made miner for a room or office, with the option of running a node.",
        check=["It ships in several weeks; the shop says so in the listing.",
               "We track the miner-only Standard version. The Full Node version costs more.",
               "Turbo mode adds hashrate but also heat and noise."]),
    "hammer-thor-p2": dict(
        intro="The Hammer Thor P2 is a desk miner with two BM1373 chips. Sellers state about 10 TH/s at roughly 155-166 W and about 38-40 dB.",
        who="Someone who wants about 10 TH/s on a desk without a heater-sized power draw.",
        check=["Pick the US power supply option.",
               "One shop lists multi-week shipping. Check the badge.",
               "The Thor X1 is a different, smaller model."]),
    "hammer-bc08": dict(
        intro="The Hammer BC08 is a desktop miner with eight BM1370 chips and a 5-inch touchscreen. Altair states 12 TH/s at 210 W max and about 38 dB, with a power supply in the box.",
        who="Someone who wants about 12 TH/s with a screen on a desk, quietly.",
        check=["We track the air-cooled version only. The Hydro version is a different product.",
               "At 210 W it gives off about as much heat as a small heater.",
               "Prices are before shipping and sales tax."]),
    "gekko-kbox-22": dict(
        intro="The GekkoScience KBox 22 is an all-in-one miner sold as a miner and small heater, assembled in the USA. Sellers state up to 22 TH/s at about 322-330 W in its high mode, with low (11 TH/s, ~178 W) and medium (17 TH/s, ~242 W) modes and about 38-47 dB.",
        who="Someone who wants a quiet, plug-in miner that also warms a small room.",
        check=["Hashrate and noise depend on the power mode you pick.",
               "One shop sells it as a pre-order with weeks of shipping. Check the badge.",
               "At ~330 W it adds heat but won't heat a large room on its own."]),
    "dcentral-stealthminer": dict(
        intro="The StealthMiner from D-Central is a recycled Antminer S19-class hashboard rebuilt to run on a normal 120 V outlet, with quiet Noctua fans. D-Central states 26 TH/s at 860 W for the base S19 Edition (S19j Pro and S19k Pro editions state 32-38 TH/s at 900-930 W), under 60 dB, for about 150-200 sq ft.",
        who="Someone heating a room in winter who wants an industrial-class hashboard tamed for a home outlet.",
        check=["It's refurbished, recycled hardware with a 90-day warranty.",
               "Price is in Canadian dollars and ships from Canada, so US import costs may apply.",
               "D-Central recommends a dedicated 15 A circuit."]),
    "bitcube": dict(
        intro="The Bitcube is Power Mining's own small home miner: a 74 mm cube with a 2.73-inch touchscreen, built on Canaan's Avalon A3197 chip. Power Mining states up to 777 GH/s in Turbo mode and 550 GH/s in Quiet mode, at about 20–25 W from the wall over USB-C. It's open source, runs on Wi-Fi, and can solo or pool mine.",
        who="Someone who wants a cute, quiet solo lottery miner for a desk or shelf, with nothing to build.",
        check=["It's a pre-order. Power Mining says it will deliver by Christmas.",
               "Each order includes a free 777 GH/s of hosted solo hashrate from the order date until your Bitcube arrives.",
               "The price shown is what US buyers pay, in euros with no VAT. EU buyers pay 21% VAT on top. Shipping and any import fees are extra."]),
    "heatbit-bitwater": dict(
        intro="The Heatbit Bitwater is a water heater element with a Bitcoin miner built in. It screws into the lower element port of a regular electric tank water heater and heats your water with mining chips instead of a resistance wire. Heatbit states 20 BM1370 chips, up to 34 TH/s and up to 600 W, from 12 J/TH. The water cools the chips, so there are no fans.",
        who="A homeowner with an electric tank water heater who pays for hot water anyway and wants that heat to mine Bitcoin, with no noise and no box in the room.",
        check=["It's a pre-order (Genesis batch at $899). Heatbit says later batches cost up to $1,299 and it ships Q1 2027 to the US and Canada.",
               "It only fits standard electric tank heaters (30 to 80 gallons, 1-inch NPSM element port). Not gas or heat-pump water heaters.",
               "It replaces the lower element; the upper element and thermostat stay. Heatbit says install takes 30 to 45 minutes, and the controller plugs into a normal outlet.",
               "It only mines while your tank needs heat, so real hashrate depends on how much hot water you use.",
               "Mines solo to your own address by default, or to any pool. 1-year warranty."]),
    "nmqaxe-nexus": dict(
        intro="The NMQAxe++ Nexus is a desk miner from NMMiner with two Bitmain BM1373 chips, a color screen and a big tower cooler. NMMiner states three modes: Eco about 6 TH/s at about 63 W, Normal about 8.5 TH/s at about 110 W, and Turbo about 11 TH/s at about 172 W. We use the Normal figures here.",
        who="Someone who wants a step up from a Bitaxe or NerdQaxe++ for solo mining, or a small, steady pool miner, on a normal desk outlet.",
        check=["It's sold direct by NMMiner. Its store page says it's available now and ships within 24 hours.",
               "Its listing says it runs on a 12 V / 15 A adapter (180 W max), and you pick the plug type (US, EU, UK or AUS) at checkout.",
               "The shop's pages don't say where orders ship from, and we couldn't find a warranty stated. Ask the shop before you buy.",
               "Turbo mode means more heat and fan noise. The listing doesn't state a noise level."]),
    "nerdqx": dict(
        intro="The NerdQX is a four-chip open-source style board (four Bitmain BM1370 chips) that runs AxeOS, the same web dashboard as a Bitaxe. Bitcoin Merch states up to 8.1 TH/s at about 138 W, with three fans.",
        who="Someone who wants NerdQaxe++-class hashrate or more in one box for solo mining, and is happy to buy from one US shop.",
        check=["Right now only Bitcoin Merch sells it among the shops we track, and its listing says it ships in 2-3 weeks.",
               "The listing doesn't name who makes the board, so ask the shop about warranty before you buy.",
               "The power supply is included, per the listing title.",
               "Compare the price per TH/s with the NerdQaxe++ and the Naja Duo before you buy."]),
    "bitaxe-702": dict(
        intro="The Bitaxe 702 (also sold as the Supra Hex 702) puts six Bitmain BM1368 chips on one Bitaxe board. Bitaxe.de states about 4.2 TH/s at about 90 W, around 21.4 J/TH, and it runs AxeOS like every Bitaxe. The BM1368 is the chip generation before the Gamma's BM1370, so you get a lot of hashrate for the price but pay more for power per TH.",
        who="Someone who wants roughly NerdQaxe++ hashrate for less money up front and has cheap electricity, or wants the heat in winter.",
        check=["It uses about 90 W around the clock, roughly 65 kWh a month, so check the yearly power cost on this page at your own rate.",
               "It needs a 12 V / 10 A power supply. Check whether the listing includes one.",
               "Compare it with the NerdQaxe++ (newer chips, about 4.8 TH/s at about 80 W) before you buy.",
               "The Supra Hex 701 is a different board (same 4.2 TH/s, about 75 W) and has its own page.",
               "Stock comes and goes, so check the stock badge first."]),
    "supra-hex-701": dict(
        intro="The Supra Hex 701 is a six-chip BM1368 board sold by Project Hash. The shop states about 4.2 TH/s at about 75 W, around 17.9 J/TH. It is revision 701 of the Supra Hex design, not the Bitaxe 702 (which sellers state at about 90 W). It runs on 12 V through screw terminals and uses 80 mm fans.",
        who="Someone who wants about 4.2 TH/s from a six-chip BM1368 board and is comparing the 701 against the Bitaxe 702 and the NerdQaxe++.",
        check=["This is the Supra Hex 701, not the Bitaxe 702. The 702 is a different board with a higher stated wattage.",
               "It needs a 12 V supply of 100 W or more, wired to screw terminals. Check whether a supply is included.",
               "Compare the price per TH/s with the Bitaxe 702 and the NerdQaxe++ before you buy.",
               "The hashrate and power figures are the seller's, not our measurements."]),
    "nerdaxe-gaia-copper-pro": dict(
        intro="The Nerdaxe Gaia Copper Pro is the Nerdaxe Gaia board (one Bitmain BM1373 chip) with a big Thermalright AXP60 copper cooler fitted at the factory. Bitaxe.de states about 3 TH/s at about 33 W, around 11 J/TH, up from about 2.6 TH/s on the regular Gaia. It has the same 1.9-inch color screen and runs NerdOS, the Nerdaxe version of the open AxeOS firmware.",
        who="Someone who wants the most hashrate from a single-chip desk miner without overclocking it themselves.",
        check=["It's a pre-order: the shop says shipping starts on November 7, 2026, in order of purchase.",
               "A 12 V / 6 A power supply and a stand are included, per the listing.",
               "Compare it with the regular Nerdaxe Gaia: the Copper Pro trades a little efficiency for about 15% more hashrate.",
               "The hashrate and power figures are the seller's, not our measurements."]),
    "gekko-kbeast-50": dict(
        intro="The GekkoScience KBeast 50 is a plug-and-mine room heater miner built on GekkoScience's KBox platform, with an integrated 800 W power supply. Bitcoin Merch states up to 50 TH/s at 800 W at the wall, with efficiency down to about 13 J/TH when tuned, and High/Medium/Low presets you can edit.",
        who="Someone heating a room this winter who wants roughly Avalon Mini 3 / Heatbit Maxi class hashrate in one enclosed box, and is fine waiting for the shop's ship date.",
        check=["Bitcoin Merch's listing says it ships in December 2026, so check the stock badge before you pay.",
               "Right now only Bitcoin Merch sells it among the shops we track.",
               "The 800 W PSU is built in (120 V or 240 V). No external power supply to buy.",
               "At 800 W it heats like a small space heater. Use a dedicated outlet; don't share a power strip with other big loads.",
               "Hashrate and heat depend on the power mode you pick. The figures above are the seller's, not our measurements."]),
    "bitaxe-touch": dict(
        intro="The Bitaxe Touch is an ACS-built Bitaxe-class desk miner with a 4.3″ touchscreen that shows a clock and live mining stats. Bitcoin Merch states about 1 TH/s (950 GH/s–1 TH/s) at 17 W on a single BM1370, made in Texas, USA. It runs on 5 V through USB-C or a 5.5×2.1 mm barrel jack, with 2.4 GHz Wi-Fi.",
        who="Someone who wants a polished plug-and-play Bitaxe-class desk piece and will pay for the built-in screen, not just the cheapest board.",
        check=["Among the shops we track, only Bitcoin Merch sells this exact 1 TH/s ACS unit. Pick the BM1370 1 TH/s ASIC option (not the cheaper BM1368 700 GH/s option on the same page).",
               "Solo Satoshi sells a different product under a similar name (Turbo Touch on a GT 801 dual-chip board). We do not mix those listings.",
               "It needs a 5 V power supply (USB-C or barrel). Check whether the listing includes one.",
               "Wi-Fi is 2.4 GHz only.",
               "The hashrate and power figures above are the seller's, not our measurements."]),
    "hammer-thor-x1": dict(
        intro="The Hammer Miner Thor X1 is a compact desk miner with one Bitmain BM1373 chip and a small status screen. Bitcoin Merch states about 3.2 TH/s at 35 W (about 11 J/TH) over USB-C. Altair's power modes list about 2.7 TH/s at 34 W in normal mode and about 3.2 TH/s at 46 W when overclocked. Wi-Fi is 2.4 GHz.",
        who="Someone who wants a small BM1373 desk miner for solo lottery mining, with a USB-C power supply in the box, without stepping up to the bigger Thor P2.",
        check=["Two shops we track sell it: Altair is usually cheaper and says in stock with next-business-day shipping; Bitcoin Merch is higher and its listing says it ships as soon as 4 weeks — check the stock badge.",
               "Altair's listing includes a 65 W USB-C PSU plus a US cord. Bitcoin Merch's title also says a power supply is included.",
               "The Thor P2 is a different, larger dual-chip model. We do not mix those listings.",
               "Do not buy Altair's separate Thor X1 replacement PSU page by mistake — that is only a spare adapter.",
               "The hashrate and power figures above are the sellers', not our measurements."]),
    "hammer-bc01": dict(
        intro="The Hammer Miner BC01 is an entry-level desk miner with a small status screen and forced-air cooling. Sellers state about 1.2 TH/s at 22 W in Normal mode (about 16 J/TH, about 46 dB) over USB-C, and about 1.5 TH/s at 31 W when overclocked (about 49 dB). Wi-Fi is 2.4 GHz. Listings that market 1.5 TH/s are quoting the overclock.",
        who="Someone who wants a cheap, quiet USB-C Hammer desk miner for a solo lottery shot, without stepping up to the BC04 or Thor X1.",
        check=["Two shops we track sell it: Altair lists it at $109 in stock with a USB-C PSU in the box; Bitcoin Merch lists it at $114.99 with a power supply included.",
               "Use the Normal 1.2 TH/s at 22 W figures for power planning. 1.5 TH/s is the overclock.",
               "The Thor X1, BC04, and BC08 are different Hammer models. We do not mix those listings.",
               "Do not buy a replacement PSU page by mistake — that is only a spare adapter.",
               "The hashrate and power figures above are the sellers', not our measurements."]),
    "gekko-terminus-a2x": dict(
        intro="The GekkoScience Terminus A2X is a compact desk/pod Bitcoin miner with an integrated Linux controller. Bitcoin Merch states about 7.2 TH/s at roughly 110 W at stock settings, and up to about 8 TH/s at 130 W when overclocked. A 24 V 6 A power brick is included. Built-in Wi-Fi and a web UI handle setup; GekkoScience designs and builds it in Missouri, USA. Sellers do not name a single ASIC chip on the pages we checked.",
        who="Someone who wants a mid-size desk pod around 7 TH/s for solo lottery mining, with the power supply in the box, without stepping up to a heater-class KBox or KBeast.",
        check=["Two shops we track sell it: Altair lists it at $399 in stock; Bitcoin Merch lists it at $499.99 and says it ships as soon as 6 weeks — check the stock badge.",
               "Use the stock 7.2 TH/s at 110 W figures for power planning. 8 TH/s at 130 W is the overclock.",
               "The KBox 22 and KBeast 50 are different GekkoScience models. We do not mix those listings.",
               "A 24 V 6 A power brick is included. Do not buy a spare brick page by mistake.",
               "The hashrate and power figures above are the sellers', not our measurements."]),
}
MODEL_COPY.update(NEW_COPY)

COMPARE_PAIRS = [("bitaxe-gamma", "nerdqaxe-pp"), ("bitaxe-gamma", "bitaxe-gt-801"), ("bitaxe-gamma", "nerdaxe-gamma"),
                 ("bitaxe-gamma", "bitaxe-supra"), ("nerdqaxe-pp", "nerdaxe-gaia"),
                 ("bitaxe-gamma", "nerdaxe-gaia"), ("nerdqaxe-pp", "avalon-nano-3s"), ("bitaxe-gamma-hex", "nerdoctaxe"),
                 ("avalon-nano-3s", "hammer-bc04"), ("bitforge-nano", "bitaxe-gt-801")]
COMPARE_COPY = {
    ("bitaxe-gamma", "nerdqaxe-pp"): dict(
        angle="One chip versus four: the Gamma is the small, quiet, cheap option; the NerdQaxe++ buys roughly four times the hashrate for a much larger power bill and a louder, hotter box.",
        a_for="you want the lowest entry cost, a quiet desk setup and minimal heat.",
        b_for="you want the most hashrate in a compact open-source miner and can handle ~80 W of heat and fan noise."),
    ("bitaxe-gamma", "bitaxe-gt-801"): dict(
        angle="Both use BM1370 silicon, but the GT 801 has two chips and is driven harder, so it trades power draw and heat for roughly double the hashrate.",
        a_for="you want the cheapest and coolest-running option.",
        b_for="you want about twice the hashrate and accept about 2.4× the power draw."),
    ("bitaxe-gamma", "nerdaxe-gamma"): dict(
        angle="Same chip class and the same stated hashrate and power, so the comparison is really about price, display and enclosure.",
        a_for="you only care about hashrate per dollar.",
        b_for="you want the color display and are fine paying the difference."),
    ("bitaxe-gamma", "bitaxe-supra"): dict(
        angle="The Supra is the older generation (BM1368). The Gamma uses a newer chip and states nearly double the hashrate at similar wattage, so the interesting question is whether any Supra listing is cheap enough to matter.",
        a_for="you are buying new and want the better efficiency.",
        b_for="you already own a Supra or found one at a clearly lower price."),
    ("nerdqaxe-pp", "nerdaxe-gaia"): dict(
        angle="Both are premium small miners, but they get there differently: the NerdQaxe++ uses four BM1370 chips, while the Gaia uses one newer BM1373 chip and states a much lower power draw along with a lower hashrate.",
        a_for="you want the highest hashrate and do not mind the power draw.",
        b_for="you care more about hashrate per watt and want a quieter, cooler device."),
    ("bitaxe-gamma", "nerdaxe-gaia"): dict(
        angle="Old favorite versus the new chip: the Gaia runs one newer BM1373 chip and states about twice the Gamma's hashrate for only a few more watts, but it costs more and is still a pre-order at some shops.",
        a_for="you want the cheapest way in, shipped today.",
        b_for="you want the most hashrate per watt from a single-chip desk miner and can wait for a pre-order or pay more for stock."),
    ("nerdqaxe-pp", "avalon-nano-3s"): dict(
        angle="Two ways to get roughly 5 to 6 TH/s at home: the NerdQaxe++ is an open-source board running AxeOS-based firmware, while the Avalon Nano 3S is Canaan's finished desk miner that doubles as a small heater.",
        a_for="you want open-source firmware you can tune, and a much lower power draw for a bit less hashrate.",
        b_for="you want a finished, enclosed box from a big manufacturer and like using its heat in a room."),
    ("bitaxe-gamma-hex", "nerdoctaxe"): dict(
        angle="The two biggest open-source BM1370 boards: six chips in the Gamma Hex (sold with a liquid cooler) versus eight in the NerdOCTaxe, with similar efficiency, so it mostly comes down to price, cooling and noise.",
        a_for="you want liquid cooling for a quieter room and a big hashrate jump over a single Gamma.",
        b_for="you want the most stated hashrate in an open-source home miner and have airflow for about 160 W of heat."),
    ("avalon-nano-3s", "hammer-bc04"): dict(
        angle="Same stated ~6 TH/s desk class, different power and design: Avalon Nano 3S is Canaan's enclosed desk miner (up to 140 W, also used as a mini heater); Hammer BC04 states the same hashrate at ~96 W in an open-frame style desk miner.",
        a_for="you want a finished enclosed box from a big maker and like using its heat.",
        b_for="you want the same stated hashrate at lower power and are fine with an open-frame desk miner."),
    ("bitforge-nano", "bitaxe-gt-801"): dict(
        angle="Same ~$170 desk/solo class, both dual BM1370: BitForge Nano is the enclosed quieter pick (about 2.6 TH/s at ~40 W, about 29 dB stated); Bitaxe GT 801 is the open board (about 2.15 TH/s at ~43 W) for buyers who like to tinker.",
        a_for="you want a closed, quiet desk case with a little more stated hashrate and a power supply in the box.",
        b_for="you want the open Bitaxe-style GT board and are fine managing cooling yourself."),
}

SELLER_COPY = {
    "bitcoinmerch": dict(
        region="USD prices",
        about="A US shop that carries most of the Bitaxe-family miners, priced in US dollars. Most listings include a power supply.",
        notes=["Most listings say a power supply is included. The Bitaxe GT 801 listing doesn't say, so check before you buy.",
               "Prices are before shipping and sales tax."]),
    "solosatoshi": dict(
        region="USD prices",
        about="A US shop (Houston) and often one of the cheapest places for a Bitaxe, priced in US dollars with a North America power-supply option.",
        notes=["The price we show is for the North America power supply with no stand or extra fan, so it compares fairly with other shops' bundles.",
               "Stands and extra fans are optional add-ons that change the price.",
               "Prices are before shipping and sales tax."]),
    "powermining": dict(
        region="EUR prices (US price, no VAT)",
        about="A European shop that lists a US variant for some miners and says it ships to the US and Canada. Prices are in euros; the dollar figures are estimates.",
        notes=["We show the price US visitors see, which has no VAT. EU buyers pay 21% VAT on top.",
               "Pre-orders are labelled as such, with the seller's own ship-date wording when it gives one.",
               "Its FAQ says it ships to the US and Canada (express 2–4 days, standard 4–6 days; customs can add time).",
               "Shipping and import duties are not included, so the real US price will be higher than the figure shown."]),
    "altair": dict(
        region="USD prices",
        about="A US shop in St. Louis, Missouri that carries a wide range of home miners, including the Avalon line and Hammer miners, priced in US dollars.",
        notes=["Product pages say orders ship from St. Louis, MO.",
               "Prices are before shipping and sales tax."]),
    "heatbit": dict(
        region="USD prices (sold direct)",
        about="The maker of the Heatbit heater miners, selling direct from its own store in US dollars.",
        notes=["Heatbit's heater models are pre-order right now. Its site says this season's stock is sold out.",
               "We track the US / 120 V version where there's a choice.",
               "Prices are before shipping and sales tax."]),
    "braiins": dict(
        region="USD prices (sold direct)",
        about="Braiins' own hardware store (Braiins Forge), the company behind Braiins Pool and Braiins OS, selling its Mini Miner direct.",
        notes=["Prices shown are from the US version of the store.", "Prices are before shipping and sales tax."]),
    "dtv": dict(
        region="USD prices",
        about="A US electronics shop that sells Bitaxe-class miners, including the BitForge Nano, priced in US dollars.",
        notes=["Prices are before shipping and sales tax.", "Check the listing for the power-supply plug type."]),
    "futurebit": dict(
        region="USD prices (sold direct)",
        about="FutureBit's own store. FutureBit designs and assembles the Apollo home miners in the USA.",
        notes=["Some Apollo listings ship in several weeks; the listing says how long.", "Prices are before shipping and sales tax."]),
    "nmminer": dict(
        region="USD prices (sold direct)",
        about="NMMiner's own store. NMMiner makes the NMAxe and NMQAxe++ miners and the NMMiner ESP32 lottery miners, and sells them in US dollars.",
        notes=["We track the US-plug version.", "Its pages don't say where orders ship from, so check delivery time and any import fees at checkout.",
               "Prices are before shipping and sales tax."]),
    "dcentral": dict(
        region="CAD prices (ships from Canada)",
        about="A Canadian shop that sells miners, heater builds and parts, priced in Canadian dollars.",
        notes=["Prices are in Canadian dollars. Our US-dollar figures are estimates at the latest exchange rate.",
               "Orders ship from Canada, so US buyers may pay import costs on top.",
               "Its pages list a lead time on some items. Read the shipping line before you order."]),
    "bitaxede": dict(
        region="EUR prices incl. VAT",
        about="A European shop. Prices are in euros and include VAT; shipping is extra.",
        notes=["It delivers to the EU plus Switzerland, Norway, Iceland and Liechtenstein, so it's mainly useful for European buyers.",
               "Because VAT is included and shipping isn't, its dollar estimates aren't directly comparable to a US shop's pre-tax prices."]),
    "projecthash": dict(
        region="USD prices",
        about="A miner shop priced in US dollars. The company is Project Station LLC-FZ, established in the UAE, with an office in Berlin and a hosting site in Texas.",
        notes=["The listed price is the machine only. Shipping is added at checkout.",
               "Small home miners ship for a flat fee per machine. The fee for each listing comes from the shop's product feed.",
               "Larger machines ship DDP or DAP depending on the country. US buyers of those machines see the feed's US shipping price.",
               "Payment is by card, bank transfer, or crypto through MakePay.",
               "Prices are before shipping and sales tax."]),
}

# Shop facts table (/sellers/ and each shop page). Only what the shop's own pages say (checked Oct 22, 2026);
# None means we couldn't find it stated, and the page says so instead of guessing.
SELLER_FACTS = {
    "bitcoinmerch": dict(ships="United States", warranty=None, returns="30 days", src="https://bitcoinmerch.com/policies/refund-policy"),
    "solosatoshi": dict(ships="Houston, Texas", warranty=None, returns=None, src=None),
    "powermining": dict(ships="Europe (ships to the US and Canada)", warranty=None, returns=None, src=None),
    "altair": dict(ships="St. Louis, Missouri", warranty="14 days against defects (items with a maker's warranty excluded)", returns=None, src="https://altairtech.io/refund_returns/"),
    "heatbit": dict(ships=None, warranty="12 months from shipping", returns=None, src="https://heatbit.com/policies/refund-policy"),
    "braiins": dict(ships="Warehouses in the US and the EU", warranty="2 years from delivery", returns=None, src="https://braiinsforge.com/terms"),
    "dtv": dict(ships="United States", warranty=None, returns=None, src=None),
    "futurebit": dict(ships="United States", warranty=None, returns="14 days", src="https://shop.futurebit.io/policies/refund-policy"),
    "nmminer": dict(ships=None, warranty=None, returns="30 days, unused and in original packaging", src="https://www.nmminer.com/refund_returns/"),
    "dcentral": dict(ships="Montreal, Canada", warranty="Defects reported within 30 days of delivery; in-house repair bench", returns="30 days for DOA or defects", src="https://d-central.tech/warranty/"),
    "bitaxede": dict(ships="Europe (EU, Switzerland, Norway, Iceland, Liechtenstein only)", warranty=None, returns=None, src=None),
    "projecthash": dict(
        ships=None,
        warranty="Manufacturer warranty; length depends on the maker",
        returns="Final once the order is processed; faults on arrival are repaired, replaced or refunded. EU, EEA and UK consumers: 14 days",
        src="https://projecthash.net/legal/returns-and-warranty/"),
}


def stock_rate(sid):
    """Share of all our checks of this shop's listings that found the item in stock (ready to ship)."""
    pts = [p for oid, ps in history.items() if oid.split(":", 1)[0] == sid for p in ps]
    if not pts:
        return None
    return dict(pct=round(100 * sum(1 for p in pts if p.get("in_stock")) / len(pts)), n=len(pts), first=min(p["t"] for p in pts))


def facts_cells(sid):
    f = SELLER_FACTS.get(sid, {})
    nf = '<span class="cfg">Not stated</span>'
    wr = esc(f["warranty"]) if f.get("warranty") else nf
    if f.get("returns"):
        wr += f'<br><span class="cfg">Returns: {esc(f["returns"])}</span>'
    sr = stock_rate(sid)
    rate = f'{sr["pct"]}%<br><span class="cfg">of {sr["n"]} checks</span>' if sr else "–"
    return esc(f["ships"]) if f.get("ships") else nf, wr, rate


def facts_table(sids):
    rows = []
    for sid in sids:
        ships, wr, rate = facts_cells(sid)
        rows.append(f'<tr><td>{seller_a(sid)}</td><td>{ships}</td><td>{wr}</td><td class="num">{rate}</td></tr>')
    return ('<div class="tablewrap"><table class="facts"><thead><tr><th>Shop</th><th>Ships from</th><th>Warranty</th><th class="num">In stock when we checked</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


FACTS_NOTE = ('<p class="hint">Ships from and warranty come from each shop\'s own pages. "Not stated" means we couldn\'t find it, so ask the shop. '
              'In stock counts every check of every miner the shop lists since we started tracking; pre-orders count as not in stock.</p>')

OUTLET_NOTE = (f"A miner at or under {UX.OUTLET_120V_MAX_W:,} W fits a normal US 120V 15A household outlet. "
               "Higher wattage needs a 240V dedicated circuit. Check the maker's plug and your breaker.")


def shipping_html(sid, offer=None):
    """Subtle shipping + ships-from line. Uses a listing's feed shipping when the shop published one."""
    note = (offer or {}).get("shipping_fee") or UX.shipping_note(sid)
    origin = UX.ships_from(sid, SELLER_FACTS)
    bits = [f'<div class="ship-note">{esc(note)}</div>']
    if origin:
        bits.append(f'<div class="ships-from">Ships from {esc(origin)}</div>')
    return '<div class="ship">' + "".join(bits) + "</div>"


def before_buy_strip(mid):
    """One thin strip of verified setup facts under the model-page price table."""
    axeos = {b[0] for b in AXEOS_BOARDS} if "AXEOS_BOARDS" in globals() else set()
    psu = UX.psu_note(mid, PSU_SPECS if "PSU_SPECS" in globals() else {}, MODELS.get(mid), short=True)
    setup = UX.setup_note(mid, axeos)
    chips = [
        ("Outlet", UX.outlet_label(MODELS[mid])),
        ("Noise", (NOISE[mid][1] if mid in NOISE else "Noise not published")),
        ("PSU", psu),
        ("Setup", setup),
    ]
    items = "".join(f'<span class="bb-chip"><small>{esc(k)}</small>{esc(v)}</span>' for k, v in chips)
    return f'<div class="before-buy" aria-label="Before you buy"><b>Before you buy</b>{items}</div>'


def outlet_chip(mid):
    m = MODELS[mid]
    kind = UX.outlet_kind(m)
    return f'<span class="chip chip-outlet" data-outlet="{kind}">{esc(UX.outlet_label(m))}</span>'


def noise_chip(mid):
    if mid not in NOISE:
        return '<span class="chip chip-noise">Noise not published</span>'
    db, text, _src = NOISE[mid]
    cls = UX.noise_class(db)
    shown = "Silent" if db == 0 else f"{db:g} dB"
    return f'<span class="chip chip-noise chip-{cls}">{esc(UX.noise_label(cls))} · {esc(shown)}</span>'


def how_we_calculate(kind="earn"):
    """Collapsible transparency note: formula inputs and assumptions, no clutter."""
    if not (NET and NET_OK) and kind != "cost":
        return ""
    bits = []
    if NET and NET_OK:
        bits.append(f'Network snapshot: ≈ {NET["network_hashrate_hs"] / 1e18:,.0f} EH/s, difficulty {E.fmt_diff(NET["difficulty"])}, '
                    f'BTC ≈ ${NET["btc_usd"]:,.0f}, updated {fmt_time(NET["fetched_at"])} from mempool.space.')
        bits.append(f'Block subsidy {NET["subsidy_btc"]:g} BTC plus recent average fees ({NET["avg_fees_btc"]:.4f} BTC).')
    bits.append(f'Power cost = watts ÷ 1,000 × 24 × days × your $/kWh rate (default {E.fmt_rate(E.POWER_RATE)}/kWh).')
    if kind != "cost":
        bits.append(f'Pool estimate = your share of network hashrate × 144 blocks/day × block reward × (1 − {E.POOL_FEE:.0%} pool fee) × (1 − {E.HAIRCUT:.0%} safety margin), rounded down.')
        bits.append("Solo odds = 1 − e^(−share × 144 × days). These are odds, not a forecast.")
    bits.append("Hashrate and watts are the sellers' stated figures. Change the electricity price on this page to recompute the power line.")
    body = "".join(f"<p>{esc(b)}</p>" for b in bits)
    return f'<details class="howcalc"><summary>How we calculate this</summary>{body}</details>'


def variant_switcher(mid):
    """Pill switcher for sibling hashrate/hardware variants, plus a hashrate badge."""
    m = MODELS[mid]
    badge = f'<span class="hr-badge">{m["hashrate_ths"]:g} TH/s version</span>'
    name, siblings = UX.live_siblings(mid, set(TRACKED))
    if not siblings:
        return f'<p class="variants">{badge}</p>'
    pills = []
    for sid in siblings:
        cur = ' aria-current="page"' if sid == mid else ""
        pills.append(f'<a href="/models/{sid}/"{cur}>{esc(SHORT[sid])} · {MODELS[sid]["hashrate_ths"]:g} TH/s</a>')
    return (f'<nav class="variants" aria-label="{esc(name)} hashrate versions">{badge}'
            f'<span class="vlabel">{esc(name)} versions</span>{"".join(pills)}</nav>')

# Same menu on every page, desktop and phone: All miners · Deals · Find my miner · Guides · News + Alerts button
NAV = [("/miners/", "All miners", "Miners"), ("/deals/", "Deals", "Deals"), ("/find-my-miner/", "Find my miner", "Find"), ("/guides/", "Guides", "Guides"), ("/news/", "News", "News")]
NAV_SECTIONS = {"/miners/": ("/miners/", "/solo-miners/", "/pool-miners/", "/heater-miners/", "/models/", "/home-miners/"),
                "/deals/": ("/deals/", "/in-stock/", "/price-per-th/"), "/find-my-miner/": ("/find-my-miner/",),
                "/guides/": ("/guides/", "/glossary/", "/solo-odds/", "/heat-calculator/", "/calculator/", "/solo-wins/", "/best/", "/compare/", "/how-we-track/", "/where-to-buy-bitaxe/", "/sellers/"),
                "/news/": ("/news/",)}

# Browse-by-type categories. Any miner can solo or pool mine; these say what each is best suited to. A miner can be in several.
SOLO_SET = ["bitaxe-gamma", "bitaxe-gamma-duo", "bitaxe-gt-801", "nerdaxe-gamma", "nerdaxe-gaia", "nerdqaxe-pp",
            "braiins-bmm-101", "avalon-nano-3s", "hammer-bc04", "bitaxe-supra", "bitaxe-ultra",
            "bitaxe-naja-duo", "bitforge-nano", "heatbit-bitair", "bitaxe-gamma-hex", "nerdoctaxe", "hammer-thor-p2", "hammer-bc08", "futurebit-apollo-iii", "bitcube", "nmqaxe-nexus", "nerdqx", "bitaxe-702", "supra-hex-701", "nerdaxe-gaia-copper-pro", "bitaxe-touch", "hammer-thor-x1", "hammer-bc01", "gekko-terminus-a2x"]
POOL_SET = ["avalon-nano-3s", "hammer-bc04", "heatbit-canvas", "heatbit-trio", "avalon-mini-3", "heatbit-maxi", "avalon-q",
            "bitaxe-gamma-hex", "nerdoctaxe", "hammer-thor-p2", "hammer-bc08", "futurebit-apollo-iii", "gekko-kbox-22", "gekko-kbeast-50", "dcentral-stealthminer", "heatbit-bitwater", "nmqaxe-nexus"]
HEAT_SET = ["avalon-nano-3s", "heatbit-canvas", "heatbit-trio", "avalon-mini-3", "heatbit-maxi", "avalon-q", "gekko-kbox-22", "gekko-kbeast-50", "dcentral-stealthminer"]
CATS = [  # key, path, nav/tag label, h1, set, photo for the browse tile
    ("solo", "/solo-miners/", "Solo", "Best for solo mining", SOLO_SET, "bitaxe-gamma"),
    ("pool", "/pool-miners/", "Pool", "Best for pool mining", POOL_SET, "avalon-q"),
    ("heat", "/heater-miners/", "Heaters", "Heater miners", HEAT_SET, "heatbit-maxi"),
]

# ---- brand assets (inline SVG; the radar mark follows the @BitaxeRadar avatar) --------------
LOGO_SVG = ('<svg class="logo-mark" viewBox="0 0 64 64" aria-hidden="true" focusable="false">'
            '<circle cx="32" cy="32" r="31" fill="#0f1a2e"/>'
            '<g fill="none" stroke="#5b74a6" stroke-width="3.2"><circle cx="32" cy="32" r="25"/><circle cx="32" cy="32" r="16.5"/><circle cx="32" cy="32" r="8"/></g>'
            '<path d="M32 32 L40.6 8.5 A25 25 0 0 1 53.2 18.8 Z" fill="#f7931a" fill-opacity=".55"/>'
            '<circle cx="45" cy="17.5" r="4" fill="#f7931a"/><circle cx="32" cy="32" r="4" fill="#f7931a"/></svg>')
WORDMARK = f'{LOGO_SVG}<span>Bitaxe <b>Radar</b></span>'
RADAR_BG = ('<svg class="radar-bg" viewBox="0 0 200 200" aria-hidden="true" focusable="false"><g fill="none" stroke="currentColor" stroke-width="1.5">'
            '<circle cx="100" cy="100" r="96"/><circle cx="100" cy="100" r="72"/><circle cx="100" cy="100" r="48"/><circle cx="100" cy="100" r="24"/>'
            '<path d="M100 0v200M0 100h200" stroke-opacity=".5"/></g><path class="radar-sweep" d="M100 100 L132.8 9.8 A96 96 0 0 1 178.6 45 Z" fill="#f7931a" fill-opacity=".8"/></svg>')
CHIPS = {"bitaxe-supra": 1, "bitaxe-ultra": 1, "bitaxe-gamma": 1, "bitaxe-gamma-duo": 2, "bitaxe-gt-801": 2,
         "nerdaxe-gamma": 1, "nerdaxe-gaia": 1, "nerdqaxe-pp": 4, "nerdoctaxe": 4, "nerdqx": 4, "dcentral-stealthminer": 4, "bitaxe-702": 6, "supra-hex-701": 6, "nerdaxe-gaia-copper-pro": 1}
SCREEN = {"nerdaxe-gamma", "nerdaxe-gaia", "nerdaxe-gaia-copper-pro", "bitaxe-touch", "hammer-thor-x1", "hammer-bc01", "gekko-terminus-a2x"}


# Product photos: each one is the seller's own product image for that exact model (sources in docs/IMAGE_SOURCES.md),
# background-trimmed and resized to WebP. Models without a reliable photo fall back to the drawn placeholder.
MODEL_IMG = {
    "bitaxe-gamma": (627, 864, "Bitaxe Gamma 602 solo Bitcoin miner"),
    "bitaxe-gamma-duo": (606, 824, "Bitaxe Gamma Duo 650 dual-chip solo Bitcoin miner"),
    "bitaxe-gt-801": (827, 864, "Bitaxe GT 801 (Gamma Turbo) solo Bitcoin miner in its heatsink case"),
    "nerdaxe-gamma": (644, 864, "Nerdaxe Gamma solo Bitcoin miner with color display"),
    "nerdaxe-gaia": (752, 841, "Nerdaxe Gaia BM1373 solo Bitcoin miner"),
    "nerdqaxe-pp": (463, 721, "NerdQaxe++ 4.8 TH/s four-chip solo Bitcoin miner"),
    "bitaxe-supra": (595, 864, "Bitaxe Supra 403 solo Bitcoin miner"),
    "avalon-nano-3s": (800, 377, "Canaan Avalon Nano 3S desk Bitcoin miner"),
    "avalon-mini-3": (800, 560, "Canaan Avalon Mini 3 baseboard heater Bitcoin miner"),
    "avalon-q": (443, 800, "Canaan Avalon Q tower home Bitcoin miner"),
    "heatbit-trio": (333, 800, "Heatbit Trio space heater and Bitcoin miner, silver"),
    "heatbit-maxi": (311, 800, "Heatbit Maxi heater Bitcoin miner, black"),
    "heatbit-canvas": (800, 714, "Heatbit Canvas wall heater Bitcoin miner panels with artwork"),
    "braiins-bmm-101": (800, 500, "Braiins Mini Miner BMM 101 with touchscreen"),
    "hammer-bc04": (565, 800, "Hammer Miner BC04 desk Bitcoin miner on its stand"),
    "bitaxe-gamma-hex": (796, 697, "Bitaxe Gamma Hex 1300 six-chip miner with liquid cooler"),
    "bitaxe-naja-duo": (559, 452, "Bitaxe Naja Duo 1201 dual BM1373 miner with screen"),
    "bitforge-nano": (800, 797, "BitForge Nano enclosed two-chip Bitcoin miner"),
    "heatbit-bitair": (459, 800, "Heatbit Bitair air purifier with built-in Bitcoin miner"),
    "futurebit-apollo-iii": (800, 761, "FutureBit Apollo III cube home Bitcoin miner"),
    "hammer-thor-p2": (800, 706, "Hammer Miner Thor P2 desk Bitcoin miner"),
    "hammer-bc08": (800, 738, "Hammer Miner BC08 desktop Bitcoin miner with touchscreen"),
    "gekko-kbox-22": (800, 457, "GekkoScience KBox 22 all-in-one Bitcoin miner and heater"),
    "heatbit-bitwater": (800, 639, "Heatbit Bitwater water heater element with a built-in Bitcoin miner"),
    "nmqaxe-nexus": (495, 800, "NMMiner NMQAxe++ Nexus desk Bitcoin miner with a color screen and tower cooler"),
    "bitcube": (800, 613, "Power Mining Bitcube cube Bitcoin miner with 777 GH/s on its touchscreen"),
    "bitaxe-touch": (463, 463, "ACS Bitaxe Touch 1 TH/s desk Bitcoin miner with 4.3 inch touchscreen"),
    "hammer-thor-x1": (646, 800, "Hammer Miner Thor X1 desk Bitcoin miner on green Hammer stand"),
    "hammer-bc01": (721, 760, "Hammer Miner BC01 desk Bitcoin miner on green Hammer stand"),
    "gekko-terminus-a2x": (669, 800, "GekkoScience Terminus A2X 7.2 TH/s desk pod Bitcoin miner"),
    "nerdoctaxe": (680, 800, "NerdOCTAXE Gamma eight-chip Bitcoin miner with two fans and a color screen"),
    "dcentral-stealthminer": (800, 589, "StealthMiner black enclosure Bitcoin miner with four top fans"),
    "nerdqx": (800, 508, "NerdQX 8 TH/s home Bitcoin miner with a white tower cooler and screen"),
    "gekko-kbeast-50": (800, 480, "GekkoScience KBeast 50 TH/s Bitcoin miner and heater in a black mesh case"),
    "bitaxe-ultra": (481, 800, "Bitaxe Ultra 204 open-source Bitcoin miner board with fan and OLED screen"),
    "bitaxe-702": (657, 800, "Bitaxe Supra Hex 702 six-chip Bitcoin miner on its black stand"),
    "supra-hex-701": (500, 500, "Bitaxe Supra Hex 701 six-chip Bitcoin miner on its black stand"),
    "nerdaxe-gaia-copper-pro": (733, 749, "Nerdaxe Gaia Copper Pro Bitcoin miner with copper heat pipes and a color screen"),
}
MODEL_IMG = {k: v for k, v in MODEL_IMG.items() if (SITE / "img" / "models" / f"{k}.webp").exists()}


def model_img(mid, *, lazy=True):
    if mid not in MODEL_IMG:
        return miner_art(mid)
    w, h, alt = MODEL_IMG[mid]
    attrs = 'loading="lazy" decoding="async"' if lazy else 'fetchpriority="high" decoding="async"'
    return f'<img src="/img/models/{mid}.webp" width="{w}" height="{h}" alt="{esc(alt)}" {attrs}>'


def miner_art(mid):
    """Generic illustration of a small miner board (we have no licensed product photos yet): chip count from the model's chip field."""
    n = CHIPS.get(mid, 1)
    w = 26 if n < 4 else 20
    gap = 8
    total = n * w + (n - 1) * gap
    x0 = 60 - total / 2 + (10 if mid in SCREEN else 0)
    chips = "".join(
        f'<rect x="{x0 + i * (w + gap):.1f}" y="{40 - w / 2:.1f}" width="{w}" height="{w}" rx="3" fill="#0c1324" stroke="#f7931a" stroke-width="1.6"/>'
        f'<g stroke="#f7931a" stroke-opacity=".55" stroke-width="1.2">' + "".join(
            f'<path d="M{x0 + i * (w + gap) + 5 + k * (w - 10) / 3:.1f} {40 - w / 2 + 5:.1f}v{w - 10}"/>' for k in range(4)) + "</g>"
        for i in range(n))
    screen = ('<rect x="14" y="27" width="22" height="26" rx="2" fill="#0c1324" stroke="#5b74a6" stroke-width="1.4"/>'
              '<path d="M18 34h14M18 39h10M18 44h12" stroke="#34d399" stroke-width="1.6" stroke-linecap="round"/>') if mid in SCREEN else ""
    return ('<svg viewBox="0 0 120 80" aria-hidden="true" focusable="false">'
            '<rect x="4" y="10" width="112" height="60" rx="8" fill="#16223d" stroke="#2f4270" stroke-width="1.5"/>'
            '<circle cx="12" cy="18" r="2" fill="#2f4270"/><circle cx="108" cy="18" r="2" fill="#2f4270"/><circle cx="12" cy="62" r="2" fill="#2f4270"/><circle cx="108" cy="62" r="2" fill="#2f4270"/>'
            '<rect x="100" y="56" width="10" height="7" rx="1.5" fill="#24365e"/><circle cx="104" cy="25" r="1.8" fill="#34d399"/>'
            + screen + chips + "</svg>")


# ---------------------------------------------------------------------------------------------
# derived numbers
# ---------------------------------------------------------------------------------------------
def in_stock(o):
    return o["stock_status"] == "in_stock"


def usd(o):
    return o.get("price_usd_approx")


def offers_for(mid):
    return [o for o in OFFERS if o["model"] == mid]


def cheapest(offers):
    offers = [o for o in offers if usd(o) is not None]
    return min(offers, key=usd) if offers else None


def model_hashrate_ths(mid_or_model):
    """Catalog hashrate in TH/s. Accepts TH/s, GH/s, or a '650 GH/s' string. None if missing or not positive."""
    m = MODELS.get(mid_or_model) if isinstance(mid_or_model, str) else (mid_or_model or {})
    if not m:
        return None

    def _num(v):
        try:
            x = float(v)
        except (TypeError, ValueError):
            return None
        return x if x > 0 else None

    th = _num(m.get("hashrate_ths"))
    if th:
        return th
    for key in ("hashrate_ghs", "ghs"):
        gh = _num(m.get(key))
        if gh:
            return gh / 1000.0
    raw = str(m.get("hashrate") or "").strip().lower().replace(",", "")
    hit = re.match(r"([0-9]*\.?[0-9]+)\s*(gh/s|ghs|th/s|ths)\b", raw)
    if hit:
        n = _num(hit.group(1))
        if n:
            return n / 1000.0 if hit.group(2).startswith("gh") else n
    return None


def fmt_pth(v):
    return f"{money(v)}/TH" if v is not None else "–"


def jth(mid):
    m = MODELS[mid]
    hr = model_hashrate_ths(m)
    return m["watts"] / hr if hr else None


def kwh_year(mid):
    return MODELS[mid]["watts"] * 24 * 365 / 1000


def lottery_years(mid):
    share = MODELS[mid]["hashrate_ths"] / (NETWORK_EH_ILLUSTRATION * 1e6)
    return 1 / (share * BLOCKS_PER_YEAR)


def stats(mid):
    offs = offers_for(mid)
    ins = [o for o in offs if in_stock(o)]
    ins_usd = [o for o in ins if o["currency"] == "USD"]
    best = cheapest(ins)
    return dict(
        offers=offs, in_stock=ins, best=best, best_usd=cheapest(ins_usd),
        low_any=cheapest(offs), high_any=max([o for o in offs if usd(o) is not None], key=usd, default=None),
        sellers=len({o["seller"] for o in offs}), checked=max((o["checked_at"] for o in offs), default=latest["generated_at"]),
        per_th=((usd(best) / model_hashrate_ths(mid)) if best and usd(best) is not None and model_hashrate_ths(mid) else None))


def cat(mid):
    return MODELS[mid].get("category", "bitaxe")


def is_home(mid):
    return cat(mid) == "home"


STATS = {mid: stats(mid) for mid in MODELS}
TRACKED = [mid for mid in MODELS if STATS[mid]["offers"]]
BITAXE_TRACKED = [m for m in TRACKED if not is_home(m)]     # Bitaxe-family + open-source boards ("board"), ranked together
CORE_TRACKED = [m for m in TRACKED if cat(m) == "bitaxe"]   # the original Bitaxe set used by the Bitaxe-only pages
HOME_TRACKED = [m for m in TRACKED if is_home(m)]
LIVE_TRACKED = [m for m in TRACKED if m not in NOINDEX_MODELS]
BITAXE_OFFERS = [o for o in OFFERS if cat(o["model"]) == "bitaxe"]
# Pages that actually get built. Every link to a compare or shop page goes through these, so a link
# can never point at a page today's data skipped (a model or shop with no listings).
BUILT_PAIRS = [(a, b) for a, b in COMPARE_PAIRS if STATS[a]["offers"] and STATS[b]["offers"]]
BUILT_SELLERS = {sid for sid in SELLERS if sid in SELLER_COPY and any(o["seller"] == sid for o in OFFERS)}
EFF_RANK, PTH_RANK, RANK_N, PTH_N = {}, {}, {}, {}
for _grp in (BITAXE_TRACKED, HOME_TRACKED):       # ranks are within a category (a Bitaxe is not compared with a heater)
    for i, mid in enumerate(sorted(_grp, key=jth)):
        EFF_RANK[mid], RANK_N[mid] = i + 1, len(_grp)
    _pth = sorted([m for m in _grp if STATS[m]["per_th"] is not None], key=lambda m: STATS[m]["per_th"])
    for i, mid in enumerate(_pth):
        PTH_RANK[mid], PTH_N[mid] = i + 1, len(_pth)


def btu(watts):
    return watts * 3.412


def ordinal(n):
    return f"{n}{'th' if 10 <= n % 100 <= 20 else {1: 'st', 2: 'nd', 3: 'rd'}.get(n % 10, 'th')}"


def hist_pts(oid):
    return history.get(oid, [])


def hist_summary(o):
    pts = hist_pts(o["id"])
    if not pts:
        return None
    prices = [p["price"] for p in pts]
    return dict(n=len(pts), first=pts[0]["t"], lo=min(prices), hi=max(prices), n_in=sum(1 for p in pts if p.get("in_stock")), cur=o["currency"])


def price_changes(days=7):
    """(offer, old_price, new_price, t) for consecutive logged points whose price differs, within the last N days."""
    out = []
    byid = {o["id"]: o for o in OFFERS}
    for oid, pts in history.items():
        o = byid.get(oid)
        if not o:
            continue
        for a, b in zip(pts, pts[1:]):
            if a["price"] != b["price"] and GEN - parse_t(b["t"]) <= timedelta(days=days):
                out.append((o, a["price"], b["price"], b["t"]))
    return sorted(out, key=lambda x: x[3], reverse=True)


# ---------------------------------------------------------------------------------------------
# page layout
# ---------------------------------------------------------------------------------------------
PAGES = []   # dicts: path, lastmod (indexable pages only, for sitemap.xml)
SITEMAP_STATE = sitemap_lastmod.load_state(ROOT)
BUILD_DAY = GEN.strftime("%Y-%m-%d")


def breadcrumb_ld(trail):
    return {"@context": "https://schema.org", "@type": "BreadcrumbList",
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "name": n, "item": BASE + p} for i, (n, p) in enumerate(trail)]}


def crumbs_html(trail):
    parts = [f'<a href="{esc(p)}">{esc(n)}</a>' for n, p in trail[:-1]] + [f'<span aria-current="page">{esc(trail[-1][0])}</span>']
    return '<nav class="crumbs" aria-label="Breadcrumb">' + " › ".join(parts) + "</nav>"


FOOT_DISCLOSURE = ('<strong>Affiliate disclosure:</strong> Links marked with * are affiliate links. '
                   "If you buy after clicking one, we may earn a small commission at no extra cost to you. "
                   "It never changes prices or rankings.")


def header_html(path=""):
    def cur(p):
        return ' aria-current="page"' if any(path.startswith(x) for x in NAV_SECTIONS[p]) else ""
    nav = "".join(f'<a href="{p}"{cur(p)}>' + (f'<span class="hide-sm">{esc(n)}</span><span class="show-sm">{esc(sm)}</span>' if sm != n else esc(n)) + "</a>"
                  for p, n, sm in NAV) + ('<a class="nav-cta" href="/alerts/"' + (' aria-current="page"' if path == "/alerts/" else "")
                                         + '><span class="hide-sm">Price alerts</span><span class="show-sm">Alerts</span></a>')
    banner = NEWS.banner_html()
    return f"""<a class="skip" href="#main">Skip to content</a>
{banner}<header class="top"><div class="wrap">
  <a class="brand" href="/" aria-label="Bitaxe Radar home">{WORDMARK}</a>
  <nav aria-label="Main">{nav}</nav>
  {THEME_TOGGLE}
</div></header>"""


FOOT_GROUPS = [
    ("Miners", [("/miners/", "All miners"), ("/solo-miners/", "Solo miners"), ("/pool-miners/", "Pool miners"), ("/heater-miners/", "Heater miners"),
                ("/solo-odds/", "Solo odds"), ("/solo-wins/", "Solo wins"), ("/heat-calculator/", "Room heat calculator"), ("/calculator/", "Should I mine?"), ("/deals/", "Deals"), ("/price-per-th/", "Price per TH/s"), ("/in-stock/", "In stock now"), ("/find-my-miner/", "Find my miner")]),
    ("Help", [("/guides/", "Guides"), ("/glossary/", "Glossary"), ("/best/", "Best for…"), ("/compare/", "Compare"), ("/shops/", "Shops"),
              ("/sellers/", "Shop prices"), ("/news/", "News"),
              ("/where-to-buy-bitaxe/", "Where to buy"), ("/alerts/", "Price alerts"), ("/newsletter/", "Newsletter"), ("/faq/", "FAQ")]),
    ("About", [("/how-we-track/", "About & how we track"), ("/evals/", "Eval scores"), ("/advertise/", "Advertise"), (f"mailto:{CONTACT}", CONTACT)]),
]


def footer_html(extra=""):
    cols = "".join(f'<div><b>{esc(h)}</b>' + "".join(f'<a href="{p}">{esc(n)}</a>' for p, n in links) + "</div>" for h, links in FOOT_GROUPS)
    return f"""<footer class="foot"><div class="wrap">
  <a class="brand" href="/">{WORDMARK}</a>
  <p>Prices and stock for home Bitcoin miners, from Bitaxe boards to room heaters, at US, Canadian and EU shops. Checked every 6 hours.</p>
  <nav class="foot-cols" aria-label="Footer">{cols}</nav>
  {extra}<p>{FOOT_DISCLOSURE}</p>
  <p>Solo mining is a lottery, not income. Prices can change fast, so check the shop's page before buying. Not financial advice.</p>
  <small>Bitaxe Radar is independent and not affiliated with the Bitaxe project, Open Source Miners United or any shop listed.</small>
</div></footer>"""


def ask_widget_scripts():
    """Floating Ask bubble + shared API config (url + friendly model names) on every page."""
    names = {}
    for mid in TRACKED:
        if mid in SHORT:
            names[mid] = SHORT[mid]
        elif mid in MODELS:
            names[mid] = re.sub(r"\s*\(.*\)\s*$", "", MODELS[mid]["name"]).strip() or mid
    cfg = {"url": ASK_URL, "names": names, "affiliate": AFFILIATE, "affiliateSkip": AFFILIATE_SKIP}
    return (f'<script>window.RADAR_ASK={json.dumps(cfg, separators=(",", ":"))};</script>\n'
            '<script src="/ask-api.js" defer></script>\n'
            '<script src="/chat-widget.js" defer></script>\n')


MOTION_SCRIPT = '<script src="/motion.js" defer></script>\n'


def layout(path, title, desc, body, *, crumbs=None, jsonld=(), noindex=False, lastmod=None, scripts="", og_type="website", index_in_sitemap=True, app=False):
    url = BASE + (path if path != "/404.html" else "/")
    desc = shorten(desc, 158)
    title = shorten(title, 90)
    ld = list(jsonld)
    if crumbs:
        ld.append(breadcrumb_ld(crumbs))
    robots = '<meta name="robots" content="noindex,follow">\n' if noindex else ""
    canon = f'<link rel="canonical" href="{esc(url)}">\n' if path != "/404.html" else ""
    viewport = "width=device-width, initial-scale=1, viewport-fit=cover" if app else "width=device-width, initial-scale=1"
    body_attrs = ' class="ask-app"' if app else ""
    if app:
        chrome = f'<a class="skip" href="#main">Skip to content</a>\n{body}'
    else:
        chrome = (f'{header_html(path)}\n<main class="wrap" id="main">\n'
                  f'{crumbs_html(crumbs) if crumbs else ""}\n{body}\n</main>\n{footer_html()}')
    page = f"""<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="{viewport}">
{THEME_BOOT}<meta name="theme-color" content="#0b1222">
<title>{esc(title)}</title>
<meta name="description" content="{esc(desc)}">
{robots}{canon}<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico" sizes="48x48">
<meta property="og:site_name" content="Bitaxe Radar">
<meta property="og:type" content="{og_type}">
<meta property="og:title" content="{esc(title)}">
<meta property="og:description" content="{esc(desc)}">
<meta property="og:url" content="{esc(url)}">
<meta property="og:image" content="{BASE}/og-image.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="stylesheet" href="/style.css">
{"".join(jsonld_tag(x) for x in ld)}
</head>
<body{body_attrs}>
{chrome}
{ask_widget_scripts()}{scripts}{CLICK_SCRIPT}{FEEDBACK_SCRIPT}{SIGNUP_PROMPT_SCRIPT}{THEME_SCRIPT}{calc_scripts() if "data-calc=" in body else ""}{MOTION_SCRIPT if ("pchart" in body or "data-reveal" in body) else ""}{ANALYTICS}
</body>
</html>
"""
    out = SITE / "404.html" if path == "/404.html" else SITE / path.strip("/") / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page)
    if index_in_sitemap and not noindex:
        PAGES.append(dict(path=path, lastmod=sitemap_lastmod.resolve(
            SITEMAP_STATE, path, page, BUILD_DAY, explicit=lastmod)))


CFG_CLEAN = [(r"\s*per product title", ""), (r"power supply not mentioned in title \(unverified\)", "power supply not mentioned, check the listing"),
             (r"\s*\(listed 'inkl\. MwSt\.'\)", ""), (r"EUR, tax basis not stated; ", ""), (r"page lists power supply \+ stand in the box", "power supply + stand included"),
             (r"^Base price incl", "Incl")]


def cfg_text(o):
    """Shopper-facing version of the collector's config note (drops our internal sourcing remarks)."""
    t = o["config"]
    for a, b in CFG_CLEAN:
        t = re.sub(a, b, t)
    return t + (f" · {o['ship_note']}" if o.get("ship_note") else "")


def was_price_html(o):
    """Struck-through seller 'was' price and % off, only when the shop listed a higher compare-at."""
    if not (o.get("compare_at") and o["compare_at"] > o["price"]):
        return ""
    pct = (1 - o["price"] / o["compare_at"]) * 100
    return (f'<div class="was-line"><s>{money(o["compare_at"], o["currency"])}</s>'
            f' <span class="pct-off">{pct:.0f}% off</span></div>')


def offers_table(offers, *, show_model=False, best_id=None, slim=False):
    rows = []
    logged_lo = None
    if slim and offers:
        logged_lo, _, _ = model_price_low(offers[0]["model"])
    for o in offers:
        cur = money(o["price"], o["currency"])
        approx = f'<div class="cfg">≈ {money(usd(o))}</div>' if o["currency"] != "USD" and usd(o) is not None else ""
        cmp_at = was_price_html(o) if slim else (
            f'<div class="cfg">seller-listed was {money(o["compare_at"], o["currency"])}</div>' if o.get("compare_at") and o["compare_at"] > o["price"] else "")
        cfg = esc(cfg_text(o))
        is_best = best_id and o["id"] == best_id
        best = ' class="best"' if is_best else ""
        tagb = '<span class="tag-best">Cheapest</span>' if is_best else ""
        stale = '<div class="stale">may be out of date</div>' if o.get("stale") else ""
        first = (f'<td class="model-cell"><a href="/models/{o["model"]}/">{esc(SHORT[o["model"]])}</a></td>' if show_model else "")
        ship = shipping_html(o["seller"], o)
        info = SHOPS.shop_info_link(o["seller"])
        info_html = f'<div class="shop-info-row">{info}</div>' if info else ""
        low_tag = ""
        if slim and in_stock(o) and logged_lo is not None and usd(o) is not None and usd(o) <= logged_lo + 0.01:
            low_tag = '<div class="low-tag">Lowest we\'ve logged</div>'
        if slim:
            rows.append(f'<tr{best}>{first}<td class="seller-cell">{seller_a(o["seller"])}{tagb}{stale}{info_html}{ship}</td>'
                        f'<td class="num price-cell">{cur}{approx}{cmp_at}{low_tag}</td>'
                        f'<td class="status-cell">{badge(o["stock_status"])}</td>'
                        f'<td class="buy-cell">{offer_link(o, "Buy ↗" if is_best else "Buy ↗", cls="btn" if is_best else "btn ghost")}</td></tr>')
        else:
            rows.append(f'<tr{best}>{first}<td class="seller-cell">{seller_a(o["seller"])}{tagb}{stale}{info_html}</td>'
                        f'<td class="num price-cell">{cur}{approx}{cmp_at}{ship}</td><td class="status-cell">{badge(o["stock_status"])}</td><td class="cfg">{cfg}</td>'
                        f'<td class="cfg checked-cell">{tag_time(o["checked_at"])}</td><td class="buy-cell">{offer_link(o, cls="btn" if is_best else "btn ghost")}</td></tr>')
    if slim:
        head = ("<th>Model</th>" if show_model else "") + '<th>Shop</th><th class="num">Price</th><th>Stock</th><th><span class="sr">Buy</span></th>'
        return f'<div class="tablewrap"><table class="offers slim"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
    head = ("<th>Model</th>" if show_model else "") + '<th>Shop</th><th class="num">Price</th><th>Stock</th><th>Details</th><th>Checked</th><th><span class="sr">Buy</span></th>'
    return f'<div class="tablewrap"><table class="offers"><thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>'


def sort_offers(offers):
    return sorted(offers, key=lambda o: (not in_stock(o), usd(o) if usd(o) is not None else 1e9))


# ---- static SVG price-history chart --------------------------------------------------------
COLORS = ["#f7931a", "#6ea8fe", "#3ecf8e", "#d58cff", "#f5c04a", "#ef6b6b"]


def to_usd(p):
    if p["currency"] == "USD":
        return p["price"]
    rate = FX.get(f'{p["currency"]}_USD')
    return p["price"] * rate if rate else None


CHART_MAX_SHOPS = 5      # more lines than this turns into spaghetti; every shop is still in the price log below


def nice_step(span, target=4):
    """A round gridline step ($1, $2, $5, $10, $20, $50 ...) giving about `target` lines over `span` dollars."""
    raw = max(span / target, 0.01)
    mag = 10 ** math.floor(math.log10(raw))
    return next(m * mag for m in (1, 2, 2.5, 5, 10) if m * mag >= raw)


def chart_money(v):
    return f"${v:,.0f}" if v >= 100 or abs(v - round(v)) < 0.005 else f"${v:,.2f}"


def chart_svg(mid):
    """Price history: one stepped line per shop (a price holds until the next check), solid while in stock and dashed
    while not. The cheapest shop right now gets a soft gradient fill, a "Now" dot and label, and the lowest in-stock
    price in the window gets a marker. Lines draw in once on scroll (CSS, only when JS runs and motion is allowed).
    Labels are HTML on top of a stretchable SVG, so text stays readable on a phone. A tap or hover tooltip (app.js)
    reads the same numbers from data-chart. Returns "" when there is nothing worth charting."""
    series = []
    for o in sort_offers(offers_for(mid)):
        pts = [(parse_t(p["t"]), to_usd(p), bool(p.get("in_stock"))) for p in hist_pts(o["id"])]
        pts = [x for x in pts if x[1] is not None]
        # a stepped line only needs the checks where price or stock changed (plus the latest check)
        pts = [x for i, x in enumerate(pts) if i in (0, len(pts) - 1) or (abs(x[1] - pts[i - 1][1]) > 0.004 or x[2] != pts[i - 1][2])]
        if pts:
            series.append([o, None, pts])
    if not series or max(len(hist_pts(x[0]["id"])) for x in series) < 2:
        return ""
    # Keep the shops a buyer cares about: in stock now first, then cheapest now.
    series.sort(key=lambda x: (not x[2][-1][2], x[2][-1][1]))
    hidden = len(series) - CHART_MAX_SHOPS
    series = series[:CHART_MAX_SHOPS]
    for i, x in enumerate(series):
        x[1] = COLORS[i % len(COLORS)]
    allp = [p for x in series for p in x[2]]
    tmin, tmax = min(p[0] for p in allp), max(p[0] for p in allp)
    span_s = (tmax - tmin).total_seconds() or 1
    lo, hi = min(p[1] for p in allp), max(p[1] for p in allp)
    step = nice_step(max(hi - lo, hi * 0.08))
    vmin = max(0, math.floor((lo - step * 0.35) / step) * step)
    vmax = math.ceil((hi + step * 0.35) / step) * step
    VW, VH = 1000, 400

    def fx(t):          # 0..1 across the plot
        return (t - tmin).total_seconds() / span_s

    def fy(v):          # 0..1 down the plot
        return 1 - (v - vmin) / (vmax - vmin)

    def step_runs(pts):
        """[(in_stock, "M.. H.. V.."), ...]: stepped path pieces, split where stock status changes."""
        runs, cur, d = [], None, ""
        for (t, v, ins), nxt in zip(pts, pts[1:] + [None]):
            y0 = fy(v) * VH
            if cur is None:
                cur = ins
                d = (d if d.endswith(f" {y0:.1f}") else d + f"V{y0:.1f}") if d else f"M{fx(t) * VW:.1f} {y0:.1f}"
            if nxt is None:
                break
            x1 = fx(nxt[0]) * VW
            d += f"H{x1:.1f}"
            if nxt[2] == ins:
                if abs(nxt[1] - v) > 0.004:
                    d += f"V{fy(nxt[1]) * VH:.1f}"
            else:                          # stock status flips at the next check: the next piece starts right here
                runs.append((cur, d))
                cur, d = None, f"M{x1:.1f} {y0:.1f}"
        if cur is not None:
            runs.append((cur, d))
        return runs

    best = STATS[mid]["best"]
    lead = next((x for x in series if best and x[0]["id"] == best["id"]), series[0])
    grid = []
    v = vmin
    while v <= vmax + 1e-9:
        grid.append(v)
        v += step
    svg = [f'<defs><linearGradient id="cg-{mid}" x1="0" x2="0" y1="0" y2="1">'
           f'<stop offset="0" stop-color="{lead[1]}" stop-opacity=".24"/><stop offset=".85" stop-color="{lead[1]}" stop-opacity="0"/></linearGradient>'
           f'<clipPath id="cc-{mid}"><rect class="chart-reveal" x="0" y="-20" width="{VW}" height="{VH + 40}"/></clipPath></defs>']
    svg += [f'<line class="grid" x1="0" x2="{VW}" y1="{fy(g) * VH:.1f}" y2="{fy(g) * VH:.1f}"/>' for g in grid]
    lines = []
    lp = lead[2]
    area = "".join(d for _, d in step_runs(lp)).replace("M", "L")
    area = f"M{fx(lp[0][0]) * VW:.1f} {VH}" + area + f"L{fx(lp[-1][0]) * VW:.1f} {VH}Z"
    lines.append(f'<path class="area" d="{area}" fill="url(#cg-{mid})"/>')
    for i, (o, col, pts) in reversed(list(enumerate(series))):   # lead (cheapest now) drawn last, on top
        for ins, d in step_runs(pts):
            lines.append(f'<path class="ln{"" if ins else " oos"}{" lead" if o is lead[0] else ""}" data-i="{i}" d="{d}" stroke="{col}"/>')
    svg.append(f'<g clip-path="url(#cc-{mid})">{"".join(lines)}</g>')

    # HTML overlay: gridline prices, date range, "Now" dot + label, lowest-in-window marker
    days = max(1, round(span_s / 86400))
    ov = [f'<span class="gy" style="top:{fy(g) * 100:.2f}%">{chart_money(g)}</span>' for g in grid]
    ov.append(f'<span class="gx l">{esc(fmt_day(tmin))}</span><span class="gx r">{esc(fmt_day(tmax))}</span>')
    if days >= 8:   # a few dates along the bottom, so you can read when a price changed
        for k in (1, 2, 3):
            ov.append(f'<span class="gx m{" mid" if k == 2 else ""}" style="left:{k * 25}%">{esc(fmt_day(tmin + (tmax - tmin) * k / 4))}</span>')
        svg[1:1] = [f'<line class="vgrid" x1="{k * VW / 4:.1f}" x2="{k * VW / 4:.1f}" y1="0" y2="{VH}"/>' for k in (1, 2, 3)]
    lt, lv, lins = lead[2][-1]
    for o, col, pts in series:      # a small dot where every other shop's line ends (its price at the latest check)
        if o is not lead[0]:
            ov.append(f'<span class="cdot end" style="left:{fx(pts[-1][0]) * 100:.2f}%;top:{fy(pts[-1][1]) * 100:.2f}%;--c:{col}"></span>')
    now_txt = f"Now {chart_money(lv)}" if lins else f"Last {chart_money(lv)} · sold out"
    ov.append(f'<span class="cdot now" style="left:{fx(lt) * 100:.2f}%;top:{fy(lv) * 100:.2f}%;--c:{lead[1]}"></span>'
              f'<span class="ctag now" style="top:{fy(lv) * 100:.2f}%;--c:{lead[1]}">{now_txt}<small>{esc(sname(lead[0]["seller"]))}</small></span>')
    ins_pts = [(parse_t(p["t"]), to_usd(p), x[0]) for x in series for p in hist_pts(x[0]["id"]) if p.get("in_stock") and to_usd(p) is not None]   # every check, not just the change points
    low_note = ""
    if ins_pts:
        low_v = min(v for _, v, _ in ins_pts)
        low_t, _, low_o = max((p for p in ins_pts if abs(p[1] - low_v) < 0.005), key=lambda p: p[0])   # most recent time at the low
        at_low = lins and abs(lv - low_v) < 0.005
        steady = len({round(v, 2) for _, v, ok in lead[2] if ok}) == 1
        if at_low and steady:
            lead_pts = [parse_t(p["t"]) for p in hist_pts(lead[0]["id"]) if p.get("in_stock")]
            since = fmt_day(min(lead_pts)) if lead_pts else fmt_day(tmin)
            low_note = (f'<p class="chart-note"><b>Steady at {chart_money(lv)}.</b> {esc(sname(lead[0]["seller"]))} has not changed this price since '
                        f'{esc(since)}, and no shop has had it in stock for less.</p>')
        elif at_low:
            low_note = f'<p class="chart-note"><b>Now at its {days}-day low.</b> {chart_money(lv)} is the lowest in-stock price we have logged since {esc(fmt_day(tmin))}.</p>'
        else:
            left = min(max(fx(low_t) * 100, 6), 86)
            ov.append(f'<span class="cdot low" style="left:{fx(low_t) * 100:.2f}%;top:{fy(low_v) * 100:.2f}%"></span>'
                      f'<span class="ctag low" style="left:{left:.2f}%;top:{fy(low_v) * 100:.2f}%">Low {chart_money(low_v)}</span>')
            low_note = (f'<p class="chart-note">Lowest in-stock price in the last {days} days: <b>{chart_money(low_v)}</b> at '
                        f'{esc(sname(low_o["seller"]))}, last seen {esc(fmt_day(low_t))}.</p>')

    stats = ""
    if ins_pts:
        hi_v = max(v for _, v, _ in ins_pts)
        cells = [("Cheapest now", chart_money(lv) if lins else "Sold out", esc(sname(lead[0]["seller"])), "now"),
                 ("Lowest in stock", chart_money(low_v), f'{esc(sname(low_o["seller"]))} · last seen {esc(fmt_day(low_t))}', "low"),
                 ("Highest in stock", chart_money(hi_v), "across the shops below", "high"),
                 ("Tracked", f"{days} days", f"since {esc(fmt_day(tmin))}", "")]
        stats = '<dl class="pc-stats">' + "".join(f'<div class="{c}"><dt>{a}</dt><dd>{b}<small>{d}</small></dd></div>' for a, b, d, c in cells) + "</dl>"
    legend = []
    for i, (o, col, pts) in enumerate(series):
        t, v, ins = pts[-1]
        legend.append(f'<li data-i="{i}"><i style="background:{col}"></i><b>{esc(sname(o["seller"]))}</b>'
                      f'<span class="lp">{chart_money(v)}</span><span class="ls{"" if ins else " out"}">{"in stock" if ins else "sold out"}</span></li>')
    more = f'<p class="hint">Showing the {CHART_MAX_SHOPS} most useful shops. {plural(hidden, "more shop")} in the price log below.</p>' if hidden > 0 else ""
    data = {"t0": int(tmin.timestamp() * 1000), "t1": int(tmax.timestamp() * 1000), "lo": vmin, "hi": vmax,
            "s": [{"n": sname(o["seller"]), "c": col, "p": [[round(fx(t), 4), round(v, 2), int(ok)] for t, v, ok in pts]} for o, col, pts in series]}
    label = (f"Price history for {esc(SHORT[mid])} in US dollars over {days} days, {len(series)} shops. "
             f"Cheapest now: {chart_money(lv)} at {esc(sname(lead[0]['seller']))}.")
    return (f'<figure class="pchart" data-chart="{esc(json.dumps(data, separators=(",", ":")))}">{stats}'
            f'<div class="pc-plot"><svg viewBox="0 0 {VW} {VH}" preserveAspectRatio="none" role="img" aria-label="{label}">{"".join(svg)}</svg>'
            f'<div class="pc-ov" aria-hidden="true">{"".join(ov)}</div><div class="pc-tip" hidden></div></div>'
            f'<ul class="pc-legend">{"".join(legend)}</ul>'
            f'<figcaption class="hint">Solid line = in stock, dashed = sold out. Tap or hover the chart for exact prices.</figcaption>'
            f'</figure>{low_note}{more}')


def history_log_table(mid):
    rows = []
    for o in sort_offers(offers_for(mid)):
        s = hist_summary(o)
        if not s:
            continue
        rng = money(s["lo"], s["cur"]) if s["lo"] == s["hi"] else f'{money(s["lo"], s["cur"])} – {money(s["hi"], s["cur"])}'
        rows.append(f'<tr><td>{esc(sname(o["seller"]))}</td><td>{esc(fmt_day(s["first"]))}</td><td class="num">{s["n"]}</td><td class="num">{rng}</td><td class="num">{s["n_in"]} of {s["n"]}</td></tr>')
    if not rows:
        return ""
    return ('<div class="tablewrap"><table><thead><tr><th>Seller</th><th>Tracking since</th><th class="num">Data points logged</th><th class="num">Price range logged</th><th class="num">In stock at</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


HIST_NOTE = '<p class="hint">Euro prices are shown in dollars at the latest exchange rate.</p>'


# ---- signup form ---------------------------------------------------------------------------
def signup_html(default_model="any"):
    if not SIGNUP_ENABLED:
        return ""
    opts = '<option value="any">Any miner</option>' + "".join(
        f'<option value="{esc(m)}"{" selected" if m == default_model else ""}>{esc(MODELS[m]["name"])}</option>' for m in TRACKED)
    return f"""<section id="alerts" aria-labelledby="h-alerts">
<h2 id="h-alerts">Get an email when the price drops</h2>
<p class="lede">Pick a miner and your price. We email you once it's in stock at or under it.</p>
<form id="signup" class="signup" novalidate>
  <div class="row">
    <label>Email <input type="email" id="email" name="email" autocomplete="email" placeholder="you@example.com" maxlength="254" required></label>
    <label>Miner <select id="alertModel" name="model">{opts}</select></label>
    <label>My price (USD) <input type="number" min="1" max="100000" step="1" id="alertPrice" name="target_price" placeholder="e.g. 120" inputmode="numeric" required></label>
  </div>
  <div style="position:absolute;left:-9999px" aria-hidden="true"><label>Website <input type="text" id="website" name="website" tabindex="-1" autocomplete="off"></label></div>
  <div class="row signup-actions"><div id="turnstile" class="turnstile-slot"></div><button type="submit" id="signupBtn">Email me when it drops</button></div>
  <p class="hint">Free. You'll get one email to confirm first. No spam, never sold, unsubscribe in one click.</p>
  <p class="hint" id="signupMsg" role="status" aria-live="polite"></p>
  <noscript><p class="hint">The sign-up form needs JavaScript for its bot check.</p></noscript>
</form>
</section>"""


SIGNUP_SCRIPTS = (f'<script>window.RADAR_SIGNUP={json.dumps({"workerUrl": WORKER_URL, "sitekey": TURNSTILE_SITEKEY})};</script>\n<script src="/signup.js" defer></script>'
                  if SIGNUP_ENABLED else "")
SIGNUP_PROMPT_SCRIPT = '<script src="/signup-prompt.js" defer></script>\n' if SIGNUP_ENABLED else ""


# ---------------------------------------------------------------------------------------------
# MODEL PAGES
# ---------------------------------------------------------------------------------------------
def related_compare(mid):
    return [(a, b) for a, b in BUILT_PAIRS if mid in (a, b)]


def model_a(mid, inner):
    """Link to a model page only when today's data builds it (old newsletter issues name models that may have no listings now)."""
    return f'<a href="/models/{mid}/">{inner}</a>' if mid in TRACKED else inner


def seller_a(sid):
    """Shop name, linked to its page only when that page is built."""
    name = esc(sname(sid))
    return f'<a href="/sellers/{sid}/">{name}</a>' if sid in BUILT_SELLERS else name


def compare_url(a, b):
    return f"/compare/{a}-vs-{b}/"


def compare_label(a, b):
    return f"{SHORT[a]} vs {SHORT[b]}"


def model_history_rows(mid):
    """Daily cheapest logged USD price for a model, from the SQLite price history."""
    db = SITE / "prices.db"
    if not db.exists():
        return []
    con = _sqlite3.connect(db)
    try:
        return con.execute(
            """SELECT s.day, MIN(s.price_usd), MAX(s.in_stock)
               FROM price_snapshots s JOIN offers o ON o.id = s.offer_id
               WHERE o.miner_id = ? AND s.price_usd IS NOT NULL
               GROUP BY s.day ORDER BY s.day""",
            (mid,),
        ).fetchall()
    finally:
        con.close()


def axeos_setup_note(mid):
    ax = next((b for b in AXEOS_BOARDS if b[0] == mid), None)
    if not ax:
        return ""
    exp = axeos_expected_ghs(ax[3], ax[5], ax[6])
    return (f"Setup: this board runs AxeOS. At stock settings ({ax[3]} MHz) the firmware expects about {fmt_ghs(exp)}. "
            f'It needs {ax[8]} V power. See <a href="{SETUP_GUIDE_PATH}">the first-hour setup checklist</a> and '
            f'<a href="{NORMAL_GUIDE_PATH}">whether the hashrate is normal</a>.')


def build_model_page(mid):
    m, st, cp = MODELS[mid], STATS[mid], MODEL_COPY[mid]
    short = SHORT[mid]
    home = is_home(mid)
    path = f"/models/{mid}/"
    best, low = st["best"], st["low_any"]
    n_in = len(st["in_stock"])
    day = fmt_day(GEN)
    trail = model_trail(mid, short, path)
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder")]

    if not best and pre and low and low["stock_status"] in ("preorder", "backorder"):
        head = (f'<strong>Not in stock right now; {esc(STATUS[low["stock_status"]].lower())} only.</strong> Lowest listed: {money(usd(low))} at {esc(sname(low["seller"]))}.'
                + (f' {esc(low["ship_note"])}.' if low.get("ship_note") else "") + " Set an alert below and we'll tell you when it's in stock.")
        title = f"{short} price: {money(usd(low))} {STATUS[low['stock_status']].lower()} ({day}) | Bitaxe Radar"
        desc = (f"{short} at {plural(st['sellers'], 'seller')}: {STATUS[low['stock_status']].lower()} from {money(usd(low))} at {sname(low['seller'])}, not in stock yet. "
                f"Specs, heat output, running cost and stock alerts. Updated {day}.")
    elif best:
        head = (f'In stock at {n_in} of {plural(st["sellers"], "shop")}. Cheapest right now: <strong>{money(usd(best))}</strong> at {esc(sname(best["seller"]))}.')
        title = f"{short} price: {money(usd(best))} in stock ({day}) | Bitaxe Radar"
        desc = (f"{short} prices at {plural(st['sellers'], 'seller')}: cheapest in stock {money(usd(best))} at {sname(best['seller'])}, "
                f"listed {money(usd(low))}–{money(usd(st['high_any']))}. Stock, price log, running cost. Updated {day}.")
    else:
        head = (f'<strong>Sold out everywhere we check right now.</strong> Lowest listed price: {money(usd(low))} at {esc(sname(low["seller"]))} ({esc(STATUS[low["stock_status"]].lower())}). Set an alert below and we\'ll tell you when it\'s back.')
        title = f"{short} price: sold out or pre-order only ({day}) | Bitaxe Radar"
        desc = (f"{short} at {plural(st['sellers'], 'seller')}: none has it in stock at the last check ({day}). "
                f"Lowest listed {money(usd(low))} at {sname(low['seller'])}. Stock status, price log and price alerts.")

    if len(desc) > 158:      # long names: drop the trailing sentence rather than truncate mid-word
        desc = desc.rsplit(". ", 1)[0] + "."
    avail_note = ""
    if best and low and low["id"] != best["id"] and not in_stock(low):
        avail_note = (f'<p class="avail">Listed cheaper at {esc(sname(low["seller"]))} ({money(usd(low))}), but it\'s {esc(STATUS[low["stock_status"]].lower())}.</p>')

    offers_html = offers_table(sort_offers(st["offers"]), best_id=best["id"] if best else None, slim=True)

    per_th = st["per_th"]
    rows = [("Hashrate", f"≈ {m['hashrate_ths']:g} TH/s (seller-stated)"),
            ("Power", f"≈ {m['watts']:g} W (seller-stated)"),
            ("Efficiency", f"≈ {jth(mid):.1f} J/TH · {ordinal(EFF_RANK[mid])} best of {RANK_N[mid]}" + (" home miners" if home else "")),
            (("Type", m["kind"]) if home else ("Chip", m["chip"])),
            ("Price per TH/s", (f"{money(per_th)} · {ordinal(PTH_RANK[mid])} cheapest of {PTH_N[mid]} · {price_check(mid)[1]}") if per_th else "n/a, none in stock"),
            ("Energy", f"≈ {kwh_year(mid):,.0f} kWh a year if run 24/7")]
    if home:
        hw = m.get("heat_watts", m["watts"])
        rows.insert(2, ("Heat output", f"≈ {btu(hw):,.0f} BTU/h at full power (≈ {hw:,g} W of heat" + (", including non-mining heat)" if "heat_watts" in m else ")")))
    spec_tbl = '<div class="tablewrap"><table><tbody>' + "".join(f'<tr><th scope="row">{esc(k)}</th><td>{esc(v)}</td></tr>' for k, v in rows) + "</tbody></table></div>"
    kwh = kwh_year(mid)
    elec_tbl = ('<div class="tablewrap"><table><thead><tr><th>Power price</th>' + "".join(f'<th class="num">${r:.2f}/kWh</th>' for r in ELEC_RATES) + "</tr></thead>"
                f'<tbody><tr><th scope="row">Cost per year, 24/7</th>{"".join(f"<td class=num>${kwh * r:,.0f}</td>" for r in ELEC_RATES)}</tr></tbody></table></div>')
    spec_note = (f'<p class="hint">{esc(m["note"])}. Running cost assumes full power 24/7; heater miners usually cycle with a thermostat, so real use is often lower.</p>' if home else
                 f'<p class="hint">{esc(m["note"])}. Want your own rate? Use the <a href="/faq/#cost">power-cost calculator</a>.</p>')

    yrs = lottery_years(mid)
    rel_c = related_compare(mid)
    rel_links = "".join(f'<li><a href="{compare_url(a, b)}">{esc(compare_label(a, b))}</a></li>' for a, b in rel_c)
    others = [x for x in TRACKED if x != mid and x not in NOINDEX_MODELS and cat(x) == cat(mid)][:6]
    other_links = "".join(f'<li><a href="/models/{x}/">{esc(SHORT[x])}' + (f' <span class="hint">from {money(usd(STATS[x]["best"]))}</span>' if STATS[x]["best"] else ' <span class="hint">sold out</span>') + "</a></li>" for x in others)

    chart = chart_svg(mid)
    log = history_log_table(mid)
    firsts = [h["first"] for o in st["offers"] for h in [hist_summary(o)] if h]
    first_day = min(firsts) if firsts else None
    since = f'<p class="hint">Tracking since {esc(fmt_day(first_day))}.</p>' if first_day else ""
    if chart or log:
        hist_html = since + chart + (f'<details class="more"><summary>Price log by shop</summary>{log}{HIST_NOTE}</details>' if log else "")
    else:
        hist_html = "<p>No history yet for this model.</p>"

    faq = []
    if best:
        a1 = (f"At our last check ({fmt_time(st['checked'])}) the cheapest in-stock listing was {money(usd(best))} at {sname(best['seller'])}"
              + (f", from {money(best['price'], best['currency'])}" if best["currency"] != "USD" else "") + ". Prices exclude shipping and tax, and bundles differ, so check the details line.")
    else:
        a1 = f"Nothing is in stock at the shops we check right now. The lowest listed price is {money(usd(low))} at {sname(low['seller'])}, which is {STATUS[low['stock_status']].lower()}."
    faq.append((f"What is the cheapest {short} right now?", a1, False))
    stock_lines = "; ".join(f"{sname(o['seller'])}: {STATUS[o['stock_status']].lower()}" for o in sort_offers(st["offers"]))
    faq.append((f"Is the {short} in stock?", f"At the last check: {stock_lines}. Stock changes fast, so confirm on the shop's page.", False))
    faq.append((f"How much electricity does the {short} use?",
                f"Sellers state about {m['watts']:g} W, roughly {kwh:,.0f} kWh a year if it runs 24/7. At $0.10, $0.15 and $0.25 per kWh that's about ${kwh * 0.10:,.0f}, ${kwh * 0.15:,.0f} and ${kwh * 0.25:,.0f} a year.", False))
    ax = next((b for b in AXEOS_BOARDS if b[0] == mid), None)
    if ax:
        exp = axeos_expected_ghs(ax[3], ax[5], ax[6])
        faq.append((f"What hashrate is normal for a {short}?",
                    f"At stock settings ({ax[3]} MHz) the AxeOS firmware expects about {fmt_ghs(exp)}, and its self-test passes from about {fmt_ghs(exp * ax[7])}. "
                    "Read the 10-minute average, not the live number. "
                    f'<a href="{NORMAL_GUIDE_PATH}">Is my Bitaxe normal?</a>', True))
    if home:
        hw = m.get("heat_watts", m["watts"])
        faq.append((f"How much heat does the {short} give off?",
                    f"Almost all the electricity a miner uses comes out as heat, like an electric space heater. At full power that's about {hw:,g} W, or roughly {btu(hw):,.0f} BTU per hour"
                    + (f", of which about {m['watts']:g} W comes from mining." if "heat_watts" in m else ".")
                    + ' <a href="/guides/how-heater-miners-work/">How heater miners work</a>.', True))
        faq.append((f"Will the {short} pay for its electricity?",
                    "Usually not all of it, and nothing is guaranteed. Pointed at a mining pool, it earns small, steady amounts of bitcoin that can offset part of the power bill. "
                    "How much depends on Bitcoin's price, the network's total hashrate and your electricity rate, and all three change. Pointed at solo mining, it's a lottery ticket for a whole block. "
                    '<a href="/guides/solo-vs-pool-mining/">Solo vs pool, explained</a>.', True))
    else:
      faq.append((f"Can a {short} make money?",
                f"Almost certainly not. It's a solo \"lottery\" miner: it either finds a whole Bitcoin block (a huge reward) or nothing. As a rough illustration, on a {NETWORK_EH_ILLUSTRATION:,} EH/s network it would find a block about once every {sig2(yrs)} years on average, while electricity costs money every year. Buy it as a hobby, not an investment.", False))
    faq.append((f"How do I get told when the {short} price drops?",
                "Use the alert form on this page: pick your price and we email you once it's in stock at or under it. Free, and you can unsubscribe in one click.", False))
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{a if raw else esc(a)}</p></details>" for q, a, raw in faq)

    check_html = "".join(f"<li>{esc(c)}</li>" for c in cp["check"])
    cheap_bar = cheapest_in_stock_bar(mid, st, best)
    body = f"""<article>
<header class="model-head">
<div class="model-head-copy">
<h1>{esc(short)}</h1>
{variant_switcher(mid)}
<p class="meta">≈{(model_hashrate_ths(m) or m['hashrate_ths']):g} TH/s · ≈{m['watts']:,g} W{f" mining ({m['heat_watts']:,g} W total heat)" if m.get('heat_watts') else ""} · {esc(m['kind'] if home else m['chip'])}{f" · {fmt_pth(per_th)}" if per_th else " · –/TH"} · checked {tag_time(st['checked'])}</p>
<p class="chips">{outlet_chip(mid)}{noise_chip(mid)}</p>{cat_tags(mid)}
</div>
<figure class="model-photo compact{"" if mid in MODEL_IMG else " placeholder"}">{model_img(mid, lazy=False)}</figure>
</header>
{aff_note_for(st["offers"])}
<section class="compare-shops" aria-labelledby="h-offers"><h2 id="h-offers">Compare prices by shop</h2>
{cheap_bar}
{avail_note}
{offers_html}
{before_buy_strip(mid)}
<p class="hint">Before shipping and tax. Each row shows a shipping note and, when the shop stated it, where that shop ships from. Shop info opens that shop's page. Euro and Canadian-dollar prices are converted to US dollars as an estimate. Updated every 6 hours.</p></section>
{SPONSOR_SLOT}
<section class="hist-pair" aria-labelledby="h-hist"><div class="hist-main"><h2 id="h-hist">Price history</h2>{hist_html}</div>
{historical_lows_box(mid)}</section>
{earn_box(mid)}{solo_win_html(mid) if mid in SOLO_SET else ''}
{signup_html(mid)}
<section aria-labelledby="h-about"><h2 id="h-about">Good to know</h2>
<details><summary>About the {esc(short)}</summary><p>{esc(cp['intro'])}</p><p><strong>Best for:</strong> {esc(cp['who'])}</p></details>
<details><summary>Check before you buy</summary><ul>{check_html}</ul></details>
<details><summary>Specs and running cost</summary>{spec_tbl}<br>{elec_tbl}{spec_note}</details>
</section>
{model_unique.unique_html(mid, models=MODELS, stats=STATS, short=SHORT, tracked=[x for x in TRACKED if x not in NOINDEX_MODELS],
    noise=NOISE, jth=jth, usd=usd, money=money, esc=esc, compare_url=compare_url, built_pairs=BUILT_PAIRS,
    history=model_history_rows(mid), axeos_note=axeos_setup_note(mid),
    solar_href="/guides/solar-bitcoin-mining/", heat_href="/heat-calculator/", who=cp["who"])}
<section aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>{faq_html}</section>
<section aria-labelledby="h-more"><h2 id="h-more">Keep comparing</h2>
<p><a class="btn ghost sm" href="/compare/?a={mid}#pick">⇄ Compare {esc(SHORT[mid])} with any miner</a></p>
{'<ul class="links">' + rel_links + "</ul>" if rel_links else ""}
<ul class="links">{other_links}</ul>
{'<p><a href="/heater-miners/">Heater miners</a> · <a href="/pool-miners/">Best for pool mining</a> · <a href="/guides/how-heater-miners-work/">How heater miners work</a> · <a href="/guides/solar-bitcoin-mining/">Can solar power a Bitcoin miner?</a> · <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a></p>' if home else f'<p><a href="/guides/solar-bitcoin-mining/">{esc(short)} on solar power</a> · <a href="/solo-miners/">Solo miners</a> · <a href="/price-per-th/">{esc(short)} price per TH/s</a></p>'}</section>
</article>"""

    offer_ld = []
    for o in sort_offers(st["offers"]):
        offer_ld.append({"@type": "Offer", "url": o["url"], "price": f'{o["price"]:.2f}', "priceCurrency": o["currency"],
                         "availability": AVAIL.get(o["stock_status"], "https://schema.org/OutOfStock"),
                         "seller": {"@type": "Organization", "name": sname(o["seller"]), "url": SELLERS[o["seller"]]["url"]}})
    product = {"@context": "https://schema.org", "@type": "Product", "name": m["name"],
               "description": shorten(cp["intro"], 300), "url": BASE + path}
    if mid in MODEL_IMG:
        w, h, alt = MODEL_IMG[mid]
        product["image"] = {"@type": "ImageObject", "url": f"{BASE}/img/models/{mid}.webp",
                            "width": w, "height": h, "caption": alt}
    if m.get("maker"):
        product["brand"] = {"@type": "Brand", "name": m["maker"]}
    if best:
        ins_prices = [usd(o) for o in st["in_stock"] if usd(o) is not None]
        product["offers"] = {"@type": "AggregateOffer", "priceCurrency": "USD", "lowPrice": f"{min(ins_prices):.2f}", "highPrice": f"{max(ins_prices):.2f}",
                             "offerCount": len(offer_ld), "offers": offer_ld}
    else:
        product["offers"] = offer_ld
    layout(path, title, desc, body, crumbs=trail, jsonld=[product], noindex=mid in NOINDEX_MODELS, scripts=SIGNUP_SCRIPTS)


# ---------------------------------------------------------------------------------------------
# COMPARE PAGES
# ---------------------------------------------------------------------------------------------
def ratio_text(hi, lo):
    r = hi / lo
    return f"{r:.1f}× the hashrate" if r >= 1.05 else "about the same hashrate"


def build_compare_page(a, b):
    sa, sb = SHORT[a], SHORT[b]
    ma, mb, ta, tb = MODELS[a], MODELS[b], STATS[a], STATS[b]
    cc = COMPARE_COPY[(a, b)]
    path = compare_url(a, b)
    trail = [("Home", "/"), (compare_label(a, b), path)]
    ba, bb = ta["best"], tb["best"]
    lines = []
    if ba and bb:
        pa, pb = usd(ba), usd(bb)
        if pa <= pb:
            lines.append(f"<strong>Price:</strong> the cheapest in-stock {esc(sa)} is {money(pa)} ({esc(sname(ba['seller']))}); the cheapest in-stock {esc(sb)} is {money(pb)} ({esc(sname(bb['seller']))}), {money(pb - pa)} more ({pb / pa:.1f}×).")
        else:
            lines.append(f"<strong>Price:</strong> the cheapest in-stock {esc(sb)} is {money(pb)} ({esc(sname(bb['seller']))}), {money(pa - pb)} less than the cheapest in-stock {esc(sa)} at {money(pa)} ({esc(sname(ba['seller']))}).")
    else:
        for s, t in ((sa, ta), (sb, tb)):
            if not t["best"]:
                lo = t["low_any"]
                lines.append(f"<strong>{esc(s)}:</strong> not in stock at any tracked seller at the last check (lowest listed {money(usd(lo))}, {esc(STATUS[lo['stock_status']].lower())}).")
    hi_m, lo_m = (a, b) if ma["hashrate_ths"] >= mb["hashrate_ths"] else (b, a)
    lines.append(f"<strong>Hashrate:</strong> {esc(SHORT[hi_m])} states ≈{MODELS[hi_m]['hashrate_ths']:g} TH/s versus ≈{MODELS[lo_m]['hashrate_ths']:g} TH/s for {esc(SHORT[lo_m])} ({ratio_text(MODELS[hi_m]['hashrate_ths'], MODELS[lo_m]['hashrate_ths'])} on paper).")
    ea, eb = jth(a), jth(b)
    if abs(ea - eb) / max(ea, eb) > 0.05:
        better = a if ea < eb else b
        lines.append(f"<strong>Efficiency:</strong> {esc(sa)} ≈{ea:.1f} J/TH, {esc(sb)} ≈{eb:.1f} J/TH, so the {esc(SHORT[better])} gets more hashrate per watt (lower is better).")
    else:
        lines.append(f"<strong>Efficiency:</strong> {esc(sa)} ≈{ea:.1f} J/TH, {esc(sb)} ≈{eb:.1f} J/TH: effectively the same (lower is better).")
    if ta["per_th"] and tb["per_th"]:
        cheaper = a if ta["per_th"] < tb["per_th"] else b
        lines.append(f"<strong>Price per TH/s:</strong> {esc(sa)} {money(ta['per_th'])}, {esc(sb)} {money(tb['per_th'])} at their cheapest in-stock prices; the {esc(SHORT[cheaper])} is the better value per stated TH/s.")
    lines.append(f"<strong>Running cost:</strong> about ${kwh_year(a) * 0.15:,.0f} a year for the {esc(sa)} versus ${kwh_year(b) * 0.15:,.0f} for the {esc(sb)} at an assumed $0.15/kWh, running 24/7.")

    def col(mid, t):
        b_ = t["best"]
        return [f'<a href="/models/{mid}/">{esc(SHORT[mid])}</a>', esc(MODELS[mid].get("chip") or "not stated by the maker"), f"≈ {MODELS[mid]['hashrate_ths']:g} TH/s", f"≈ {MODELS[mid]['watts']:g} W", f"≈ {jth(mid):.1f} J/TH",
                (money(usd(b_)) + f" ({esc(sname(b_['seller']))})") if b_ else "none in stock",
                money(t["per_th"]) if t["per_th"] else "n/a",
                f"${kwh_year(mid) * 0.15:,.0f}", f"{len(t['in_stock'])} of {t['sellers']}"]
    labels = ["", "Chip", "Stated hashrate", "Stated power", "Efficiency", "Cheapest in stock", "Price per TH/s", "Yearly electricity at $0.15/kWh", "Sellers with stock"]
    ca, cb = col(a, ta), col(b, tb)
    tbl = '<div class="tablewrap"><table class="cmp"><thead><tr><th></th><th>' + ca[0] + "</th><th>" + cb[0] + "</th></tr></thead><tbody>" + "".join(
        f'<tr><th scope="row">{labels[i]}</th><td>{ca[i]}</td><td>{cb[i]}</td></tr>' for i in range(1, len(labels))) + "</tbody></table></div>"

    def best_block(mid, t):
        if not t["best"]:
            return f'<p>No in-stock listing for {esc(SHORT[mid])} at the last check. <a href="/models/{mid}/">See all listings</a>.</p>'
        top = sort_offers(t["offers"])[:3]
        return offers_table(top, best_id=t["best"]["id"]) + f'<p class="hint"><a href="/models/{mid}/">All {len(t["offers"])} listings and history for the {esc(SHORT[mid])}</a></p>'

    olinks = "".join(f'<li><a href="{compare_url(*p)}">{esc(compare_label(*p))}</a></li>' for p in BUILT_PAIRS if p != (a, b))
    price_bit = f"in stock from {money(usd(ba))} vs {money(usd(bb))}" if ba and bb else "prices, stock and running cost"
    title = f"{sa} vs {sb}: price, hashrate, power cost ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = f"{sa} vs {sb}: {price_bit}, {ma['hashrate_ths']:g} vs {mb['hashrate_ths']:g} TH/s stated, {ea:.1f} vs {eb:.1f} J/TH, yearly electricity cost. Updated {fmt_day(GEN)}."
    body = f"""<article>
<header class="hero"><h1>{esc(sa)} vs {esc(sb)}</h1>
<p class="lede">{esc(cc['angle'])}</p>
<p class="meta">Prices checked {tag_time(max(ta['checked'], tb['checked']))}</p></header>
<section aria-labelledby="h-v"><h2 id="h-v">The numbers, in plain words</h2><ul>{"".join(f"<li>{x}</li>" for x in lines)}</ul>
<p class="hint">Hashrate and power are seller-stated. More hashrate raises your lottery odds, but they stay tiny either way.</p></section>
<section aria-labelledby="h-t"><h2 id="h-t">Side by side</h2>{tbl}</section>
<section aria-labelledby="h-w"><h2 id="h-w">Which one fits you?</h2>
<p><strong>Pick the {esc(sa)} if</strong> {esc(cc['a_for'])}</p>
<p><strong>Pick the {esc(sb)} if</strong> {esc(cc['b_for'])}</p>
<p class="hint">Neither is an income source: solo mining is a lottery.</p></section>
<section aria-labelledby="h-a"><h2 id="h-a">Where to buy the {esc(sa)}</h2>{aff_note_for(ta["offers"] + tb["offers"])}{best_block(a, ta)}</section>
<section aria-labelledby="h-b"><h2 id="h-b">Where to buy the {esc(sb)}</h2>{best_block(b, tb)}</section>
<section aria-labelledby="h-al"><h2 id="h-al">Price alerts</h2><p>Want a nudge when one of them drops? Use the form on the <a href="/models/{a}/#alerts">{esc(sa)} page</a> or the <a href="/models/{b}/#alerts">{esc(sb)} page</a>.</p></section>
<section><h2>More comparisons</h2><ul class="links">{olinks}</ul></section>
</article>"""
    # Compare pages are articles about two miners, not products for sale. Nested Product nodes without
    # offers or reviews made Search Console treat them as failed Product snippets.
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": f"{sa} vs {sb}", "url": BASE + path,
          "dateModified": BUILD_DAY, "about": [{"@type": "Thing", "name": MODELS[a]["name"], "url": BASE + f"/models/{a}/"},
                                               {"@type": "Thing", "name": MODELS[b]["name"], "url": BASE + f"/models/{b}/"}]}
    layout(path, title, desc, body, crumbs=trail, jsonld=[ld])


# ---------------------------------------------------------------------------------------------
# SELLER PAGES
# ---------------------------------------------------------------------------------------------
def build_seller_page(sid):
    s, cp = SELLERS[sid], SELLER_COPY[sid]
    offs = sorted([o for o in OFFERS if o["seller"] == sid], key=lambda o: list(MODELS).index(o["model"]))
    path = f"/sellers/{sid}/"
    n_in = sum(1 for o in offs if in_stock(o))
    aff = aff_param(sid)
    trail = [("Home", "/"), ("Shops", "/sellers/"), (s["name"], path)]
    rows = []
    for o in offs:
        ins = sorted(STATS[o["model"]]["in_stock"], key=usd)
        rank = ""
        if in_stock(o) and len(ins) > 1:
            rank = f"{ordinal([x['id'] for x in ins].index(o['id']) + 1)} cheapest of {len(ins)} in-stock listings"
        elif in_stock(o):
            rank = "only in-stock listing"
        cur = money(o["price"], o["currency"]) + (f' <span class="cfg">≈ {money(usd(o))}</span>' if o["currency"] != "USD" else "")
        rows.append(f'<tr><td><a href="/models/{o["model"]}/">{esc(SHORT[o["model"]])}</a></td><td class="num">{cur}</td><td>{badge(o["stock_status"])}</td><td class="cfg">{esc(rank) or "–"}</td><td class="cfg">{tag_time(o["checked_at"])}</td><td>{offer_link(o, "View ↗")}</td></tr>')
    tbl = ('<div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Price</th><th>Stock</th><th>Versus other shops</th><th>Checked</th><th><span class="sr">Buy</span></th></tr></thead>'
           f'<tbody>{"".join(rows)}</tbody></table></div>')
    log_rows = []
    for o in offs:
        hs = hist_summary(o)
        if hs:
            rng = money(hs["lo"], hs["cur"]) if hs["lo"] == hs["hi"] else f'{money(hs["lo"], hs["cur"])} – {money(hs["hi"], hs["cur"])}'
            log_rows.append(f'<tr><td>{esc(SHORT[o["model"]])}</td><td>{esc(fmt_day(hs["first"]))}</td><td class="num">{hs["n"]}</td><td class="num">{rng}</td><td class="num">{hs["n_in"]} of {hs["n"]}</td></tr>')
    log = ('<div class="tablewrap"><table><thead><tr><th>Model</th><th>Tracking since</th><th class="num">Data points</th><th class="num">Price range logged</th><th class="num">In stock at</th></tr></thead>'
           f'<tbody>{"".join(log_rows)}</tbody></table></div>') + HIST_NOTE
    cheapest_cnt = sum(1 for o in offs if in_stock(o) and STATS[o["model"]]["best"]["id"] == o["id"])
    summary = (f"We track {plural(len(offs), 'model')} at {esc(s['name'])}; {n_in} {'is' if n_in == 1 else 'are'} in stock right now"
               + (f", and {cheapest_cnt} of {'it' if n_in == 1 else 'those'} {'is' if cheapest_cnt == 1 else 'are'} the cheapest in-stock price we see for {'that model' if cheapest_cnt == 1 else 'those models'}." if cheapest_cnt else "."))
    aff_txt = (f'<p class="hint">Links to {esc(s["name"])} are affiliate links: if you buy after clicking, we may earn a commission at no extra cost to you. It never changes how we rank prices.</p>'
               if aff else "")
    notes = "".join(f"<li>{esc(n)}</li>" for n in cp["notes"])
    src = SELLER_FACTS.get(sid, {}).get("src")
    src_txt = f'<p class="hint">Source: <a href="{esc(src)}" rel="nofollow noopener" target="_blank">{esc(s["name"])} policy page</a>.</p>' if src else ""
    unverified = '<p class="hint">Check the shop\'s own shipping, warranty and return pages before you pay.</p>'
    kind_txt = "heater and home miners" if all(is_home(o["model"]) for o in offs) else ("Bitaxe-family and home miners" if any(is_home(o["model"]) for o in offs) else "Bitaxe-family miners")
    title = f"{s['name']} miner prices and stock ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = f"{s['name']}: {len(offs)} {kind_txt} tracked, {n_in} in stock now ({cp['region']}). Prices, stock, price log and buying notes."
    body = f"""<article>
<header class="hero"><h1>{esc(s['name'])}: prices and stock</h1><p class="lede">{esc(cp['about'])}</p>
<p class="meta">{summary}</p></header>
<section aria-labelledby="h-p"><h2 id="h-p">What {esc(s['name'])} has right now</h2>{aff_note_for(offs)}{tbl}
<p class="hint">Store: {store_link(sid)}. Prices are before shipping and tax.</p></section>
<section aria-labelledby="h-f"><h2 id="h-f">Shop facts</h2>{facts_table([sid])}{src_txt}{FACTS_NOTE}</section>
<section aria-labelledby="h-n"><h2 id="h-n">Good to know</h2><ul>{notes}</ul>{unverified}{aff_txt}</section>
<section aria-labelledby="h-l"><h2 id="h-l">Price log</h2><details class="more"><summary>Show price log</summary>{log}</details></section>
<section><h2>See also</h2><ul class="links"><li><a href="/miners/">All home miners</a></li><li><a href="/where-to-buy-bitaxe/">Where to buy a Bitaxe</a></li><li><a href="/in-stock/">Everything in stock</a></li><li><a href="/deals/">Best deals</a></li></ul></section>
</article>"""
    ld = {"@context": "https://schema.org", "@type": "WebPage", "name": f"{s['name']} prices and stock", "url": BASE + path,
          "dateModified": latest["generated_at"], "about": {"@type": "Organization", "name": s["name"], "url": s["url"]}}
    layout(path, title, desc, body, crumbs=trail, jsonld=[ld])


# ---------------------------------------------------------------------------------------------
# HUB PAGES
# ---------------------------------------------------------------------------------------------
def itemlist(name, items):
    return {"@context": "https://schema.org", "@type": "ItemList", "name": name,
            "itemListElement": [{"@type": "ListItem", "position": i + 1, "url": BASE + p, "name": n} for i, (n, p) in enumerate(items)]}


def model_summary_table(models, *, usd_only=False):
    rows = []
    for mid in models:
        st = STATS[mid]
        b = st["best_usd"] if usd_only else st["best"]
        if b:
            price = money(usd(b)) + ("" if b["currency"] == "USD" else ' <span class="cfg">(converted)</span>')
            seller = seller_a(b["seller"])
        else:
            price, seller = '<span class="stale">none in stock</span>', "–"
        rows.append(f'<tr><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a></td><td class="num">{price}</td><td>{seller}</td>'
                    f'<td class="num">{len(st["in_stock"])} of {st["sellers"]}</td><td class="cfg">≈{MODELS[mid]["hashrate_ths"]:g} TH/s · ≈{MODELS[mid]["watts"]:g} W</td></tr>')
    return ('<div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Cheapest in stock</th><th>Seller</th><th class="num">Sellers with stock</th><th>Stated spec</th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


CURRENT_MODELS = [m for m in CORE_TRACKED if m not in NOINDEX_MODELS]
N_MODELS = len([m for m in TRACKED if m not in NOINDEX_MODELS])   # the one model count shown anywhere on the site
# One counting rule for every page (homepage, All miners, In stock, Shops, About): listings are the offers for the
# N_MODELS current models (older noindex models are left out, like on All miners), and a shop counts when it has at
# least one listing in today's data. A shop with nothing listed today (e.g. Bitaxe.de between restocks) isn't counted.
COUNTED_OFFERS = [o for o in OFFERS if o["model"] in LIVE_TRACKED]
COUNTED_IN_STOCK = [o for o in COUNTED_OFFERS if in_stock(o)]
COUNTED_SELLERS = [sid for sid in SELLERS if sid in BUILT_SELLERS]
N_SHOPS = len(COUNTED_SELLERS)


TRUSTED_AFF_SELLERS = ("solosatoshi", "bitaxede", "powermining")   # tracked shops with affiliate codes, linked from the unknown-shop box


def unknown_shop_box():
    """'Buying on AliExpress or from an unknown shop' box for /where-to-buy-bitaxe/ (from r/BitAxe questions, Nov 2026).
    Facts only: never names or accuses a specific shop. Ends with today's cheapest in-stock Gamma at a shop we track."""
    g = STATS["bitaxe-gamma"]
    pick = g["best_usd"] or g["best"]
    if pick:
        p = money(pick["price"], pick["currency"]) + (f" (≈ {money(usd(pick))})" if pick["currency"] != "USD" and usd(pick) is not None else "")
        psu = " with a power supply" if psu_included(pick) else ""
        cheapest = (f'<div class="buybox-pick"><p><strong>Or buy from a seller we track.</strong> Cheapest Bitaxe Gamma in stock today: '
                    f'<strong>{p}</strong>{psu} at {esc(sname(pick["seller"]))}.</p>{offer_link(pick, "Go to " + sname(pick["seller"]) + " ↗")}</div>')
    else:
        cheapest = ('<div class="buybox-pick"><p><strong>Or buy from a seller we track.</strong> No tracked shop has a Bitaxe Gamma in stock at the last check; '
                    'see the <a href="/models/bitaxe-gamma/">Gamma page</a> for pre-orders.</p></div>')
    shops = [sid for sid in TRUSTED_AFF_SELLERS if sid in SELLERS]
    parts = [f'{esc(sname(sid))} ({store_link(sid)})' for sid in shops]
    shop_line = ('<p class="hint">Shops we check every 6 hours include ' + (", ".join(parts[:-1]) + " and " + parts[-1] if len(parts) > 1 else "".join(parts))
                 + '. See <a href="#h-s">all shops we check</a>.</p>') if shops else ""
    return f"""<section class="buybox" aria-labelledby="h-ali"><h2 id="h-ali">Buying a Bitaxe on AliExpress or from an unknown shop</h2>
<p>Bitaxe is an open-source hardware project, so anyone can build and sell the boards. Words like <em>"official"</em> or <em>"global"</em> in a store name don't mean the store is connected to the Bitaxe project. Judge the listing, not the store name.</p>
<p><strong>Check these before you pay:</strong></p>
<ul>
<li><strong>Exact model and board revision.</strong> For example "Bitaxe Gamma 601" or "NerdQaxe++ Rev 6.1". A listing that only says "Bitaxe miner" could be anything.</li>
<li><strong>ASIC chip.</strong> The listing should name it (BM1370 for a Gamma). See <a href="/guides/bitaxe-chips/">Bitaxe chips compared</a>.</li>
<li><strong>Power supply: included, and which voltage.</strong> Gamma-class boards take <strong>5V</strong> through a barrel plug; NerdQaxe-class boards take <strong>12V</strong> through an XT30 plug. The wrong one won't run or can damage the board. See <a href="/guides/bitaxe-power-supply/">which power supply a Bitaxe needs</a>.</li>
<li><strong>Return terms.</strong> Who pays return shipping if it arrives dead, and how long you have to report it.</li>
<li><strong>Shipping time and import fees.</strong> Overseas parcels can take weeks, and US import duty or handling fees may be added at delivery.</li>
<li><strong>Seller ratings.</strong> Look at the store's own rating and recent reviews for this exact item, not only the product's star average.</li>
<li><strong>Pay with buyer protection.</strong> Pay by card or through the marketplace checkout, never by wire, gift card or crypto sent straight to the seller.</li>
</ul>
{cheapest}
{shop_line}
</section>"""


def build_where_to_buy():
    path = "/where-to-buy-bitaxe/"
    trail = [("Home", "/"), ("Where to buy a Bitaxe", path)]
    bx_sellers = [sid for sid in SELLERS if any(o["seller"] == sid for o in BITAXE_OFFERS)]
    usd_sellers = [sid for sid in bx_sellers if SELLERS[sid]["currency"] == "USD"]
    eur_sellers = [sid for sid in bx_sellers if SELLERS[sid]["currency"] != "USD"]
    qa = []
    g = STATS["bitaxe-gamma"]
    if g["best_usd"]:
        qa.append(f"Cheapest <strong>Bitaxe Gamma</strong> in stock at a USD-priced seller: <strong>{money(g['best_usd']['price'])}</strong> at {esc(sname(g['best_usd']['seller']))}.")
    gl = g["low_any"]
    if gl and not in_stock(gl):
        qa.append(f"The cheapest listed Gamma, {money(usd(gl))} at {esc(sname(gl['seller']))}, is {esc(STATUS[gl['stock_status']].lower())} at the last check.")
    ins_usd = [o for o in BITAXE_OFFERS if in_stock(o) and o["currency"] == "USD"]
    qa.append(f"Right now {len(ins_usd)} of our {sum(1 for o in BITAXE_OFFERS if o['currency'] == 'USD')} USD-priced listings are in stock, across {len({o['seller'] for o in ins_usd})} sellers.")
    qa_html = "".join(f"<li>{x}</li>" for x in qa)

    def seller_row(sid):
        s, cp = SELLERS[sid], SELLER_COPY[sid]
        offs = [o for o in BITAXE_OFFERS if o["seller"] == sid]
        n_in = sum(1 for o in offs if in_stock(o))
        return (f'<tr><td><a href="/sellers/{sid}/">{esc(s["name"])}</a></td><td>{esc(cp["region"])}</td><td class="num">{len(offs)}</td><td class="num">{n_in}</td>'
                f'<td class="cfg">{tag_time(max(o["checked_at"] for o in offs))}</td></tr>')
    sellers_tbl = ('<div class="tablewrap"><table><thead><tr><th>Shop</th><th>Pricing</th><th class="num">Models</th><th class="num">In stock</th><th>Last checked</th></tr></thead>'
                   f'<tbody>{"".join(seller_row(s) for s in usd_sellers + eur_sellers)}</tbody></table></div>')
    title = f"Where to buy a Bitaxe in the US: prices and stock ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = (f"Where to buy a Bitaxe or NerdQaxe: {len(bx_sellers)} sellers tracked, {len(ins_usd)} USD-priced listings in stock. "
            f"Cheapest in-stock Gamma {money(g['best_usd']['price']) if g['best_usd'] else 'n/a'}. Updated {fmt_day(GEN)}.")
    body = f"""<article>
<header class="hero"><h1>Where to buy a Bitaxe (US-first)</h1>
<p class="lede">Who has each miner in stock right now, and for how much. US-dollar shops first, European shops below for comparison.</p>
<p class="meta">Data collected {tag_time(latest['generated_at'])}</p></header>
<section aria-labelledby="h-q"><h2 id="h-q">The short answer today</h2><ul>{qa_html}</ul></section>
<section aria-labelledby="h-m"><h2 id="h-m">Cheapest in stock at a USD-priced seller</h2>
{model_summary_table(CURRENT_MODELS, usd_only=True)}
<p class="hint">"None in stock" means no US-dollar shop has it right now; a European shop may, so open the model page. Prices are before shipping and tax.</p></section>
<section aria-labelledby="h-s"><h2 id="h-s">Shops we check</h2>{sellers_tbl}
<p class="hint">Euro prices are converted to dollars as an estimate; shipping, VAT and import duties will change the real US cost.</p></section>
<section aria-labelledby="h-c"><h2 id="h-c">Before you buy: a checklist</h2><ul>
<li><strong>What is in the box.</strong> Power supply, stand and fan are included by some sellers and sold separately by others. A cheap listing without a power supply is not cheaper.</li>
<li><strong>Which revision.</strong> Gamma 601 vs 602, NerdQaxe++ 4.8 TH/s vs Rev 6.1 vs Rev 7: they are different products at different prices.</li>
<li><strong>Pre-order or in stock.</strong> Pre-order and backorder items can take weeks. We label these separately.</li>
<li><strong>Total cost.</strong> Add shipping, sales tax or import duty, and the electricity to run it.</li>
<li><strong>Payment safety.</strong> Be wary of a price far below every other shop, or a shop that only takes wire or crypto.</li>
<li><strong>Look-alikes.</strong> Prefer sellers that name the exact board and revision in the title.</li></ul></section>
{AFF_NOTE if any(aff_param(sid) for sid in TRUSTED_AFF_SELLERS if sid in SELLERS) else ""}{unknown_shop_box()}
<section><h2>Browse by miner</h2><ul>{"".join(f'<li><a href="/models/{m}/">{esc(SHORT[m])}</a></li>' for m in CURRENT_MODELS)}</ul>
<p>Shop pages: <a href="/sellers/bitcoinmerch/">Bitcoin Merch</a>, <a href="/sellers/bitaxede/">Bitaxe.de</a>, and <a href="/sellers/powermining/">Power Mining</a>, plus the other shops in the table. Price method: <a href="/how-we-track/">how we track prices</a>. Today's drops: <a href="/deals/">best deals</a>. Value ranking: <a href="/price-per-th/">price per TH/s</a>.</p>
<p><a href="/in-stock/">Everything in stock now</a> · <a href="/deals/">Best deals</a> · <a href="/how-we-track/">How we track</a></p></section>
</article>"""
    items = [(SHORT[m], f"/models/{m}/") for m in home_picks()]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist("Bitaxe-class miners tracked by Bitaxe Radar", items)])


def deal_pills(current):
    return ('<nav class="browse" aria-label="Deals filter">' + "".join(f'<a href="{p}"' + (' aria-current="page"' if p == current else "") + f'>{l}</a>'
            for p, l in (("/deals/", "All deals"), ("/price-per-th/", "Price per TH/s"), ("/in-stock/", "In stock only"), ("/deals/daily/", "Deal of the day"))
            if p != "/deals/daily/" or REAL_DEALS) + "</nav>")   # the archive joins the nav with the first real deal


def build_in_stock():
    path = "/in-stock/"
    trail = [("Home", "/"), ("Deals", "/deals/"), ("In stock now", path)]
    def srt(lst):   # cheapest first (US-dollar estimate for euro and Canadian-dollar prices), then by name
        return sorted(lst, key=lambda o: (usd(o) if usd(o) is not None else 1e9, SHORT[o["model"]], sname(o["seller"])))
    ins = srt(list(COUNTED_IN_STOCK))
    pre = srt([o for o in COUNTED_OFFERS if o["stock_status"] in ("preorder", "backorder")])
    oos = srt([o for o in COUNTED_OFFERS if o["stock_status"] in ("out_of_stock", "unknown")])
    older = [m for m in TRACKED if m in NOINDEX_MODELS]
    older_html = ('<p class="older">Older models, not counted here: ' + " · ".join(
        f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' + (f' from {money(usd(STATS[m]["best"]))}' if STATS[m]["best"] else " (sold out)") for m in older) + "</p>") if older else ""
    none = [m for m in LIVE_TRACKED if not STATS[m]["in_stock"]]
    notes = []
    for mid in LIVE_TRACKED:
        st = STATS[mid]
        if st["best"] and st["low_any"]["id"] != st["best"]["id"] and not in_stock(st["low_any"]):
            notes.append(f"The cheapest listed {esc(SHORT[mid])}, {money(usd(st['low_any']))} at {esc(sname(st['low_any']['seller']))}, is {esc(STATUS[st['low_any']['stock_status']].lower())}. Cheapest in stock: {money(usd(st['best']))} at {esc(sname(st['best']['seller']))}.")
    if none:
        notes.append("Sold out everywhere we check: " + ", ".join(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' for m in none) + ".")
    n_sellers = len({o["seller"] for o in ins})
    title = f"Home Bitcoin miners in stock now: {len(ins)} listings at {plural(n_sellers, 'seller')} ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = f"What is in stock right now: {len(ins)} of {len(COUNTED_OFFERS)} tracked home miner listings (Bitaxe to heaters), plus {len(pre)} pre-order or backorder. Updated {fmt_day(GEN)}."
    body = f"""<article>
<header class="hero"><h1>Home miners in stock now</h1>
{deal_pills("/in-stock/")}
<p class="lede">{len(ins)} of {len(COUNTED_OFFERS)} tracked listings are in stock at the last check, cheapest first. Another {len(pre)} are pre-order or backorder (not in stock yet) and {len(oos)} are sold out.</p>
<p class="meta">Checked {tag_time(latest['generated_at'])} · updated every 6 hours</p></header>
<section aria-labelledby="h-n"><h2 id="h-n">What the stock picture means today</h2><ul>{"".join(f"<li>{x}</li>" for x in notes) or "<li>Nothing unusual at the last check.</li>"}</ul></section>
<section aria-labelledby="h-i"><h2 id="h-i">In stock ({len(ins)}), cheapest first</h2>{aff_note_for(ins or pre or oos)}{offers_table(ins, show_model=True) if ins else "<p>Nothing is in stock at the tracked sellers at the last check.</p>"}{older_html}</section>
<section aria-labelledby="h-p"><h2 id="h-p">Pre-order and backorder ({len(pre)})</h2><p class="hint">Not in stock. Read the seller's shipping note before ordering.</p>{offers_table(pre, show_model=True) if pre else "<p>None right now.</p>"}</section>
<section aria-labelledby="h-o"><h2 id="h-o">Sold out ({len(oos)})</h2>{offers_table(oos, show_model=True) if oos else "<p>None right now.</p>"}</section>
<section><h2>Related</h2><p><a href="/miners/">All miners</a> · <a href="/deals/">Best deals</a> · <a href="/where-to-buy-bitaxe/">Where to buy a Bitaxe</a> · <a href="/how-we-track/">How we track</a></p></section>
</article>"""
    items = [(f"{SHORT[o['model']]} at {sname(o['seller'])}", f"/models/{o['model']}/") for o in ins]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist("Home Bitcoin miners in stock now", items)])


def deal_of_the_day_html(rec, compact=False):
    """The deal of the day card. The shop button comes from offer_link(), so affiliate links work like everywhere else."""
    if not rec:
        return ""
    live = next((o for o in OFFERS if o["id"] == rec.get("offer_id")), None)
    link = offer_link(live, "View at " + sname(live["seller"]) + " ↗") if live else ""
    mid = rec.get("miner_id")
    img = model_img(mid) if mid in MODELS else ""
    return DOTD.deal_box(short_name(rec), live, link, compact=compact, img_html=img)


def short_name(rec):
    """Same short miner names as the rest of the site ("Bitaxe Gamma", not "Bitaxe Gamma (601/602)")."""
    return {**rec, "miner_name": SHORT.get(rec.get("miner_id"), rec.get("miner_name"))} if rec and rec.get("miner_id") else rec


def build_deal_archive():
    path = "/deals/daily/"
    trail = [("Home", "/"), ("Deals", "/deals/"), ("Deal of the day", path)]
    rows = DOTD.archive_rows([short_name(r) for r in REAL_DEALS])
    table = ('<div class="tablewrap"><table><thead><tr><th>Day</th><th>Pick</th><th class="num">Price when picked</th><th>Written by</th></tr></thead>'
             f"<tbody>{rows}</tbody></table></div>") if rows else f"<p>{esc(DOTD.EMPTY_ARCHIVE)}</p>"
    body = f"""<article>
<header class="hero"><h1>Deal of the day</h1>
{deal_pills(path)}
<p class="lede">Once a day, an AI agent reads our price history and picks the in-stock miner that's furthest below its usual price. Our code checks every number before it goes up.</p></header>
{aff_note_for([next((o for o in OFFERS if DEAL and o["id"] == DEAL.get("offer_id")), None)])}
{deal_of_the_day_html(DEAL) if DOTD.is_fresh(DEAL, today_et().isoformat()) else ""}
<section aria-labelledby="h-past"><h2 id="h-past">Past picks</h2>{table}
<p class="hint">Prices are the ones at the time of each pick, not today's. <a href="/deals/">Today's best prices →</a></p></section>
{DOTD.HOW_IT_WORKS}
</article>"""
    layout(path, "Deal of the day: the biggest home miner price drop, checked daily | Bitaxe Radar",
           "Once a day, our AI agent picks the in-stock home Bitcoin miner furthest below its 14-day typical price. Every number is checked against our price data.",
           body, crumbs=trail, noindex=not REAL_DEALS, index_in_sitemap=bool(REAL_DEALS))


def build_deals():
    path = "/deals/"
    trail = [("Home", "/"), ("Deals", path)]
    cand = [m for m in LIVE_TRACKED if STATS[m]["best"]]
    ranked = sorted(cand, key=lambda m: STATS[m]["per_th"])
    rows = []
    for i, mid in enumerate(ranked, 1):
        st, b = STATS[mid], STATS[mid]["best"]
        rows.append(f'<tr><td class="num">{i}</td><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a></td><td class="num">{money(usd(b))}</td><td>{esc(sname(b["seller"]))}</td>'
                    f'<td class="num">{money(st["per_th"])}</td><td class="num">≈{jth(mid):.1f}</td><td>{offer_link(b, "View ↗")}</td></tr>')
    rank_tbl = ('<div class="tablewrap"><table><thead><tr><th class="num">#</th><th>Model</th><th class="num">Cheapest in stock</th><th>Seller</th><th class="num">$ per stated TH/s</th><th class="num">J/TH</th><th>Buy</th></tr></thead>'
                f'<tbody>{"".join(rows)}</tbody></table></div>')
    disc = [o for o in OFFERS if o.get("compare_at") and o["compare_at"] > o["price"]]
    disc_rows = "".join(f'<tr><td><a href="/models/{o["model"]}/">{esc(SHORT[o["model"]])}</a></td><td>{esc(sname(o["seller"]))}</td><td class="num">{money(o["price"], o["currency"])}</td>'
                        f'<td class="num">{money(o["compare_at"], o["currency"])}</td><td class="num">{(1 - o["price"] / o["compare_at"]) * 100:.0f}%</td><td>{badge(o["stock_status"])}</td></tr>' for o in disc)
    disc_html = (('<div class="tablewrap"><table><thead><tr><th>Model</th><th>Seller</th><th class="num">Price now</th><th class="num">Seller\'s compare-at price</th><th class="num">Difference</th><th>Stock</th></tr></thead>'
                  f'<tbody>{disc_rows}</tbody></table></div><p class="hint">The compare-at price is whatever the seller entered as the "was" price. We have not verified it was ever the selling price, so treat it as the seller\'s claim.</p>')
                 if disc else "<p>No tracked seller shows a compare-at (&ldquo;was&rdquo;) price at the last check.</p>")
    ch = price_changes(7)
    ch_rows = "".join(f'<tr><td><a href="/models/{o["model"]}/">{esc(SHORT[o["model"]])}</a></td><td>{esc(sname(o["seller"]))}</td><td class="num">{money(old, o["currency"])}</td><td class="num">{money(new, o["currency"])}</td>'
                      f'<td class="num">{(new / old - 1) * 100:+.1f}%</td><td>{esc(fmt_day(t))}</td></tr>' for o, old, new, t in ch)
    ch_html = (f'<div class="tablewrap"><table><thead><tr><th>Model</th><th>Seller</th><th class="num">Was</th><th class="num">Now</th><th class="num">Change</th><th>When</th></tr></thead><tbody>{ch_rows}</tbody></table></div>'
               if ch else "<p>No price changes in the last 7 days.</p>")
    gaps = [(mid, STATS[mid]) for mid in LIVE_TRACKED if STATS[mid]["best"] and STATS[mid]["low_any"]["id"] != STATS[mid]["best"]["id"] and not in_stock(STATS[mid]["low_any"])]
    gap_rows = "".join(f'<tr><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a></td><td>{esc(sname(st["low_any"]["seller"]))}</td><td class="num">{money(usd(st["low_any"]))}</td><td>{badge(st["low_any"]["stock_status"])}</td>'
                       f'<td class="num">{money(usd(st["best"]))}</td><td class="num">{money(usd(st["best"]) - usd(st["low_any"]))}</td></tr>' for mid, st in gaps)
    gap_html = (('<div class="tablewrap"><table><thead><tr><th>Model</th><th>Cheapest listing</th><th class="num">Price</th><th>Status</th><th class="num">Cheapest in stock</th><th class="num">Premium</th></tr></thead>'
                 f"<tbody>{gap_rows}</tbody></table></div>") if gaps else "<p>At the last check the cheapest listing for every model was also in stock.</p>")
    spread = []
    for mid in LIVE_TRACKED:
        ins = sorted(STATS[mid]["in_stock"], key=usd)
        if len(ins) >= 2:
            spread.append((mid, ins[0], ins[-1]))
    spread_rows = "".join(f'<tr><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a></td><td class="num">{money(usd(lo))}</td><td>{esc(sname(lo["seller"]))}</td><td class="num">{money(usd(hi))}</td><td>{esc(sname(hi["seller"]))}</td>'
                          f'<td class="num">{money(usd(hi) - usd(lo))}</td></tr>' for mid, lo, hi in spread)
    spread_html = (('<div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Lowest</th><th>Seller</th><th class="num">Highest</th><th>Seller</th><th class="num">Spread</th></tr></thead>'
                    f'<tbody>{spread_rows}</tbody></table></div><p class="hint">Configurations differ (power supply, stand, region), so part of any spread is the bundle, not the seller.</p>')
                   if spread else "<p>No model has two or more in-stock sellers at the last check.</p>")
    top = ranked[0] if ranked else None
    title = (f"Best home miner deals today: {SHORT[top]} cheapest per TH/s ({fmt_day(GEN)}) | Bitaxe Radar" if top else f"Best home miner deals today ({fmt_day(GEN)}) | Bitaxe Radar")
    desc = f"Best home Bitcoin miner deals: cheapest in-stock price per model ranked by cost per TH/s, plus discounts and price drops. Updated {fmt_day(GEN)}."
    body = f"""<article>
<header class="hero"><h1>Best deals right now</h1>
{deal_pills("/deals/")}
<p class="lede">The cheapest in-stock price for each miner, ranked by how much hashrate you get per dollar.</p>
<p class="meta">Data collected {tag_time(latest['generated_at'])}</p></header>
{aff_note_for([STATS[m]["best"] for m in ranked] + ([next((o for o in OFFERS if o["id"] == DEAL.get("offer_id")), None)] if DEAL else []))}
{deal_of_the_day_html(DEAL) if DOTD.is_fresh(DEAL, today_et().isoformat()) else ""}
<section aria-labelledby="h-r"><h2 id="h-r">Cheapest in stock, ranked by price per TH/s</h2>{rank_tbl}
<p class="hint">Uses seller-stated hashrate and ignores power cost, shipping and bundle differences.</p></section>
<section aria-labelledby="h-d"><h2 id="h-d">Seller-listed discounts</h2>{disc_html}</section>
<section aria-labelledby="h-c"><h2 id="h-c">Price changes in the last 7 days</h2>{ch_html}</section>
<section aria-labelledby="h-g"><h2 id="h-g">Cheaper listings that are not in stock</h2><p>Some of the lowest prices we see are on sold-out, backorder or pre-order listings. This shows how much more the cheapest in-stock listing costs.</p>{gap_html}</section>
<section aria-labelledby="h-s"><h2 id="h-s">Price spread between sellers (in stock)</h2>{spread_html}</section>
<section><h2>Want a heads-up?</h2><p>Pick a model and a target price on its page and we email you once when it is in stock at or under that price: <a href="/alerts/">set an alert</a>.</p>
<p><a href="/in-stock/">Everything in stock now</a> · <a href="/where-to-buy-bitaxe/">Where to buy</a></p></section>
</article>"""
    items = [(f"{SHORT[m]} {money(usd(STATS[m]['best']))}", f"/models/{m}/") for m in ranked]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist("Cheapest in-stock home miners by price per TH/s", items)])


def today_et(now=None):
    """Calendar date in US Eastern (UTC-5 is close enough for a day-level check)."""
    return ((now or GEN) - timedelta(hours=5)).date()


# ---------------------------------------------------------------------------------------------
# HEATER & HOME MINERS hub + plain-language guides
# ---------------------------------------------------------------------------------------------
HEATER_GROUP = ["avalon-mini-3", "avalon-q", "heatbit-trio", "heatbit-maxi", "heatbit-canvas", "gekko-kbox-22", "gekko-kbeast-50", "dcentral-stealthminer"]
DESK_GROUP = ["avalon-nano-3s", "hammer-bc04", "braiins-bmm-101", "heatbit-bitair", "bitcube", "futurebit-apollo-iii", "hammer-thor-p2", "hammer-bc08", "nmqaxe-nexus", "bitaxe-touch", "hammer-thor-x1", "hammer-bc01", "gekko-terminus-a2x"]
GUIDE_UPDATED = "2026-10-21"
NETWORK_EH_SEEN = "about 1,050 EH/s"       # mempool.space /api/v1/mining/hashrate/3d on 2026-10-21 (see docs/HOME_MINING_HUB_PLAN.md)


# ---------------------------------------------------------------------------------------------
# earnings estimates (live network inputs via earnings.py; hidden when the inputs are stale)
# ---------------------------------------------------------------------------------------------
def draw_watts(mid):
    """Most heat it can put out (Heatbit Trio adds plain electric heating on top of mining). For room-heat fit only."""
    m = MODELS[mid]
    return m.get("heat_watts", m["watts"])


def mine_watts(mid):
    """Watts used by mining. All earnings, power-cost and break-even figures use this, never the extra heater-mode draw."""
    return MODELS[mid]["watts"]


def earn(mid):
    if not (NET and NET_OK):
        return None
    m = MODELS[mid]
    return dict(pool=E.pool_estimate(m["hashrate_ths"], NET), power=E.power_shown(mine_watts(mid)),
                solo=E.solo_odds(m["hashrate_ths"], NET))


def calc_attrs(mid):
    return f' data-th="{float(MODELS[mid]["hashrate_ths"])!r}" data-w="{float(mine_watts(mid))!r}"'


def net_cls(mid):
    n = E.net_month(MODELS[mid]["hashrate_ths"], mine_watts(mid), NET)
    return "pos" if n >= 0.01 else "neg" if n <= -0.01 else ""


def net_text(mid):
    return E.net_words(MODELS[mid]["hashrate_ths"], mine_watts(mid), NET)


def heater_net(mid):
    """Net monthly figure when the miner replaces electric heat: power cost minus the heat you'd buy anyway minus the pool estimate.
    The heat is worth exactly the power it uses, so the net is the pool estimate coming back to you, at any power price."""
    e = earn(mid)
    return e["pool"]["usd_month_shown"] if e else None


def heat_line(mid):
    a = calc_attrs(mid)
    e = earn(mid)
    m = MODELS[mid]
    extra = (f" Its extra heater mode (up to {m['heat_watts']:,g} W) is plain electric heat and isn't counted here." if m.get("heat_watts") else "")
    return (f'<p class="heatv">As a heater: the ≈<span data-calc="power"{a}>{E.fmt_usd(e["power"])}</span>/mo of power is heat you\'d pay for anyway, '
            f'so the pool estimate is your net: <b>about {E.fmt_usd(heater_net(mid))}/mo back</b></p>'
            f'<p class="hint">Only if it replaces an electric space heater you\'d run anyway, and only while you need the heat. '
            f"A heat pump or gas is usually cheaper per unit of heat.{extra}</p>")


def earn_line(mid, heat=False):
    """One neutral line for cards: running cost, plus block odds (or, for heaters, the net once the heat is counted)."""
    e = earn(mid)
    if not e:
        return ""
    a = calc_attrs(mid)
    parts = [f'≈<span data-calc="power"{a}>{E.fmt_usd(e["power"])}</span>/mo power']
    if heat and mid in HEAT_SET:
        parts.append(f'as a heater, nets ≈{E.fmt_usd(e["pool"]["usd_month_shown"])}/mo back')
    else:
        parts.append(f'1 in {E.fmt_big(e["solo"]["one_in_year"])}/yr block odds')
    return (f'<div class="cardline" title="Estimates at your electricity price; change with Bitcoin price and network difficulty">'
            + " · ".join(parts) + "</div>")


def rate_box(anchor=False, compact=False):
    """Electricity price input. Hidden until calc.js runs; without JS the page shows the $0.15 default figures."""
    if not (NET and NET_OK):
        return ""
    cls = "ratebox ratebox-sm" if compact else "ratebox"
    note = "" if compact else "<small>Saved on this device. Updates every estimate on the page.</small>"
    label = "Electricity" if compact else "Your electricity price"
    return (f'<form class="{cls}"{" id=\"rate\"" if anchor else ""} hidden><label>{label} '
            f'<span class="rin">$<input type="number" inputmode="decimal" min="0" max="2" step="0.01" value="{E.POWER_RATE}" aria-label="Electricity price in US dollars per kWh">/kWh</span></label>'
            f'{note}</form>')


def calc_scripts():
    if not (NET and NET_OK):
        return ""
    data = {k: NET[k] for k in ("network_hashrate_hs", "subsidy_btc", "avg_fees_btc", "btc_usd")}
    data.update(pool_fee=E.POOL_FEE, haircut=E.HAIRCUT, default_rate=E.POWER_RATE)
    return f'<script>window.RADAR_NET={json.dumps(data)};</script>\n<script src="/calc.js" defer></script>\n'


def breakeven_line(mid):
    be = E.breakeven_rate(MODELS[mid]["hashrate_ths"], mine_watts(mid), NET)
    txt = f"about {E.fmt_rate(be)}/kWh" if be >= 0.001 else "under $0.001/kWh"
    return (f'<p class="beline">Break-even power price: <b>{txt}</b></p>'
            '<p class="hint">Above this price the power costs more than the pool estimate.</p>')


def block_usd_text(so):
    return f"${float(format(so['block_usd'], '.2g')):,.0f}"


EARN_NOTE = "Estimate. Changes with Bitcoin price and network difficulty."


def earn_box(mid):
    e = earn(mid)
    if not e:
        return ""
    pe, solo_best, heater = e["pool"], mid in SOLO_SET, mid in HEAT_SET
    tiles = [("If you pool mine", f'{E.fmt_usd(pe["usd_month_shown"])}<small>/month</small>',
              f'about {E.fmt_usd(pe["usd_day_shown"])} a day, before electricity' + (". Tiny, so most owners solo mine" if solo_best and mid not in POOL_SET else "")),
             ("Power cost", f'<span data-calc="power"{calc_attrs(mid)}>{E.fmt_usd(e["power"])}</span><small>/month</small>',
              f'≈ {mine_watts(mid):,g} W{" mining" if MODELS[mid].get("heat_watts") else ""}, 24/7 at <span data-calc="rate">{E.fmt_rate(E.POWER_RATE)}</span>/kWh' + (". The heat offsets this" if heater else ""))]
    if solo_best:
        so = e["solo"]
        tiles.append(("Solo block chance", f'1 in {E.fmt_big(so["one_in_year"])}<small>/year</small>',
                      f'about 1 in {E.fmt_big(so["one_in_day"])} a day. A block is worth ≈ {block_usd_text(so)}'))
    t = "".join(f'<div class="etile"><small>{esc(a)}</small><b>{b}</b><span>{c if "data-calc" in c else esc(c)}</span></div>' for a, b, c in tiles)
    nets = (f'<p class="netline-wrap"><small>If you pool mine:</small> <span class="netline {net_cls(mid)}" data-calc="net"{calc_attrs(mid)}>{esc(net_text(mid))}</span></p>'
            + breakeven_line(mid) + (heat_line(mid) if heater else ""))
    basis = (f'Uses BTC ≈ ${NET["btc_usd"]:,.0f}, network ≈ {NET["network_hashrate_hs"] / 1e18:,.0f} EH/s and the seller-stated hashrate, '
             f'minus a 2% pool fee and a 10% safety margin, rounded down. Updated {fmt_time(NET["fetched_at"])}.')
    return (f'<section class="earnbox" aria-labelledby="h-earn"><h2 id="h-earn">What it could earn</h2>{rate_box()}<div class="etiles">{t}</div>{nets}'
            f'<p class="hint">{EARN_NOTE} <span class="basis">{esc(basis)}</span> <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a></p>'
            f'{how_we_calculate("earn")}</section>')


def cat_tags(mid):
    tags = [(path, label) for key, path, label, h1, members, _ in CATS if mid in members]
    if not tags:
        return ""
    return '<p class="tags">Best for: ' + "".join(f'<a class="tag" href="{p}">{esc(l)}</a>' for p, l in tags) + "</p>"


def browse_pills(current=None):
    items = [("/miners/", "All")] + [(path, label) for key, path, label, *_ in CATS]
    return ('<nav class="browse" aria-label="Browse miners">' + "".join(
        f'<a href="{p}"' + (' aria-current="page"' if p == current else "") + f'>{esc(l)}</a>' for p, l in items) + "</nav>")


TILE_SUB = {"solo": "A lottery shot at a whole block", "pool": "Small, steady payouts", "heat": "Heats a room while it mines"}   # same words as Find my miner


def browse_tiles():
    tiles = []
    for key, path, label, h1, members, photo in CATS:
        n = len([m for m in members if m in TRACKED and m not in NOINDEX_MODELS])
        img = (f'<img src="/img/models/{photo}.webp" width="{MODEL_IMG[photo][0]}" height="{MODEL_IMG[photo][1]}" alt="{esc(MODEL_IMG[photo][2])}" loading="lazy" decoding="async">'
               if photo in MODEL_IMG else "")
        tiles.append(f'<a class="btile" href="{path}"><span class="bimg">{img}</span><b>{esc(label)}</b><small class="tsub">{esc(TILE_SUB[key])}</small><small class="tn">{n} miners</small></a>')
    tag = ('<svg viewBox="0 0 48 48" aria-hidden="true" focusable="false"><path d="M6 24 24 6h16a2 2 0 0 1 2 2v16L24 42a2 2 0 0 1-2.8 0L6 26.8A2 2 0 0 1 6 24Z" fill="#f7931a"/>'
           '<circle cx="34" cy="14" r="3.5" fill="#0f1a2e"/></svg>')
    tiles.append(f'<a class="btile" href="/deals/"><span class="bimg">{tag}</span><b>Deals</b><small class="tsub">Price drops and lows</small><small class="tn">updated daily</small></a>')
    return '<section class="browse-tiles" aria-label="Browse by type"><div class="btiles">' + "".join(tiles) + "</div></section>"


def hub_card(mid, heat=True, rank=None, why="", attrs="", buy=False):
    st, m = STATS[mid], MODELS[mid]
    b = st["best"]
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    hw = m.get("heat_watts", m["watts"])
    if b:
        conv = b["currency"] != "USD"
        price = f'{"≈ " if conv else ""}{money(usd(b))}' + (f'<small>{"CA" if b["currency"] == "CAD" else "EU"} shop</small>' if conv else "")
        where = f'at {esc(sname(b["seller"]))}' + (f' · in stock at {plural(len(st["in_stock"]), "shop")}' if len(st["in_stock"]) > 1 else "")
        status, cls = badge("in_stock"), "card"
    elif pre:
        o = min(pre, key=usd)
        conv = o["currency"] != "USD"
        price = f'{"≈ " if conv else ""}{money(usd(o))}' + (f'<small>{"CA" if o["currency"] == "CAD" else "EU"} shop</small>' if conv else "")
        where = f'at {esc(sname(o["seller"]))} · not in stock yet'
        status, cls = badge(o["stock_status"]), "card"
    else:
        low = st["low_any"]
        price, where = "Sold out", (f'Last listed {money(usd(low))}' if low else "")
        status, cls = '<span class="badge b-out_of_stock">Sold out</span>', "card soldout"
    rib = f'<span class="ribbon rank">#{rank}</span>' if rank else ""
    return (f'<article class="{cls}"{attrs}>{rib}<div class="art{" photo" if mid in MODEL_IMG else ""}">{model_img(mid)}</div><div class="body">'
            f'<h3><a href="/models/{mid}/">{esc(SHORT[mid])}</a></h3>'
            + (f'<div class="why">{esc(why)}</div>' if why else "") +
            f'<div class="spec">≈{m["hashrate_ths"]:g} TH/s · ≈{m["watts"]:,g} W' + (f' · ≈{btu(m["watts"]):,.0f} BTU/h heat' if heat else "")
            + (f' (up to {btu(hw):,.0f} with heater on)' if heat and hw != m["watts"] else "") + '</div>'
            f'<div class="chips">{outlet_chip(mid)}{noise_chip(mid)}</div>'
            f'<div class="price">{price}</div><div class="where">{where}</div>'
            + (shipping_html((b or (min(pre, key=usd) if pre else None) or st["low_any"] or {}).get("seller"),
                             b or (min(pre, key=usd) if pre else None) or st["low_any"])
               if (b or pre or st["low_any"]) else "")
            + f'{earn_line(mid, heat)}'
            + (f'<div class="row">{status}</div>{buy_row(mid, b)}' if buy and b else
               f'<div class="row">{status}<a class="btn sm" href="/models/{mid}/" aria-label="See {esc(SHORT[mid])} prices">See prices</a></div>')
            + "</div></article>")


def mini_price_table(mid, limit=4):
    """Compact shop comparison for the All miners detailed view."""
    offers = [o for o in STATS[mid]["offers"] if usd(o) is not None]
    offers.sort(key=lambda o: (not in_stock(o), usd(o)))
    if not offers:
        return ""
    rows = []
    for o in offers[:limit]:
        conv = o["currency"] != "USD"
        price = f'{"≈ " if conv else ""}{money(usd(o))}'
        buy = offer_link(o, "Buy", cls="btn sm buy") if in_stock(o) or o["stock_status"] in ("preorder", "backorder") else "—"
        rows.append(f'<tr><td>{esc(sname(o["seller"]))}</td><td>{badge(o["stock_status"])}</td>'
                    f'<td class="num">{price}</td><td class="buy-cell">{buy}</td></tr>')
    return ('<div class="mini-prices"><table><thead><tr><th>Shop</th><th>Stock</th>'
            f'<th class="num">Price</th><th><span class="sr">Buy</span></th></tr></thead>'
            f'<tbody>{"".join(rows)}</tbody></table></div>')


def miners_card(mid):
    """All miners card: compact From: price for 5-up, standard extras for 3-up, mini table for detailed."""
    st, m = STATS[mid], MODELS[mid]
    b = st["best"]
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    offer = b or (min(pre, key=usd) if pre else None)
    hw = m.get("heat_watts", m["watts"])
    heat = mid in HEAT_SET
    if b:
        conv = b["currency"] != "USD"
        price = f'{"≈ " if conv else ""}{money(usd(b))}' + (f'<small>{"CA" if b["currency"] == "CAD" else "EU"} shop</small>' if conv else "")
        where = f'at {esc(sname(b["seller"]))}' + (f' · in stock at {plural(len(st["in_stock"]), "shop")}' if len(st["in_stock"]) > 1 else "")
        status, cls = badge("in_stock"), "card miner-card"
    elif pre:
        o = min(pre, key=usd)
        conv = o["currency"] != "USD"
        price = f'{"≈ " if conv else ""}{money(usd(o))}' + (f'<small>{"CA" if o["currency"] == "CAD" else "EU"} shop</small>' if conv else "")
        where = f'at {esc(sname(o["seller"]))} · not in stock yet'
        status, cls = badge(o["stock_status"]), "card miner-card"
    else:
        low = st["low_any"]
        price, where = "Sold out", (f'Last listed {money(usd(low))}' if low else "")
        status, cls = '<span class="badge b-out_of_stock">Sold out</span>', "card miner-card soldout"
    ship_src = (b or (min(pre, key=usd) if pre else None) or st["low_any"] or {}).get("seller")
    return (f'<article class="{cls}"{card_data(mid)}>'
            f'<div class="art{" photo" if mid in MODEL_IMG else ""}">{model_img(mid)}</div><div class="body">'
            f'<h3><a href="/models/{mid}/">{esc(SHORT[mid])}</a></h3>'
            f'{from_price_html(mid, offer)}'
            f'<div class="miner-extra">'
            f'<div class="spec">≈{m["hashrate_ths"]:g} TH/s · ≈{m["watts"]:,g} W' + (f' · ≈{btu(m["watts"]):,.0f} BTU/h heat' if heat else "")
            + (f' (up to {btu(hw):,.0f} with heater on)' if heat and hw != m["watts"] else "") + '</div>'
            f'<div class="chips">{outlet_chip(mid)}{noise_chip(mid)}</div>'
            f'<div class="price">{price}</div><div class="where">{where}</div>'
            + (shipping_html(ship_src, b or (min(pre, key=usd) if pre else None) or st["low_any"]) if ship_src else "")
            + f'{earn_line(mid, heat)}'
            f'<div class="row">{status}<a class="btn sm" href="/models/{mid}/" aria-label="See {esc(SHORT[mid])} prices">See prices</a></div>'
            f'</div>{mini_price_table(mid)}</div></article>')


def build_home_miners():
    path = "/home-miners/"
    trail = [("Home", "/"), ("Heater & home miners", path)]
    heaters = [m for m in HEATER_GROUP if m in HOME_TRACKED]
    desk = [m for m in DESK_GROUP if m in HOME_TRACKED]
    home_offers = [o for o in OFFERS if is_home(o["model"])]
    n_in = sum(1 for o in home_offers if in_stock(o))
    cheapest_heater = cheapest([o for m in heaters for o in STATS[m]["in_stock"]])
    title = f"Bitcoin heater miners & home miners: prices and stock ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = (f"Heater miners and home Bitcoin miners compared: Avalon, Heatbit, Braiins and Hammer prices and stock at US shops, "
            f"{n_in} of {len(home_offers)} listings in stock. Updated {fmt_day(GEN)}.")
    lead_bits = f' Cheapest heater miner in stock today: <strong>{money(usd(cheapest_heater))}</strong> ({esc(SHORT[cheapest_heater["model"]])} at {esc(sname(cheapest_heater["seller"]))}).' if cheapest_heater else ""
    body = f"""<article>
<header class="hero"><h1>Heater &amp; home miners</h1>
<p class="lede">Miners built to live in your home: they warm a room like a space heater while they mine Bitcoin. Prices and stock from the shops, checked every 6 hours.{lead_bits}</p>
<p class="meta">{n_in} of {len(home_offers)} listings in stock · checked {tag_time(latest['generated_at'])}</p>
{browse_pills()}</header>
<section aria-labelledby="h-heat"><div class="sec-head"><h2 id="h-heat">Heater miners</h2><a href="/guides/how-heater-miners-work/">How they work →</a></div>
<div class="cards">{"".join(hub_card(m) for m in heaters)}</div></section>
<section aria-labelledby="h-desk"><div class="sec-head"><h2 id="h-desk">Desk &amp; small home miners</h2><a href="/#miners">Bitaxe miners →</a></div>
<div class="cards">{"".join(hub_card(m) for m in desk)}</div></section>
<section aria-labelledby="h-explain"><h2 id="h-explain">New to this? Two-minute reads</h2><ul class="links">
<li><a href="/guides/how-heater-miners-work/">How a heater miner works</a></li>
<li><a href="/guides/solo-vs-pool-mining/">Solo vs pool mining, in plain words</a></li></ul></section>
<section id="faq" aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>
<details><summary>What is a heater miner?</summary><p>A Bitcoin miner made to sit in a room and heat it. A mining chip turns almost all of its electricity into heat, like an electric space heater, so these units are built to be quiet, safe on a household outlet and controlled like a heater. The difference is that the heat also does mining work. <a href="/guides/how-heater-miners-work/">More</a>.</p></details>
<details><summary>Will it pay my power bill?</summary><p>Part of it at best, and nothing is guaranteed. In a mining pool it earns small, steady amounts of bitcoin that offset some of the electricity cost. How much changes with Bitcoin's price, the network's total hashrate and your power rate. If you'd buy an electric heater anyway, that offset is the appeal.</p></details>
<details><summary>Solo or pool: which should I pick?</summary><p>Pool if you want small, regular payouts. Solo if you want a long-shot chance at a whole block (about 3.125 BTC plus fees) and are fine with probably getting nothing. Most heater-miner owners pool. <a href="/guides/solo-vs-pool-mining/">Solo vs pool explained</a>.</p></details>
<details><summary>Can I plug it into a normal outlet?</summary><p>Smaller units, yes. A standard US 15 A, 120 V circuit should carry about 1,440 W continuously (the 80% rule), so 1,500 W-class units are best on their own circuit, and don't share a circuit with another heater. Check the maker's guidance.</p></details>
<details><summary>Why do some show "Pre-order"?</summary><p>The shop takes orders but doesn't have stock to ship yet. We label these separately from in-stock listings, and the shop's page has its ship timing.</p></details>
</section>
<p class="hint">Hashrate, watts and heat are the sellers' stated figures. BTU/h = watts × 3.412. Prices are before shipping and tax; Canadian-dollar prices are converted as an estimate.</p>
</article>"""
    items = [(SHORT[m], f"/models/{m}/") for m in heaters + desk]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist("Heater and home Bitcoin miners tracked by Bitaxe Radar", items)])


CAT_COPY = {
    "solo": dict(lede="Small, low-power miners that take a shot at a whole Bitcoin block. Any miner can solo or pool mine; these suit the solo lottery best.",
                 title="Best miners for solo mining: Bitaxe, NerdQaxe & desk miners", what="solo lottery miners: Bitaxe, NerdQaxe, Nerdaxe and small desk miners"),
    "pool": dict(lede="Stronger miners where a pool's small, steady payouts make more sense than the solo lottery. Any miner can do either.",
                 title="Best miners for pool mining at home: Avalon, Heatbit & more", what="home miners with enough hashrate for pool mining: Avalon, Heatbit, Hammer"),
    "heat": dict(lede="Miners that warm a room like a space heater while they mine Bitcoin.",
                 title="Bitcoin heater miners: Heatbit, Avalon Mini 3 & more", what="heater miners that warm a room while they mine: Heatbit, Avalon"),
}


def card_sort_key(mid):
    st = STATS[mid]
    rank = 0 if st["best"] else 1 if any(o["stock_status"] in ("preorder", "backorder") for o in st["offers"]) else 2
    return (rank, show_price(mid) or 1e9, -MODELS[mid]["hashrate_ths"])   # cheapest first within in stock / pre-order / sold out


def category_guide(key, ms):
    """Written guidance so /solo-miners/ and /pool-miners/ are not copies of the /miners/ card grid."""
    if key == "solo":
        ex = next((m for m in ("bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s") if m in ms), ms[0] if ms else None)
        odds = ""
        if ex and NET and NET_OK:
            so = E.solo_odds(MODELS[ex]["hashrate_ths"], NET)
            odds = (f" A {esc(SHORT[ex])} at about {MODELS[ex]['hashrate_ths']:g} TH/s has roughly a 1 in "
                    f"{E.fmt_big(so['one_in_year'])} chance of a block this year at today's network hashrate.")
        faq = [("When should I pick solo mining?",
                "Pick solo when the miner is small, the pool payout would be tiny, and you are happy treating the machine as a lottery ticket."),
               ("Do solo miners still need a pool address?",
                "Yes. Solo pools such as Public Pool or Solo CKPool are still pool software: they hand your miner work and pay your address only if that miner finds a block."),
               ("Can a heater miner solo mine?",
                "It can, but a heater's hashrate is usually better used in a shared pool if you want small steady payouts while it heats.")]
        faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)
        return f"""<section class="g-prose" aria-labelledby="h-solo-guide">
<h2 id="h-solo-guide">Solo mining at home, in plain words</h2>
<p>Solo mining means your miner tries to find a whole Bitcoin block by itself. If it does, the block reward (about 3.125 BTC plus fees) goes to the address you set. If it does not, you get nothing that day, that month, or that year. The electricity bill still arrives.{odds}</p>
<p>That is why this page is not the same list as <a href="/miners/">all miners</a>. The machines here are the ones people usually point at a solo pool: Bitaxe and NerdQaxe boards, and other desk miners whose pool payout would be only a few cents a day. A 90 TH/s Avalon Q can solo mine too, but most owners put that much hashrate in a shared pool.</p>
<h3>Odds, not income</h3>
<p>More hashrate raises the chance of a block, and the chance stays small. Use the <a href="/solo-odds/">solo odds calculator</a> for a number at today's network hashrate, and <a href="/solo-wins/">recent solo wins</a> to see that small miners do occasionally hit. Those wins are rare. They are not a forecast.</p>
<h3>Setup that actually matters</h3>
<p>A solo miner still needs Wi-Fi, a pool URL, and <em>your</em> Bitcoin address in the user field. The usual first pools are Public Pool (no fee) and Solo CKPool (a fee only if you find a block). Set a fallback pool. The <a href="/guides/bitaxe-setup/">first-hour setup checklist</a> walks through a Bitaxe; other boards use the same idea with their own dashboard.</p>
<h3>When to pick solo instead of a shared pool</h3>
<p>Pick solo if you want the lottery and you accept long stretches with no payout. Pick a shared pool if you want small, regular sats, which is the usual choice for <a href="/pool-miners/">pool miners</a> and heater miners. You can switch later: it is a setting, not a different device. Read <a href="/guides/solo-vs-pool-mining/">solo vs pool</a> and <a href="/guides/bitcoin-mining-pools/">which pool to use</a>.</p>
<h3>Questions</h3>
{faq_html}
</section>"""
    if key == "pool":
        ex = next((m for m in ("avalon-mini-3", "avalon-q", "hammer-bc08") if m in ms), ms[0] if ms else None)
        pay = ""
        if ex and NET and NET_OK:
            e = earn(ex)
            if e:
                pay = (f" At today's network, a {esc(SHORT[ex])} pool estimate is about {E.fmt_usd(e['pool']['usd_month_shown'])} a month "
                       f"before electricity, and power is about {E.fmt_usd(e['power'])} a month at {E.fmt_rate(E.POWER_RATE)}/kWh.")
        faq = [("When should I pick pool mining?",
                "Pick a shared pool when the miner has enough hashrate that a solo win is even less likely to be the point, or when the machine is heating a room you would heat anyway."),
               ("Which pool should a home miner use?",
                "Heater and home miners usually use a shared pool such as Braiins or OCEAN. Tiny Bitaxe boards usually stay on a solo pool. Fees and payout rules are on the pool guide."),
               ("Does a pool change my chance of finding a block?",
                "No. Your hashrate versus the network sets the odds. The pool only decides how any reward is shared.")]
        faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)
        return f"""<section class="g-prose" aria-labelledby="h-pool-guide">
<h2 id="h-pool-guide">Pool mining at home, in plain words</h2>
<p>Pool mining means your miner works with thousands of others. When the pool finds a block, you get a share based on the work your machine did, minus the pool's fee. Payouts are small and fairly regular. They are not a wage, and they move with Bitcoin's price and network difficulty.{pay}</p>
<p>This page is not a filtered copy of <a href="/miners/">all miners</a>. It lists machines whose hashrate is high enough that a shared pool is the usual setup: Avalon heaters, Heatbit units, and larger desk miners. A Bitaxe Gamma can join a pool, but its share is tiny, so most Gamma owners <a href="/solo-miners/">solo mine</a> instead.</p>
<h3>What the pool pays</h3>
<p>Shared pools differ in fee and payout rule. Braiins Pool pays on an FPPS schedule, including days the pool itself finds nothing. OCEAN pays from blocks the pool finds, after you pass its payout threshold. Neither changes the underlying odds. Compare fees on <a href="/guides/bitcoin-mining-pools/">which mining pool to use</a>.</p>
<h3>Setup</h3>
<p>Point the miner at the pool's stratum address, put your Bitcoin address or pool username in the user field, and set a fallback. Heater miners often add a power mode or thermostat: lower modes cut heat, noise, and hashrate together. Check the maker's circuit guidance before running a 1,500 W unit on a shared household outlet.</p>
<h3>When to pick a pool instead of solo</h3>
<p>Pick a pool if you want the miner to return a little of its power cost while it runs, especially if you already want the heat. Pick solo if the machine is a small lottery ticket and you do not care about daily sats. Read <a href="/guides/solo-vs-pool-mining/">solo vs pool</a> and <a href="/guides/is-home-mining-worth-it/">whether home mining is worth it</a> at your electricity price. For value per hashrate, see <a href="/price-per-th/">price per TH/s</a>.</p>
<h3>Questions</h3>
{faq_html}
</section>"""
    return ""


def build_category(key):
    _, path, label, h1, members, _ = next(c for c in CATS if c[0] == key)
    cp = CAT_COPY[key]
    ms = sorted([m for m in members if m in TRACKED and m not in NOINDEX_MODELS], key=card_sort_key)
    older = [m for m in members if m in TRACKED and m in NOINDEX_MODELS]
    offs = [o for m in ms for o in STATS[m]["offers"]]
    n_in = sum(1 for o in offs if in_stock(o))
    trail = [("Home", "/"), ("All miners", "/miners/"), (label + (" miners" if key != "heat" else ""), path)]
    title = f"{cp['title']} ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = f"Prices and stock for {cp['what']}. {n_in} of {len(offs)} listings in stock, checked every 6 hours."
    older_html = ('<p class="older">Older models: ' + " · ".join(
        f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' + (f' from {money(usd(STATS[m]["best"]))}' if STATS[m]["best"] else " (sold out)") for m in older) + "</p>") if older else ""
    guide = ('<a href="/heat-calculator/">Which one fits my room?</a> · <a href="/guides/how-heater-miners-work/">How heater miners work</a> · <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a>' if key == "heat"
             else '<a href="/guides/solo-vs-pool-mining/">Solo vs pool, in plain words</a>' + (' · <a href="/guides/how-heater-miners-work/">How heater miners work</a>' if key == "pool" else ""))
    solo_line = ""
    if key == "solo" and NET and NET_OK:
        so = E.solo_odds(1.2, NET)
        solo_line = (f'<p class="older">A solo block is worth ≈ {block_usd_text(so)} right now. '
                     f'Each miner page shows its odds. Pool estimates for these are tiny. '
                     f'<a href="/solo-odds/">Solo odds calculator</a> · <a href="/solo-wins/">Recent solo wins</a></p>')
    earn_hint = f'<p class="hint">Pool and power figures are estimates: pool payout before electricity, power at <span data-calc="rate">{E.fmt_rate(E.POWER_RATE)}</span>/kWh. {EARN_NOTE}</p>' if NET and NET_OK else ""
    guide_html = category_guide(key, ms)
    body = f"""<article>
<header class="hero"><h1>{esc(h1)}</h1>
<p class="lede">{esc(cp['lede'])}</p>
<p class="meta">{n_in} of {len(offs)} listings in stock · checked {tag_time(latest['generated_at'])}</p>
{browse_pills(path)}
{best_pills()}
{rate_box()}</header>
{guide_html}
<section aria-label="{esc(h1)}"><div class="cards">{"".join(hub_card(m, heat=(key == "heat")) for m in ms)}</div>
{solo_line}</section>
<section class="guides-line"><p>New to this? {guide}</p>{earn_hint}
<p class="hint">Hashrate and watts are the sellers' stated figures. Prices are before shipping and tax; euro and Canadian-dollar prices are converted as an estimate.</p></section>
</article>"""
    items = [(SHORT[m], f"/models/{m}/") for m in ms]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist(f"{h1}: miners tracked by Bitaxe Radar", items)])


# ---------------------------------------------------------------------------------------------
# "Best for" pages: ranked picks with a one-line why. Noise figures are the makers'/sellers' stated numbers.
# ---------------------------------------------------------------------------------------------
NOISE = {   # (max stated dB or 0 for fanless, text, source)
    "heatbit-canvas": (0, "No fans, so it runs silent (maker-stated)", "heatbit.com Canvas FAQ"),
    "hammer-bc04": (36, "32–36 dB stated", "Altair Technology Hammer series guide"),
    "avalon-nano-3s": (40, "33–40 dB stated", "Canaan shop listing"),
    "braiins-bmm-101": (40, "About 40 dB stated", "Braiins Forge product page"),
    "heatbit-trio": (45, "Up to about 45 dB stated", "heatbit.com Trio FAQ"),
    "avalon-mini-3": (55, "About 33–55 dB stated, by mode", "seller listings"),
    "heatbit-maxi": (55, "About 45–55 dB stated, by mode", "heatbit.com Maxi FAQ"),
    "bitforge-nano": (29, "About 29 dB stated", "Bitcoin Merch listing"),
    "bitaxe-gamma-hex": (30, "About 30 dB stated (liquid-cooled)", "Solo Satoshi listing"),
    "hammer-bc08": (38, "About 38 dB stated", "Altair Technology listing"),
    "hammer-thor-p2": (40, "About 38–40 dB stated", "Altair / Bitcoin Merch listings"),
    "hammer-thor-x1": (51, "About 34–51 dB stated, by mode", "Altair Technology listing"),
    "hammer-bc01": (49, "About 46–49 dB stated, by mode", "Altair / Bitcoin Merch listings"),
    "heatbit-bitair": (44, "25–44 dB stated", "Heatbit / Altair listings"),
    "gekko-kbox-22": (47, "About 38–47 dB stated, by mode", "Altair Technology listing"),
    "dcentral-stealthminer": (60, "Under 60 dB stated", "D-Central listing"),
    "heatbit-bitwater": (0, "No fans; the water in the tank cools the chips (maker-stated)", "heatbit.com Bitwater page"),
}


def under_price(limit):
    ms = [m for m in TRACKED if m not in NOINDEX_MODELS and STATS[m]["best"] and usd(STATS[m]["best"]) is not None and usd(STATS[m]["best"]) < limit]
    return sorted(ms, key=lambda m: usd(STATS[m]["best"]))


GIFT_WHY = {   # gift-friendly picks; each lands in a budget group by its live in-stock price
    "bitaxe-gamma": "Small, open-source and about 18 W. A fun first miner for anyone curious about Bitcoin.",
    "nerdaxe-gamma": "Same class as the Bitaxe Gamma, with a color screen that shows what it's doing on a desk.",
    "bitaxe-gamma-duo": "Two chips for about 1.6 TH/s at 26 W. A step up from the Gamma for not much more.",
    "heatbit-bitair": "An air purifier with a tiny miner inside. Useful every day, even if they never check the stats.",
    "bitforge-nano": "About 2.6 TH/s at 40 W, and about 29 dB stated, so it suits a desk.",
    "bitaxe-gt-801": "About 2.15 TH/s at 43 W. For someone who already likes to tinker.",
    "hammer-bc04": "About 6 TH/s at 96 W, 32–36 dB stated, one of the quieter desk miners we track.",
    "avalon-nano-3s": "Finished box with an app, Wi-Fi and the power adapter in the box. Doubles as a small desk heater.",
    "braiins-bmm-101": "Metal case and touchscreen with Braiins OS already set up. No tinkering.",
    "bitaxe-naja-duo": "About 4.4 TH/s at 42 W: lots of hashrate for the power, from the open-source Bitaxe family.",
    "nmqaxe-nexus": "About 8.5 TH/s at 110 W in one box, for someone serious about solo mining.",
    "nerdoctaxe": "About 9.6 TH/s at 160 W. The big open-source NerdQaxe-family board.",
    "dcentral-stealthminer": "A room heater that mines: about 860 W through quiet Noctua fans on a normal 120 V outlet. Refurbished, ships from Canada.",
    "avalon-q": "The big one: about 90 TH/s and up to about 1,674 W of heat for a garage or basement this winter.",
    "gekko-kbeast-50": "About 50 TH/s at 800 W in one enclosed heater box, with the power supply built in. A high-ticket winter gift if the shop's ship date works.",
    "bitaxe-touch": "A Bitaxe-class desk miner with a 4.3″ touchscreen for clock and stats — polished gift for someone who wants more than a bare board.",
    "hammer-thor-x1": "About 3.2 TH/s on a BM1373 in a compact USB-C desk miner with a screen — a mid-budget gift that ships with a power supply from Altair when in stock.",
    "hammer-bc01": "About 1.2 TH/s at 22 W in a compact USB-C Hammer desk miner with a screen — an entry gift under $120 that ships with a power supply from Altair when in stock.",
    "gekko-terminus-a2x": "About 7.2 TH/s at 110 W in a USA-made desk pod with the 24 V brick in the box — a $300+ gift when Altair has it in stock.",
}
GIFT_BANDS = [("under-100", "Under $100", 0, 100), ("100-300", "$100 to $300", 100, 300), ("300-up", "$300 and up", 300, 10 ** 9)]


def gift_groups():
    """[(id, label, [(mid, why)])] for in-stock gift picks, cheapest first inside each budget band."""
    ms = [m for m in GIFT_WHY if m in TRACKED and m not in NOINDEX_MODELS and STATS[m]["best"] and usd(STATS[m]["best"]) is not None]
    out = []
    for gid, label, lo, hi in GIFT_BANDS:
        xs = sorted([m for m in ms if lo <= usd(STATS[m]["best"]) < hi], key=lambda m: usd(STATS[m]["best"]))
        if xs:
            out.append((gid, label, [(m, GIFT_WHY[m]) for m in xs]))
    return out


def gift_preorders():
    """Small, gift-sized miners that can only be pre-ordered right now."""
    return [m for m in TRACKED if m not in NOINDEX_MODELS and not STATS[m]["best"] and MODELS[m]["watts"] <= 150
            and any(o["stock_status"] == "preorder" and usd(o) is not None for o in STATS[m]["offers"])]


def best_defs():
    """slug -> dict(h1, label, lede, picks=[(mid, why)], faq=[(q, a)], title, desc). Pages without honest picks are skipped."""
    d = {}
    beg = [("bitaxe-gamma", "Cheapest way in. Small, open-source, about 18 W, huge community for help."),
           ("avalon-nano-3s", "Finished box with an app, Wi-Fi and the power adapter in the box. Plug in and go."),
           ("braiins-bmm-101", "Metal case and touchscreen with Braiins OS already set up. No tinkering."),
           ("nerdaxe-gamma", "Same class as the Bitaxe Gamma, with a color screen to see what it's doing."),
           ("heatbit-bitair", "An air purifier with a tiny miner inside. USB-C, about 25 W, nothing to build."),
           ("bitcube", "A small cube with a touchscreen. USB-C, about 25 W, set up in minutes. Pre-order for Christmas.")]
    d["beginners"] = dict(label="Beginners", h1="Best Bitcoin miner for beginners",
        lede="Cheap, simple, low-power miners that are easy to set up. Start small and learn how mining works.",
        picks=[x for x in beg if x[0] in TRACKED],
        title="Best Bitcoin miner for beginners: easy, cheap home miners",
        what="beginner-friendly Bitcoin miners: Bitaxe Gamma, Avalon Nano 3S, Braiins Mini Miner",
        faq=[("What is the best Bitcoin miner for a beginner?", "A Bitaxe Gamma if you want the cheapest start and like to tinker a little. An Avalon Nano 3S or Braiins Mini Miner if you want a finished box with an app or screen."),
             ("Will a beginner miner make money?", "Don't expect it to. Small miners earn tiny amounts in a pool, or take a long-shot chance at a whole block solo. Treat it as a hobby and a way to learn."),
             ("How much power does a beginner miner use?", "About 18 to 140 W for the miners on this page, roughly a light bulb to a small heater. Each miner page shows the running cost."),
             ("Do I need to build a Bitaxe myself?", "No. The shops we track sell assembled units. A Gamma still asks you to join Wi-Fi and paste a Bitcoin address; a Nano 3S or Braiins box hides more of that behind an app or screen."),
             ("What should a beginner buy first besides the miner?", "A wallet address you control, 2.4 GHz Wi-Fi, and the power supply the listing requires. Check the model page before you pay: some cheap listings leave the supply out.")])
    q = sorted([m for m in NOISE if m in TRACKED and NOISE[m][0] <= 45], key=lambda m: (NOISE[m][0], MODELS[m]["watts"]))
    d["quiet"] = dict(label="Quiet", h1="Quietest Bitcoin miners",
        lede="Miners whose makers or sellers state a low noise level, quietest first. Good for a bedroom or office.",
        picks=[(m, NOISE[m][1] + ".") for m in q],
        title="Quietest Bitcoin miners for a bedroom or office",
        what="the quietest home Bitcoin miners by stated noise: Heatbit Canvas, Hammer BC04, Avalon Nano 3S",
        faq=[("What is the quietest Bitcoin miner?", f"Of the miners we track, the {SHORT[q[0]]}: {NOISE[q[0]][1][0].lower() + NOISE[q[0]][1][1:]}." if q else ""),
             ("Are Bitaxe miners quiet?", "They're small with one little fan, so they're fairly quiet, but shops don't publish a noise figure, so we don't rank them here."),
             ("How loud is 40 dB?", "About a quiet library or a soft hum. Lower power modes on most miners also lower the noise."),
             ("Can I put a quiet miner in a bedroom?", "A low stated dB helps, but fans still move air. Keep vents clear, and remember heater-class machines are louder at full power than desk miners."),
             ("Why isn't the Bitaxe Gamma on this list?", "Shops do not publish a noise figure for it, so we do not rank it here. Many owners still call it fairly quiet; that is not a measured dB number.")],
        hint="Noise figures are the makers' or sellers' own numbers, not our measurements. Lower power modes are usually quieter.")
    u = under_price(100)
    if u:
        d["under-100"] = dict(label="Under $100", h1="Best Bitcoin miners under $100",
            lede="In-stock miners under $100 right now, cheapest first. Prices are before shipping and tax.",
            picks=[(m, f"About {money(STATS[m]['per_th'])} per TH/s, {MODELS[m]['watts']:g} W of power.") for m in u],
            more=[m for m in under_price(150) if m not in u],
            title="Best Bitcoin miners under $100, in stock now",
            what="Bitcoin miners in stock under $100, checked every 6 hours, cheapest first",
            faq=[("What is the best Bitcoin miner under $100?", f"Right now the {SHORT[u[0]]}, in stock for {money(usd(STATS[u[0]]['best']))} at {sname(STATS[u[0]]['best']['seller'])}. Prices change, so check the shop."),
                 ("Is a cheap miner worth it?", "As a hobby and a solo-mining lottery ticket, yes. As income, no: small miners earn very little, and electricity costs money."),
                 ("Does the price include a power supply?", "Often, but not always. Check the listing details on each miner's page before you buy."),
                 ("Is the cheapest miner under $100 the best buy?", "Not always. Compare stated hashrate, watts, and whether a power supply is in the box. A slightly dearer listing can cost less once you add the missing supply."),
                 ("Will an under-$100 miner heat a room?", "No. These are desk machines of a few tens of watts. Room heat needs hundreds of watts; see the heater list.")])
    heat = [("avalon-mini-3", "Built like a baseboard heater. About 800 W, enough for a medium room."),
            ("heatbit-maxi", "All 1,500 W of its heat comes from mining, plus air purifying. For a bigger room."),
            ("heatbit-trio", "Space heater and air purifier in one, up to 1,500 W. Only 400 W of that is mining."),
            ("dcentral-stealthminer", "About 860 W through quiet Noctua fans on a normal 120 V outlet. Refurbished, ships from Canada."),
            ("avalon-q", "Most heat, about 1,674 W. Best for a garage or basement; louder at full power.")]
    d["heating-a-room"] = dict(label="Heating a room", h1="Which Bitcoin miners double as safe space heaters for a bedroom?",
        lede="Heater miners warm a room like an electric space heater while they mine. Bedroom, kids, and pets: same safety rules as any space heater.",
        picks=[x for x in heat if x[0] in TRACKED], heat=True,
        title="Safe Bitcoin heaters for a bedroom, kids and pets",
        what="Bitcoin heater miners for heating a room: Avalon Mini 3, Heatbit Maxi, Heatbit Trio, Avalon Q",
        faq=[("Which Bitcoin miners double as safe space heaters for a bedroom?", "The ones built as room heaters, used like any electric space heater: Avalon Mini 3 for a medium room, Heatbit Maxi or Trio for a bigger room, Avalon Q for a garage or basement. Safe means wall outlet, 3 feet of clear space, vents uncovered, and the CPSC advice to turn space heaters off while you sleep."),
             ("Which Bitcoin mining heaters are safe around kids and pets?", "No miner is a toy. Recommended practice is the same as a space heater: put it where it cannot be knocked over or blocked, keep cords out of reach, and supervise small children and pets. Prefer a quieter night mode if the maker lists one."),
             ("What is the best heater miner?", "For a medium room, the Avalon Mini 3 (about 800 W). For a bigger room, the Heatbit Maxi or Trio (up to 1,500 W). The Avalon Q gives the most heat but suits a garage or basement."),
             ("Does a heater miner heat as well as a space heater?", "Yes, watt for watt. Nearly all the electricity becomes heat, just like an electric heater."),
             ("Will it pay my heating bill?", "Part of it at best, and nothing is guaranteed. In a pool it earns small amounts that offset some of the power cost."),
             ("Is a heater miner safe in a bedroom?", "Use it like any electric space heater: wall outlet, 3 feet of clear space, vents uncovered. The US CPSC advises turning space heaters off while you sleep, so warm the room first or use a timer."),
             ("Is a heater miner safe around kids and pets?", "Treat it like a space heater: put it where it can't be knocked over or blocked, keep cords out of reach, and supervise small children.")],
        hint="Smaller heater miners like the Heatbit Canvas and Avalon Nano 3S warm a person or desk rather than a whole room: see all heater miners.")
    g = gift_groups()
    if g:
        cheap = g[0][2][0][0]
        nano = "avalon-nano-3s" if STATS.get("avalon-nano-3s", {}).get("best") else None
        d["gifts"] = dict(label="Gifts", h1="Bitcoin miner gift ideas by budget",
            lede="Home Bitcoin miners that make a fun gift for someone curious about Bitcoin, grouped by today's in-stock price. Small, low-power and easy to set up first.",
            picks=[x for _, _, xs in g for x in xs], groups=g, pre=gift_preorders(),
            title="Bitcoin miner gift ideas 2026: home miners by budget, in stock",
            what="Bitcoin miner gift ideas by budget (under $100, $100 to $300, $300 and up), in stock now",
            faq=[("What is a good Bitcoin miner to give as a gift?", f"For a small budget, the {SHORT[cheap]}, in stock for {money(usd(STATS[cheap]['best']))} at {sname(STATS[cheap]['best']['seller'])}."
                  + (f" For a finished box with an app and the power adapter included, the {SHORT[nano]} at {money(usd(STATS[nano]['best']))}." if nano and nano != cheap else "") + " Prices change, so check the shop."),
                 ("What does the person need to set it up?", "Home Wi-Fi (Bitaxe-style miners only join 2.4 GHz networks), a power outlet, and their own Bitcoin address to receive any rewards. Setup takes about an hour the first time."),
                 ("Will a miner pay for itself?", "Don't count on it. A small miner earns tiny amounts in a pool, or takes a long-shot chance at a whole block when solo mining. It's a hobby gift and a hands-on way to learn how Bitcoin works."),
                 ("Is a power supply included?", "Often, but not always. Check the listing details on each miner's page before you buy."),
                 ("Will it arrive before the holidays?", "In-stock miners usually ship within days, but shipping times depend on the shop and where you live. Pre-orders ship later, so check the ship date on the shop's page before you count on it.")],
            hint="Prices are today's cheapest in-stock price we found and move between groups as prices change.")
    for k, v in d.items():
        v["faq"] = [(a, b) for a, b in v["faq"] if b]
    return {k: v for k, v in d.items() if v["picks"]}


def faq_ld(faq):
    return {"@context": "https://schema.org", "@type": "FAQPage",
            "mainEntity": [{"@type": "Question", "name": q, "acceptedAnswer": {"@type": "Answer", "text": a}} for q, a in faq]}


def best_pills(current=None):
    return ('<nav class="browse best-row" aria-label="Best for"><span>Best for</span>' + "".join(
        f'<a href="/best/{k}/"' + (' aria-current="page"' if k == current else "") + f'>{esc(v["label"])}</a>' for k, v in BEST.items()) + "</nav>")


def best_advice(slug, b):
    """Buying advice in prose for the thinner best-for pages."""
    if slug == "beginners":
        return """<section class="g-prose" aria-labelledby="h-advice"><h2 id="h-advice">How to choose a first miner</h2>
<p>A beginner miner is a small computer that hashes. It will not pay a wage. The useful choice is how much tinkering you want, how much heat and noise you can live with, and whether the listing includes a power supply.</p>
<p>Open-source boards such as the Bitaxe Gamma are the cheapest way in. You join a 2.4 GHz Wi-Fi network, paste your own Bitcoin address, and watch a dashboard. Finished boxes such as the Avalon Nano 3S or Braiins Mini Miner cost more and ask less of you on day one. Either way, start with the <a href="/guides/bitaxe-setup/">setup checklist</a> and decide <a href="/guides/solo-vs-pool-mining/">solo or pool</a> before you expect a payout.</p>
<p>Tradeoff: the cheapest unit is not always the cheapest to run. Check watts on the model page, and read <a href="/guides/is-home-mining-worth-it/">whether home mining is worth it</a> at your electricity price. If the budget is tight, compare today's <a href="/best/under-100/">miners under $100</a>.</p>
</section>"""
    if slug == "quiet":
        return """<section class="g-prose" aria-labelledby="h-advice"><h2 id="h-advice">What quiet actually means here</h2>
<p>This list uses only noise figures the maker or a shop published. We do not invent a decibel number for a Bitaxe just because owners call it quiet. Lower power modes usually slow the fans, so a miner's loudest stated figure is the one to plan a bedroom around.</p>
<p>Tradeoff: the quietest machines are often heaters with no fans, or desk miners with a low stated dB, and they cost more than a bare Gamma. A silent heater still needs space-heater placement. The full table, with sources, is on <a href="/guides/bitaxe-noise/">how loud home miners are</a>.</p>
</section>"""
    if slug == "under-100":
        return """<section class="g-prose" aria-labelledby="h-advice"><h2 id="h-advice">Buying under $100</h2>
<p>This page only lists miners that are in stock under $100 at the last check, cheapest first. Prices move, so a model can leave the list between updates. Shipping and tax are extra, and a missing power supply can erase the saving.</p>
<p>Tradeoff: under $100 usually means a small solo lottery miner, not a room heater and not a machine with meaningful pool income. Read the model page for hashrate, watts, and what is in the box. If you can stretch the budget, the <a href="/best/beginners/">beginner list</a> includes finished boxes that cost more and ask less setup.</p>
</section>"""
    if slug == "heating-a-room":
        return """<section class="g-prose" aria-labelledby="h-advice"><h2 id="h-advice">Which Bitcoin miners double as safe space heaters for a bedroom?</h2>
<p>A heater miner is an electric space heater that happens to mine. Watt for watt it makes the same heat as a space heater of the same power. For a bedroom, pick a unit whose stated noise and heat fit the room, plug it straight into the wall, leave 3 feet of clear space, and follow the US CPSC advice to turn space heaters off while you sleep. Warm the room first, or use a timer.</p>
<p>Kids and pets need the same caution as with any space heater: a stable spot, cords out of reach, vents uncovered, and supervision for small children. Ranked picks below are the room-heater models we track, with today's prices. Smaller desk miners warm a person, not a bedroom. Size the room with the <a href="/heat-calculator/">heat calculator</a>, read <a href="/guides/how-heater-miners-work/">how heater miners work</a>, and see <a href="/guides/bitcoin-mining-heat-your-home/">whether mining to heat your home saves money</a>.</p>
</section>"""
    return ""


def build_best(slug):
    b = BEST[slug]
    path = f"/best/{slug}/"
    trail = [("Home", "/"), ("Best for", "/best/"), (b["label"], path)]
    title = f"{b['title']} ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = shorten(f"Ranked picks: {b['what']}. Live prices and stock, updated every 6 hours.", 158)
    if b.get("groups"):
        cards = "".join(f'<h2 id="h-{gid}">{esc(label)}</h2><div class="cards">' + "".join(hub_card(m, heat=False, rank=i + 1, why=why, buy=True) for i, (m, why) in enumerate(xs)) + "</div>"
                        for gid, label, xs in b["groups"])
        if b.get("pre"):
            cards += ('<h2 id="h-pre">Pre-order only</h2><p class="hint">These can be ordered now but ship later. Check the ship date on the shop before counting on it for a holiday.</p><div class="cards">'
                      + "".join(hub_card(m, heat=False) for m in b["pre"]) + "</div>")
    else:
        cards = '<div class="cards">' + "".join(hub_card(m, heat=b.get("heat", False), rank=i + 1, why=why, buy=True) for i, (m, why) in enumerate(b["picks"])) + "</div>"
    more = b.get("more") or []
    more_html = (f'<section aria-labelledby="h-more"><h2 id="h-more">Just over $100</h2><div class="cards">{"".join(hub_card(m, heat=False, buy=True) for m in more)}</div></section>') if more else ""
    faq_html = "".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in b["faq"])
    hint = f'<p class="hint">{esc(b["hint"])}</p>' if b.get("hint") else ""
    advice = best_advice(slug, b)
    if slug == "gifts":
        hint += '<p class="hint">Next steps for a new owner: <a href="/guides/bitaxe-setup/">first-hour setup checklist</a> · <a href="/guides/bitcoin-mining-pools/">which pool to use</a> · <a href="/deals/">Best deals</a></p>'
    if slug == "quiet":
        hint += '<p class="hint">Full noise table with sources and buy links: <a href="/guides/bitaxe-noise/">how loud are home Bitcoin miners?</a></p>'
    top, safe = "", ""
    if slug == "heating-a-room":
        top = (G.tldr(["<b>Medium room:</b> Avalon Mini 3 (about 800 W). <b>Bigger room:</b> Heatbit Maxi or Trio (up to 1,500 W).",
                       "Watt for watt it heats like a space heater, and pays a little back.",
                       'Bedroom, kids or pets? Treat it like any space heater. <a href="#h-safe">Safety basics ↓</a>']))
        noise_bits = [f'{esc(SHORT[m])}: {esc(NOISE[m][1][:1].lower() + NOISE[m][1][1:])}' for m in ("heatbit-canvas", "heatbit-trio", "avalon-mini-3", "heatbit-maxi") if m in NOISE and m in TRACKED]
        safe = G.section("h-how", "How a heater miner heats a room", G.fig(G.heat_room_svg(800), "An 800 W miner puts out about the same heat as an 800 W space heater, and mines while it does.")
                         + '<p><a href="/guides/how-heater-miners-work/">How heater miners work →</a></p>')
        safe += G.section("h-safe", "Recommended Bitcoin mining heaters safe around kids and pets",
                         "<p>Same rules as any electric space heater (" + g_ext(CPSC_HEATER_URL, "US CPSC") + "):</p>" + heater_safety_cards()
                         + (f'<p class="hint">Stated noise: {"; ".join(noise_bits)}. <a href="/guides/bitaxe-noise/">Full noise table</a> · <a href="/guides/how-heater-miners-work/">How heater miners work</a>.</p>' if noise_bits else ""))
    body = f"""<article>
<header class="hero"><h1>{esc(b['h1'])}</h1>
<p class="lede">{esc(b['lede'])}</p>
<p class="meta">checked {tag_time(latest['generated_at'])}</p>
{best_pills(slug)}
{rate_box()}</header>
{top}
{advice}
{aff_note_for([STATS[m]["best"] for m, _ in (sum((xs for _, _, xs in b["groups"]), []) if b.get("groups") else b["picks"])] + [STATS[m]["best"] for m in (b.get("more") or [])])}
<section aria-label="Ranked picks">{cards}{hint}</section>
{more_html}
{safe}
<section id="faq" aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>{faq_html}</section>
<section class="guides-line"><p>Browse: <a href="/miners/">All miners</a> · <a href="/solo-miners/">Solo</a> · <a href="/pool-miners/">Pool</a> · <a href="/heater-miners/">Heaters</a> · <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a></p>
<p class="hint">Hashrate and watts are the sellers' stated figures. Prices are before shipping and tax. Pool and power figures are estimates; {EARN_NOTE.lower()}</p></section>
</article>"""
    items = [(SHORT[m], f"/models/{m}/") for m, _ in b["picks"]]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist(b["h1"], items), faq_ld(b["faq"])])


BEST = {}


# ---------------------------------------------------------------------------------------------
# llms.txt: plain-text summary for AI assistants and search tools
# ---------------------------------------------------------------------------------------------
def stale_price_note(o):
    """Short llms.txt caveat so assistants do not quote a carried-forward shop price as live."""
    if not o or not o.get("stale"):
        return ""
    checked = o.get("checked_at")
    if checked:
        return f" (may be out of date; last checked {fmt_time(checked)})"
    return " (may be out of date)"


def miner_line(m):
    st = STATS[m]
    if st["best"]:
        p = f'in stock from {money(usd(st["best"]))} at {sname(st["best"]["seller"])}{stale_price_note(st["best"])}'
    elif st["low_any"]:
        p = (f'not in stock; lowest listed {money(usd(st["low_any"]))} at {sname(st["low_any"]["seller"])} '
             f'({STATUS[st["low_any"]["stock_status"]].lower()}){stale_price_note(st["low_any"])}')
    else:
        p = "no listings"
    mm = MODELS[m]
    hr = model_hashrate_ths(mm)
    hr_txt = f"≈{hr:g} TH/s" if hr else "hashrate n/a"
    pth = f"{money(st['per_th'])} per TH/s" if st["per_th"] else "– per TH/s"
    return f"- [{SHORT[m]}]({BASE}/models/{m}/): {hr_txt}, ≈{mm['watts']:,g} W; {p}; {pth}"


def solo_llms():
    if not SOLO_WINS:
        return ""
    w = SOLO_WINS[0]
    return f" Last solo win: {fmt_date(w['time'])} (pool: {w['pool']}; device: {win_device(w)[0].split(': ', 1)[1]}); {len(wins_last_year())} in the past 12 months."


def build_llms():
    live = [m for m in TRACKED if m not in NOINDEX_MODELS]
    cats = "\n".join(f"- [{h1}]({BASE}{path})" for _, path, _, h1, _, _ in CATS)
    bests = "\n".join(f"- [{v['h1']}]({BASE}/best/{k}/)" for k, v in BEST.items())
    answers = "\n".join(f"- {v['faq'][0][0]} {v['faq'][0][1]} ({BASE}/best/{k}/)" for k, v in BEST.items())
    head = f"""# Bitaxe Radar

> Price and stock tracker for small home Bitcoin miners (Bitaxe, NerdQaxe, Nerdaxe) and heater and home miners (Avalon, Heatbit, Braiins, Hammer). Prices come from each shop's own pages and are checked every 6 hours. Prices are before shipping and tax. Last update: {latest['generated_at']}.

Bitaxe Radar is independent. Some shop links are affiliate links; they never change prices or rankings. Mining earnings are never guaranteed: small miners are a solo "lottery", and pool payouts change with Bitcoin's price and network difficulty.

## Browse by type
{cats}
- [All miners, with filters]({BASE}/miners/)
- [Find my miner: 3-question quiz]({BASE}/find-my-miner/)
- [Price alerts]({BASE}/alerts/)
- [Deals and price drops]({BASE}/deals/)
- [Everything in stock]({BASE}/in-stock/)

## Best for
{bests}

## Quick answers
{answers}

## Miners and current best price
{chr(10).join(miner_line(m) for m in live)}

## Guides
- [Is home mining worth it?]({BASE}/guides/is-home-mining-worth-it/): depends on your electricity price; each miner page has a break-even power price.
- [Solo odds calculator]({BASE}/solo-odds/): chance of finding a block per day, per year and over 5 years for any hashrate, from the live network hashrate. Solo mining is a lottery.
- [Solo block wins]({BASE}/solo-wins/): recent Bitcoin blocks found by solo miners, with date, pool (the service the winner mined through), reward and device (only when the winner shared it). Documented Bitaxe wins are listed separately, because the blockchain does not record the mining device.{solo_llms()}
- [Can solar power a Bitcoin miner?]({BASE}/guides/solar-bitcoin-mining/): yes. How many 400 W panels each miner needs (example: 4 peak sun hours, 14% losses), sun hours, batteries, daytime-only running, and a worked energy example.
- [Mining to heat your home]({BASE}/guides/bitcoin-mining-heat-your-home/): a miner heats like an electric space heater and pays a little back; it beats a space heater but usually not a heat pump (DOE: about 50% less electricity).
- [Solo vs pool mining]({BASE}/guides/solo-vs-pool-mining/): solo is a lottery for a whole block; pool pays small, steady amounts.
- [Which mining pool should I use?]({BASE}/guides/bitcoin-mining-pools/): Public Pool (solo, no fee), Solo CKPool (solo, 2%), Parasite Pool (hybrid: 1 BTC to the block finder, no fee), OCEAN (shared, 2%, 1% with DATUM), Braiins Pool (FPPS, 2.5%), with live sats per day per miner.
- [Is my Bitaxe normal?]({BASE}/guides/is-my-bitaxe-normal/): stock hashrate per board from the AxeOS firmware (Gamma 601/602 about 1.07 TH/s at 525 MHz), fan target 60°C, overheat stop above 75°C; checks for used miners.
- [Bitaxe setup: first-hour checklist]({BASE}/guides/bitaxe-setup/): join the Bitaxe_XXXX setup Wi-Fi (2.4 GHz only), set the pool and your own Bitcoin address (default pool public-pool.io:21496, backup solo.ckpool.org:3333), then check shares, hashrate and temps.
- [Bitaxe and NerdQaxe firmware compared]({BASE}/guides/bitaxe-firmware/): AxeOS (official Bitaxe firmware, GPL-3.0, v2.15.4), the NerdQAxe firmware (official for Nerd*axe boards, v1.1.0.1), AxeForge (community NerdQaxe++ firmware) and NerdMiner v2 (ESP32-only toy); how to update safely.
- [Bitaxe chips compared]({BASE}/guides/bitaxe-chips/): which BM1366, BM1368, BM1370 or BM1373 chip each home miner uses, power per TH/s (J/TH) and today's cheapest price.
- [What power supply does a Bitaxe need?]({BASE}/guides/bitaxe-power-supply/): 5V barrel (Gamma, Gamma Duo, Nerdaxe Gamma) vs 12V XT30 (GT 801, Naja Duo, NerdQaxe++), supply size per model, cheapest listing with the supply in the box.
- [Best Bitaxe monitoring apps]({BASE}/guides/bitaxe-monitoring-apps/): HashWatcher, Bitaxe Baller, Miner Monitor, AxeSentry and Traxe compared (platforms, prices, alerts, remote access).
- [How loud are home Bitcoin miners?]({BASE}/guides/bitaxe-noise/): stated dB by model (maker/seller figures only), quietest first, with today's price and buy links.
- [How heater miners work]({BASE}/guides/how-heater-miners-work/): a miner turns its electricity into heat like a space heater.
- [Room heat calculator]({BASE}/heat-calculator/): room size in, heat needed (about 10 W per sq ft as a rule of thumb) and which tracked miners can heat it.
- [Should I mine? calculator]({BASE}/calculator/): daily and monthly mining revenue, power cost, net profit and payback for tracked home miners and hosted Antminer S21 Pro / S21 XP. Uses live hashprice when the browser can reach mempool.space, otherwise the last network snapshot. The 2028 halving cuts the block subsidy in half. Not financial advice.
- [Price per TH/s leaderboard]({BASE}/price-per-th/): miners ranked by price per stated TH/s at today's cheapest in-stock price, with J/TH and a check against the lowest price we have logged.
- [Where to buy a Bitaxe]({BASE}/where-to-buy-bitaxe/)
- [How we track prices]({BASE}/how-we-track/)
- [All guides]({BASE}/guides/)
- [Beginner glossary]({BASE}/glossary/)
- [All shops we check]({BASE}/sellers/)
- [Shop info pages]({BASE}/shops/)
- [Bitcoin mining news]({BASE}/news/)

## Optional
- [Full details for every miner]({BASE}/llms-full.txt)
- Contact: {CONTACT}
"""
    (SITE / "llms.txt").write_text(head)
    parts = [head.replace("## Optional\n- [Full details for every miner](" + BASE + "/llms-full.txt)\n", "## Optional\n"), "\n## Miner details\n"]
    for m in live:
        mm, cp, st = MODELS[m], MODEL_COPY[m], STATS[m]
        offers = "\n".join(f"  - {sname(o['seller'])}: {money(o['price'], o['currency'])}" + (f" (≈ {money(usd(o))})" if o["currency"] != "USD" and usd(o) else "")
                           + f", {STATUS[o['stock_status']].lower()}{stale_price_note(o)}" for o in sort_offers(st["offers"]))
        tags = ", ".join(h1 for _, _, _, h1, members, _ in CATS if m in members)
        e = earn(m)
        est = (f"\nEstimate (changes with Bitcoin price and network difficulty): pool about {E.fmt_usd(e['pool']['usd_month_shown'])}/month before electricity; "
               f"power about {E.fmt_usd(e['power'])}/month at ${E.POWER_RATE:.2f}/kWh.") if e else ""
        noise = f"\nNoise: {NOISE[m][1]}." if m in NOISE else ""
        parts.append(f"\n### {SHORT[m]}\n{BASE}/models/{m}/\n{cp['intro']}\nBest for: {cp['who']}\nGood for: {tags}.{noise}{est}\nPrices:\n{offers}\n")
    (SITE / "llms-full.txt").write_text("".join(parts))


def guide_ld(path, headline, desc):
    return {"@context": "https://schema.org", "@type": "Article", "headline": headline, "description": desc, "url": BASE + path,
            "datePublished": GUIDE_UPDATED, "dateModified": GUIDES_REFRESHED, "image": f"{BASE}/og-image.png",
            "author": {"@type": "Organization", "name": "Bitaxe Radar", "url": BASE + "/"},
            "publisher": {"@type": "Organization", "name": "Bitaxe Radar", "url": BASE + "/"}}


GUIDES_REFRESHED = "2026-12-25"   # prose and FAQ expansion for indexing; data facts keep their own "checked" dates
CPSC_HEATER_URL = "https://www.cpsc.gov/Newsroom/News-Releases/2026/Keep-Warm-and-Safe-This-Winter-Tips-for-Using-Generators-Furnaces-and-Space-Heaters"


def iso_day(iso):
    d = datetime.strptime(iso, "%Y-%m-%d")
    return f"{d:%b} {d.day}, {d.year}"


def g_chips(minutes, updated=GUIDES_REFRESHED, live=False, checked=None):
    out = [f"⏱ {minutes}-min read", f'Updated <time datetime="{updated}">{iso_day(updated)}</time>']
    if live:
        out.append(("live", "Live prices"))
    if checked:
        out.append(checked)
    return out


def a_an(word):
    """Article for a model name or a number of watts ('an Avalon', 'an 800 W')."""
    return "an" if str(word)[:1].lower() in "aeiou8" else "a"


def g_ext(url, text):
    return f'<a href="{esc(url)}" rel="nofollow noopener" target="_blank">{text}</a>'


def buy_box(picks, title="Best price today", note=""):
    """'Buy here' box for a guide: today's cheapest in-stock listing per model (pre-order if none in stock), with the
    shop's normal link through offer_link (affiliate code only where the shop already has one). picks: (model id, why)."""
    rows = []
    for mid, why in picks:
        if mid not in TRACKED:
            continue
        st = STATS[mid]
        o = st["best"]
        if not o:
            pre = [x for x in st["offers"] if x["stock_status"] in ("preorder", "backorder") and usd(x) is not None]
            if not pre:
                continue
            o = min(pre, key=usd)
        conv = o["currency"] != "USD" and usd(o) is not None
        price = money(o["price"], o["currency"]) + (f"<small>≈ {money(usd(o))}</small>" if conv else "")
        rows.append(f'<div class="g-buy-row" data-reveal-item><div class="g-buy-img">{model_img(mid)}</div>'
                    f'<div class="g-buy-name"><a href="/models/{mid}/">{esc(SHORT[mid])}</a><small>{esc(why)}</small></div>'
                    f'<div class="g-buy-price">{price}</div>'
                    f'<div class="g-buy-at">at <strong>{esc(sname(o["seller"]))}</strong> {badge(o["stock_status"])}</div>'
                    f'<div class="g-buy-go">{offer_link(o, ("Buy at " if in_stock(o) else "Pre-order at ") + sname(o["seller"]) + " ↗")}</div></div>')
    rows = rows[:3]   # three fit side by side on desktop
    if not rows:
        return ""
    picked = []
    for mid, _why in picks:
        if mid not in TRACKED:
            continue
        st = STATS[mid]
        o = st["best"]
        if not o:
            pre = [x for x in st["offers"] if x["stock_status"] in ("preorder", "backorder") and usd(x) is not None]
            o = min(pre, key=usd) if pre else None
        if o:
            picked.append(o)
    return (f'<section class="g-buy" aria-labelledby="h-buy" data-reveal><div class="g-buy-h"><h2 id="h-buy">{title}</h2>'
            f'<p class="hint">checked {tag_time(latest["generated_at"])}</p></div>'
            f'{aff_note_for(picked)}'
            f'<div class="g-buy-rows">{"".join(rows)}</div>'
            f'<p class="hint">{note}Prices before shipping and tax.</p></section>')


def hero_img(mid):
    return model_img(mid, lazy=False) if mid in MODEL_IMG else ""


def heater_safety_cards():
    """Space-heater safety basics from the US CPSC (Jan 2026 winter release), applied to heater miners. No model-specific claims."""
    return G.cards([
        ("🔌", "Straight into the wall", "No extension cord or power strip. Big units on their own circuit.", "yellow"),
        ("📏", "3 feet of clear space", "Keep beds and curtains back. Never cover the vents.", "blue"),
        ("😴", "Off while you sleep", "The CPSC's advice for any space heater. Warm the room first, or use a timer.", "purple"),
        ("🧒", "Kids and pets", "Somewhere it can't be knocked over or blocked. Supervise small children.", "green"),
        ("🤫", "Pick a quiet one", "Low stated dB or a night mode for bedrooms.", "orange"),
        ("📘", "Follow the manual", "The maker's placement and circuit guidance comes first.", "red"),
    ])


def build_guide_heaters():
    path = "/guides/how-heater-miners-work/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("How heater miners work", path)]
    title = "How Bitcoin heater miners work, and are they safe in a bedroom? | Bitaxe Radar"
    desc = "A Bitcoin heater miner heats a room like an electric space heater while it mines. How it works, bedroom and kid and pet safety, and today's prices."
    ex = [m for m in ("avalon-nano-3s", "avalon-mini-3", "heatbit-maxi", "avalon-q") if m in HOME_TRACKED]
    chart = G.bars([(f'<a href="/models/{m}/">{esc(SHORT[m])}</a><small>≈{MODELS[m]["watts"]:,g} W stated</small>', btu(MODELS[m]["watts"]),
                     f'{btu(MODELS[m]["watts"]):,.0f} BTU/h', "orange") for m in ex],
                   max([btu(MODELS[m]["watts"]) for m in ex] or [1]), caption="Heat = stated watts × 3.412, at full power.") if ex else ""
    noise_bits = [f'{esc(SHORT[m])}: {esc(NOISE[m][1][:1].lower() + NOISE[m][1][1:])}' for m in ("heatbit-canvas", "heatbit-trio", "avalon-mini-3") if m in NOISE and m in TRACKED]
    faq = [("Is a Bitcoin heater miner safe in a bedroom?", "Use it like any electric space heater: wall outlet, 3 feet of clear space, vents uncovered. The US CPSC advises turning space heaters off while you sleep, so warm the room first or use a timer."),
           ("Are heater miners safe around kids and pets?", "Treat it like a space heater: put it where it can't be knocked over or blocked, keep cords out of reach, and supervise small children."),
           ("Does a heater miner heat as well as a space heater?", "Yes, watt for watt. Nearly all the electricity becomes heat."),
           ("Will it pay my heating bill?", "Part of it at best, and nothing is guaranteed.")]
    picks = [(m, w) for m, w in (("avalon-mini-3", "Medium room, about 800 W"), ("heatbit-trio", "Heater and air purifier in one"), ("heatbit-maxi", "Bigger room, up to 1,500 W"), ("avalon-nano-3s", "Desk-size warmth, quiet"))]
    body = f"""<article>
{G.hero("How a Bitcoin heater miner works", "It's an electric space heater that mines Bitcoin while it warms your room.", g_chips(2, live=True), hero_img("avalon-mini-3"))}
{G.tldr(["Nearly every watt becomes heat. A 1,000 W miner warms a room like a 1,000 W space heater.",
         "While it heats, it mines. In a pool it pays a little back.",
         'Bedroom, kids or pets? Treat it like any space heater. <a href="#h-safe">Safety basics ↓</a>'])}
{G.section("h-1", "Electricity in, heat out", G.fig(G.heat_room_svg(1000), "Power in, the same power out as heat.") + chart)}
{G.section("h-2", "Where the money comes from", G.steps([
        ("🔌", "Plug in", "Pick a heat level, like a heater."),
        ("⚙️", "The chip mines", "Mining work makes the heat."),
        ("🤝", "A pool pays a little", 'Small payouts trim the bill. <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a>')]))}
{G.section("h-safe", "Safe in a bedroom, or around kids and pets?", "<p>Same rules as any electric space heater (" + g_ext(CPSC_HEATER_URL, "US CPSC") + "):</p>" + heater_safety_cards()
           + (f'<p class="hint">Stated noise: {"; ".join(noise_bits)}. <a href="/guides/bitaxe-noise/">Full noise table</a>.</p>' if noise_bits else ""))}
{G.section("h-3", "What it won't do", G.cards([
        ("💸", "Cover your whole bill", "Earnings move with Bitcoin's price. No promises.", "red"),
        ("♨️", "Beat a heat pump", "A heat pump makes more heat per watt.", "blue"),
        ("☀️", "Pay off in summer", "No heat needed = paying just to mine.", "yellow")]))}
{G.section("h-4", "Before you buy", G.cards([
        ("📐", "Size", "300–800 W: small or medium room. 1,500 W: a full space heater on high.", "orange"),
        ("⚡", "Circuit", "A US 15 A, 120 V circuit carries about 1,440 W continuously.", "yellow"),
        ("📦", "Stock", "Many sell out before winter.", "green")]))}
{buy_box(picks, "Heater miners, best price today")}
{G.faq(faq, esc)}
{G.more([("/best/heating-a-room/", "Which miners are safe bedroom space heaters?"), ("/heat-calculator/", "Which one fits my room?"), ("/guides/bitcoin-mining-heat-your-home/", "Miner vs space heater vs heat pump"), ("/guides/solar-bitcoin-mining/", "Can solar power a Bitcoin miner?"), ("/heater-miners/", "All heater miners")])}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "How a Bitcoin heater miner works", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


def build_guide_pool():
    path = "/guides/solo-vs-pool-mining/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Solo vs pool mining", path)]
    title = "Solo vs pool mining, explained simply | Bitaxe Radar"
    desc = "Solo vs pool Bitcoin mining in plain words: solo is a lottery for a whole block, pool pays small steady amounts. Which suits a Bitaxe or a heater miner."
    ex = [m for m in ("bitaxe-gamma", "avalon-nano-3s", "avalon-mini-3", "avalon-q") if m in TRACKED]
    yrs = {m: lottery_years(m) for m in ex}
    chart = G.bars([(f'<a href="/models/{m}/">{esc(SHORT[m])}</a><small>≈{MODELS[m]["hashrate_ths"]:g} TH/s</small>', math.log10(yrs[m] + 1),
                     f"~{sig2(yrs[m])} yrs", "blue") for m in ex], max([math.log10(v + 1) for v in yrs.values()] or [1]),
                   caption=f"Average wait for one solo block (log scale), assuming a {NETWORK_EH_ILLUSTRATION:,} EH/s network (mempool.space showed {NETWORK_EH_SEEN} on Oct 21, 2026). "
                           "It's an average: a block could come tomorrow or never.") if ex else ""
    picks = [("bitaxe-gamma", "The usual solo lottery ticket"), ("avalon-nano-3s", "Quiet desk miner, solo or pool"), ("avalon-mini-3", "Room heater that pool-mines")]
    body = f"""<article>
{G.hero("Solo vs pool mining", "Every miner can run one of two ways. One is a lottery ticket, the other a small, steady paycheck.", g_chips(1, live=True), hero_img("bitaxe-gamma"))}
{G.tldr(["<b>Solo:</b> find a whole block yourself (about 3.125 BTC plus fees) or get nothing.",
         "<b>Pool:</b> share the work with thousands of miners and get small, regular payouts, minus a fee.",
         "Tiny miners usually go solo. Heater miners usually pool. You can switch anytime."])}
{G.section("h-s", "The two ways, in one picture", G.fig(G.solo_pool_svg(), "Same miner, same odds of finding a block. Only the payout changes."))}
{G.section("h-p", "Side by side", G.vs(
        ("🎟", "Solo", "The lottery", ["Whole block reward, or nothing", "Tiny odds, but small miners have won"], "orange"),
        ("🤝", "Pool", "The steady paycheck", ["Small payouts for the work you did", "Minus a pool fee (often about 2%)"], "blue")))}
{G.section("h-odds", "How long is the solo wait?", chart)}
{G.section("h-w", "Which should you pick?", G.cards([
        ("🟧", "Bitaxe and tiny miners", 'Usually solo. A pool would pay them very little. <a href="/solo-miners/">Best for solo</a>', "orange"),
        ("🔥", "Heater miners", 'Usually pool, so heat you\'d pay for anyway earns a little back. <a href="/pool-miners/">Best for pool</a>', "red"),
        ("🔁", "Switch anytime", "It's a setting in the miner (the pool address), not a different device.", "green")])
    + "<p>Solo is a lottery for a whole block: about 3.125 BTC plus fees if your miner finds one, and nothing if it does not. A shared pool pays a small slice of blocks the pool finds, minus a fee. The miner and the odds of contributing a block do not change; only the payout rule does.</p>"
    + "<p>A tiny desk miner usually solo mines because a pool share would be a few cents. A heater miner usually pool mines because the machine is already running for heat, and a steady trickle is easier to live with than a lottery. You can change the pool address later. Setup still needs your own Bitcoin address; see the <a href=\"/guides/bitcoin-mining-pools/\">pool guide</a> and the <a href=\"/solo-odds/\">odds calculator</a>.</p>")}
{G.faq([("Is solo mining profitable?", "Treat it as a lottery, not income. Most solo miners never find a block. The chance rises with hashrate and stays small."),
        ("Does a pool pay every day?", "Shared pools such as Braiins aim for regular payouts. Solo pools pay only if your miner finds a block."),
        ("Can I switch from solo to pool?", "Yes. Change the pool address in the miner and keep your own Bitcoin address or the pool username the pool requires.")], esc)}
{buy_box(picks)}
{G.more([("/guides/bitcoin-mining-pools/", "Which mining pool should I use?"), ("/guides/how-heater-miners-work/", "How a heater miner works"), ("/solo-odds/", "Solo odds calculator"), ("/miners/", "All miner prices")],
        "Not financial advice. Earnings aren't guaranteed.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Solo vs pool mining, explained simply", desc), faq_ld([
        ("Is solo mining profitable?", "Treat it as a lottery, not income. Most solo miners never find a block. The chance rises with hashrate and stays small."),
        ("Does a pool pay every day?", "Shared pools such as Braiins aim for regular payouts. Solo pools pay only if your miner finds a block."),
        ("Can I switch from solo to pool?", "Yes. Change the pool address in the miner and keep your own Bitcoin address or the pool username the pool requires.")])], lastmod=GUIDES_REFRESHED, og_type="article")


def build_guide_worth():
    path = "/guides/is-home-mining-worth-it/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Is it worth it?", path)]
    title = "Is home Bitcoin mining worth it at your electricity price? | Bitaxe Radar"
    desc = "Is a home Bitcoin miner worth it? It depends on your power price. Plain answer with live break-even prices, the solo lottery and the heat offset."
    if not (NET and NET_OK):
        return
    ex = [m for m in ("bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s", "hammer-thor-p2", "gekko-kbox-22", "gekko-kbeast-50", "avalon-mini-3", "avalon-q") if m in TRACKED]
    be = {m: E.breakeven_rate(MODELS[m]["hashrate_ths"], mine_watts(m), NET) for m in ex}
    rows = "".join(f'<tr><td><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num">{E.fmt_usd(earn(m)["pool"]["usd_month_shown"])}</td>'
                   f'<td class="num" data-calc="power"{calc_attrs(m)}>{E.fmt_usd(earn(m)["power"])}</td>'
                   f'<td class="num net {net_cls(m)}" data-calc="netnum"{calc_attrs(m)}>{E.net_short(MODELS[m]["hashrate_ths"], mine_watts(m), NET)}</td>'
                   f'<td class="num">{E.fmt_rate(be[m])}</td></tr>' for m in ex)
    tbl = (f'<div class="tablewrap"><table class="calc-tbl"><thead><tr><th>Miner</th><th class="num">Pool /mo</th><th class="num">Power /mo</th><th class="num">Net /mo</th><th class="num">Break-even /kWh</th></tr></thead>'
           f'<tbody>{rows}</tbody></table></div>'
           f'<p class="hint">Pool estimate minus a 2% fee and a 10% safety margin. Power 24/7 at full draw. {EARN_NOTE}</p>')
    chart = G.bars([(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>', be[m], f"{E.fmt_rate(be[m])}", "green" if be[m] >= E.POWER_RATE else "orange") for m in ex],
                   max(max(be.values()), E.POWER_RATE) * 1.1, marker=(E.POWER_RATE, f"Example power price: {E.fmt_rate(E.POWER_RATE)}/kWh"),
                   caption="Below its break-even price, a miner's pool estimate covers its power bill.")
    g = "bitaxe-gamma" if "bitaxe-gamma" in TRACKED else ex[0]
    so = E.solo_odds(MODELS[g]["hashrate_ths"], NET)
    h = next((m for m in ("avalon-mini-3", "heatbit-maxi", "avalon-q") if m in TRACKED), None)
    heat_txt = "If you'd run electric heat anyway, the power is a cost you'd pay regardless."
    if h:
        heat_txt = (f"{a_an(SHORT[h]).capitalize()} {esc(SHORT[h])} heats like {a_an(str(mine_watts(h)))} {mine_watts(h):,g} W space heater "
                    f'(<b data-calc="heat"{calc_attrs(h)}>{E.fmt_usd(E.heat_value_month(mine_watts(h)))}</b>/mo at <span data-calc="rate">{E.fmt_rate(E.POWER_RATE)}</span>/kWh) '
                    f"and pays back about {E.fmt_usd(earn(h)['pool']['usd_month_shown'])}/mo.")
    faq = [("Is home Bitcoin mining worth it?", "Usually not for the money at typical US power prices. It can make sense with very cheap power, as a heater you'd run anyway, or as a hobby and lottery ticket."),
           ("What electricity price makes mining break even?", "It depends on the miner. For the miners here it's roughly "
            f"${min(be.values()):.2f} to ${max(be.values()):.2f} per kWh today, and it moves with Bitcoin's price and difficulty."),
           ("Does a heater miner save money?", "Only against electric heat you'd use anyway; then mining is a small rebate. A heat pump or gas is usually cheaper heat.")]
    picks = [("bitaxe-gamma", "Cheap solo lottery ticket"), ("avalon-mini-3", "Mines and heats a room"), ("avalon-nano-3s", "Quiet desk miner and small heater")]
    body = f"""<article>
{G.hero("Is home mining worth it?", "For the money alone, usually not at typical US power prices. It comes down to your power price, the heat, or the lottery.", g_chips(2, live=True), hero_img("avalon-mini-3"), rate_box())}
{G.tldr([f"Break-even power prices today: about <b>${min(be.values()):.2f} to ${max(be.values()):.2f}/kWh</b>. Pay more and you lose money.",
         "Need the heat anyway? Then mining is a small rebate on it.",
         "Solo is a lottery ticket, not income."])}
{G.section("h-p", "It depends on your power price", chart + '<p>Type your price above and the table updates. <a href="/miners/#rate">Check every miner at your price →</a></p>' + tbl)}
{G.section("h-why", "Why the answer depends on your power price",
    "<p>A home miner turns electricity into hashes and heat. The pool estimate is what a shared pool might pay for those hashes. If that estimate is smaller than the power bill, mining loses money unless you wanted the heat anyway or you treat the machine as a hobby. Break-even is the electricity price where the pool estimate covers the power. It moves when Bitcoin's price or network difficulty moves, so the table on this page is today's snapshot, not a promise.</p>"
    "<p>Cheap power, unused solar, or heat you would buy anyway can change the math. A high US residential rate usually does not. Check your own rate in the box above, then read <a href=\"/guides/solar-bitcoin-mining/\">whether solar can power a miner</a> and <a href=\"/guides/bitcoin-mining-heat-your-home/\">whether mining can heat a home for less</a>.</p>")}
{G.section("h-s", "Three reasons people mine anyway", G.cards([
        ("🎟", "The lottery", f"A {esc(SHORT[g])} has about a 1 in {E.fmt_big(so['one_in_year'])} chance a year at a block worth about {block_usd_text(so)}.", "orange"),
        ("🔥", "The heat", heat_txt + ' <a href="/guides/bitcoin-mining-heat-your-home/">Heat your home</a>', "red"),
        ("⚡", "Cheap or spare power", 'Below break-even, mining beats the bill. <a href="/guides/solar-bitcoin-mining/">Solar</a>', "green")]))}
{buy_box(picks)}
{G.faq(faq, esc)}
{G.more([("/heater-miners/", "Heater miners"), ("/best/heating-a-room/", "Best for heating a room"), ("/solo-odds/", "Solo odds calculator"), ("/price-per-th/", "Price per TH/s")],
        "Not financial advice. Earnings aren't guaranteed and change with Bitcoin's price and network difficulty.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Is home Bitcoin mining worth it?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# Solar guide (/guides/solar-bitcoin-mining/). Assumptions are stated on the page and sourced:
# NREL PVWatts default 14% system losses; US peak sun hours roughly 3 to 6.5 a day (we use 4 as a middle-of-the-road example);
# a 400 W panel as an example of a common modern residential panel. Watts are each miner's maker-stated figure.
SOLAR_PANEL_W = 400
SOLAR_SUN_HOURS = 4
SOLAR_LOSS = 0.14


def solar_panel_kwh_day():
    return SOLAR_PANEL_W * SOLAR_SUN_HOURS * (1 - SOLAR_LOSS) / 1000


def build_guide_solar():
    path = "/guides/solar-bitcoin-mining/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Solar mining", path)]
    title = "Can solar power a Bitcoin miner? Panels, batteries, costs | Bitaxe Radar"
    desc = "Can solar power a Bitcoin miner? Yes. A Bitaxe can run on one panel. This guide covers sun hours, batteries, daytime-only mining, costs, and a worked example."
    pk = solar_panel_kwh_day()
    ex = sorted([m for m in ("bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s", "nmqaxe-nexus", "hammer-thor-p2", "avalon-mini-3", "heatbit-maxi", "avalon-q") if m in TRACKED], key=mine_watts)
    panels = {m: max(1, math.ceil(mine_watts(m) * 24 / 1000 / pk)) for m in ex}

    def price_txt(m):
        c = cheapest([o for o in offers_for(m) if in_stock(o)])
        return f"from ${usd(c):,.0f}" if c else "see shops"
    chart = G.bars([(f'<a href="/models/{m}/">{esc(SHORT[m])}</a><small>≈{mine_watts(m):,g} W</small>', panels[m],
                     f"{panels[m]} panel{'s' if panels[m] > 1 else ''}", "green" if panels[m] <= 2 else ("yellow" if panels[m] <= 10 else "orange")) for m in ex],
                   max(panels.values()) if panels else 1,
                   caption=f"Panels for 24/7: one {SOLAR_PANEL_W} W panel × {SOLAR_SUN_HOURS} sun hours × (1 − {SOLAR_LOSS:.0%} losses) ≈ {pk:.2f} kWh a day, rounded up. "
                           f"US sun hours: about 3 to 6.5 a day ({g_ext('https://www.unboundsolar.com/solar-information/sun-hours-us-map', 'map')}); 14% losses is NREL {g_ext('https://pvwatts.nlr.gov/docs/help_system_sysloss.php', 'PVWatts')}' default. Winter makes less.")
    g = "bitaxe-gamma" if "bitaxe-gamma" in TRACKED else (ex[0] if ex else None)
    big = next((m for m in ("avalon-mini-3", "avalon-q", "heatbit-maxi") if m in ex), None)
    tl = ["Yes. Solar can run any miner. The only question is how many panels."]
    if g:
        tl.append(f"A {esc(SHORT[g])} (≈{mine_watts(g):,g} W) needs <b>1 panel</b>." + (f" {a_an(SHORT[big]).capitalize()} {esc(SHORT[big])} (≈{mine_watts(big):,g} W) needs about <b>{panels[big]}</b>." if big else ""))
    tl.append("Mining at night? Add a battery. Otherwise mine in daylight only.")
    faq = [("Can solar power a Bitcoin miner?", "Yes. Any miner can run on solar electricity. The practical question is how many panels, and whether you add a battery for night-time mining."),
           ("Can a solar panel run a Bitaxe?", "Yes. A Bitaxe draws about 15 to 25 W, so one home panel is plenty in daylight. For nights, add a battery or a small power station."),
           ("Can I mine only when the sun is out?", "Yes. It just mines fewer hours, so it earns less and gets fewer solo chances."),
           ("Is solar mining free?", "Not quite. Panels and batteries cost money, and power you could use or sell has value. It's best with spare power you can't sell for much."),
           ("How many panels does a big home miner need?", f"Watts × 24 hours ÷ what one panel makes a day. At about {pk:.2f} kWh per {SOLAR_PANEL_W} W panel, a 500 W miner needs about 9 panels plus a battery for 24/7."),
           ("Do I need a battery?", "Only if you want the miner to run after dark. Daytime-only mining needs no battery and costs less to set up.")]
    picks = [(m, f"≈{mine_watts(m):,g} W · {panels[m]} panel{'s' if panels[m] > 1 else ''} for 24/7") for m in ("bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s") if m in panels]
    example = ""
    if g:
        gw = mine_watts(g)
        day_kwh = gw * 24 / 1000
        sun_kwh = gw * SOLAR_SUN_HOURS / 1000
        night_kwh = gw * (24 - SOLAR_SUN_HOURS) / 1000
        price = cheapest([o for o in offers_for(g) if in_stock(o)])
        price_txt = f" Today's cheapest in-stock {esc(SHORT[g])} is {money(usd(price))}." if price else ""
        example = (
            f"<p>Worked example, using the same assumptions as the chart: one {SOLAR_PANEL_W} W panel, "
            f"{SOLAR_SUN_HOURS} peak sun hours, and {SOLAR_LOSS:.0%} system losses, so about {pk:.2f} kWh a day from that panel. "
            f"A {esc(SHORT[g])} draws about {gw:g} W. Running 24 hours it uses about {day_kwh:.2f} kWh a day, "
            f"so one panel covers it with room to spare ({panels[g]} panel on the chart, rounded up). "
            f"Daytime only, across those {SOLAR_SUN_HOURS} sun hours, it uses about {sun_kwh:.2f} kWh. "
            f"Covering the other {24 - SOLAR_SUN_HOURS} hours from a battery takes about {night_kwh:.2f} kWh of stored energy, before battery losses."
            f"{price_txt} We do not quote panel or battery prices here: those vary by roof, installer, and product. "
            f"The miner price is the live shop price; the energy numbers are the stated watts times hours.</p>"
        )
    body = f"""<article>
{G.hero("Can solar power a Bitcoin miner?", "Yes. Solar can run any miner. A Bitaxe fits on one panel. A heater-size miner needs a roof, and night-time mining needs a battery.", g_chips(3, live=True), hero_img("bitaxe-gamma"))}
{G.tldr(tl)}
{G.section("h-1", "How the power flows", G.fig(G.solar_svg(pk), "Sun → panel → battery (only for nights) → miner.")
    + "<p>A panel only makes useful power while the sun is on it. Peak sun hours are the hours of full-strength sun that add up across a day, not the hours between sunrise and sunset. In the US that is roughly 3 to 6.5 hours, and winter is at the low end. Cloud, heat, wiring, and the inverter eat part of the panel's rating; the chart uses NREL PVWatts' default 14% loss.</p>")}
{G.section("h-2", "Panels needed for each miner", chart
    + "<p>The panel count is the miner's stated watts times 24 hours, divided by what one example panel makes in a day, rounded up. It is a sizing sketch, not a quote for your roof. A miner that runs only in daylight needs fewer panels than the same miner running all night.</p>")}
{G.section("h-sun", "Sun hours, batteries, and daytime-only running",
    "<p>Daytime-only mining is the cheap setup: panel, charge controller or inverter, miner, no battery. The miner hashes while the sun is up and sits idle at night. Solo odds and pool shares both fall with the missing hours, which is fine if the goal is to use spare daytime power.</p>"
    "<p>A battery, or a portable power station, is what lets the miner run after dark. Size it from the miner's watts times the hours of darkness you want to cover, and leave margin because batteries do not give back every watt you put in. Night mining on a battery only makes sense if you already need the storage, or if the daytime surplus would otherwise be wasted.</p>"
    "<p>If the house already has rooftop solar, the useful comparison is the value of spare power. Power you can use in the house, or sell back for a decent credit, is usually worth more than feeding a small miner. Spare power you cannot sell is the case where a miner is easiest to justify. Grid power still wins on cloudy weeks unless the array is oversized.</p>")}
{G.section("h-cost", "What solar mining costs",
    "<p>Solar does not make mining free. You pay for panels, mounting, wiring, and maybe a battery, and you give up whatever else that electricity could have done. The miner's own price is on its model page. Running cost on grid power is watts times hours times your electricity rate; solar replaces some or all of that grid energy, it does not erase the hardware bill.</p>"
    + example)}
{G.section("h-3", "Pick your setup", G.cards([
        ("☀️", "Daytime only", "No battery, cheapest. Fewer hours, so it earns less.", "yellow"),
        ("🔋", "24/7 with a battery", "Mines all night. Batteries cost money and lose a little energy.", "green"),
        ("🏠", "Rooftop solar already?", 'Compare your spare power\'s value with each <a href="/miners/">miner\'s</a> break-even price.', "blue")]))}
{G.section("h-4", "Small miner vs big miner", G.vs(
        ("🟧", "Bitaxe-size", "A fun first solar project.", ["1 panel is plenty", "Small power station for nights", 'A sun-powered lottery ticket. <a href="/solo-odds/">Odds</a>'], "green"),
        ("🔥", "Heater-size", "A roof's worth of panels.", ["Hundreds of watts, all day", "Most run daytime only, on surplus", 'Winter: a <a href="/heater-miners/">heater miner</a> on grid power'], "orange")))}
{buy_box(picks, "Solar-friendly miners, best price today")}
{G.faq(faq, esc)}
{G.more([("/guides/is-home-mining-worth-it/", "Is home mining worth it?"), ("/guides/how-heater-miners-work/", "How heater miners work"), ("/heat-calculator/", "Room heat calculator"), ("/best/heating-a-room/", "Best for heating a room"), ("/price-per-th/", "Most hashrate per dollar"), ("/miners/", "All miner prices")],
        "Rough examples, not financial advice. A solar installer can size your own roof.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Can solar power a Bitcoin miner?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# Heat-reuse guide (/guides/bitcoin-mining-heat-your-home/). The heat-pump comparison uses the US DOE's statement that modern
# air-source heat pumps cut electricity use for heating by about 50% vs electric resistance heat (energy.gov "Pump Up Your Savings
# with Heat Pumps"). So a heat pump makes the same heat for about half the power, and a heater miner (power cost minus its pool
# estimate) is cheaper only while the pool estimate is more than half its power bill: below 2 x its break-even power price.
HEAT_PUMP_POWER_SHARE = 0.5
HEAT_GUIDE_PATH = "/guides/bitcoin-mining-heat-your-home/"


def heat_pump_beat_rate(mid):
    """Power price ($/kWh) below which a heater miner's net heat cost is lower than a heat pump making the same heat."""
    return E.breakeven_rate(MODELS[mid]["hashrate_ths"], mine_watts(mid), NET) / HEAT_PUMP_POWER_SHARE


def build_guide_heat_home():
    if not (NET and NET_OK):
        return
    path = HEAT_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Heat your home", path)]
    title = "Mining Bitcoin to heat your home: does it save money? | Bitaxe Radar"
    desc = "Can a Bitcoin miner heat your home for less? Plain-words math with live numbers: miner vs space heater vs heat pump, and which heater miners fit."
    ex = [m for m in HEAT_SET if m in TRACKED]
    ex.sort(key=lambda m: mine_watts(m))

    def price_cell(m):
        c = cheapest([o for o in offers_for(m) if in_stock(o)])
        return f'<a href="/models/{m}/">from ${usd(c):,.0f}</a>' if c else f'<a href="/models/{m}/">see shops</a>'
    rows = "".join(f'<tr><td><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num">≈{btu(mine_watts(m)):,.0f}</td>'
                   f'<td class="num" data-calc="power"{calc_attrs(m)}>{E.fmt_usd(earn(m)["power"])}</td>'
                   f'<td class="num">{E.fmt_usd(earn(m)["pool"]["usd_month_shown"])}</td>'
                   f'<td class="num">{E.fmt_rate(heat_pump_beat_rate(m))}</td><td class="num">{price_cell(m)}</td></tr>' for m in ex)
    tbl = (f'<div class="tablewrap"><table class="calc-tbl"><thead><tr><th>Miner</th><th class="num">Heat (BTU/h)</th><th class="num">Power /mo</th>'
           f'<th class="num">Mining pays back /mo</th><th class="num">Beats a heat pump below</th><th class="num">Price today</th></tr></thead><tbody>{rows}</tbody></table></div>'
           '<p class="hint">24/7 at stated watts. "Pays back" is the pool estimate. "Beats a heat pump below": the power price under which the miner\'s heat, after payback, costs less than a heat pump\'s.</p>') if ex else ""
    h = next((m for m in ("avalon-mini-3", "heatbit-maxi", "avalon-q") if m in ex), ex[0] if ex else None)
    chart, tl2 = "", ""
    if h:
        e = earn(h)
        p, back = e["power"], e["pool"]["usd_month_shown"]
        costs = [("🔌 Electric space heater", p, "red"), (f"⛏️ {esc(SHORT[h])}", max(0, p - back), "orange"), ("♨️ Heat pump", p * HEAT_PUMP_POWER_SHARE, "green")]
        chart = G.bars([(lab, v, E.fmt_usd(v) + "/mo", tone) for lab, v, tone in costs], p,
                       caption=f"Heat from {mine_watts(h):,g} W all month at {E.fmt_rate(E.POWER_RATE)}/kWh. Miner = power minus pool estimate. "
                               f"Heat pump ≈ half the power ({g_ext('https://www.energy.gov/articles/pump-your-savings-heat-pumps', 'US Dept. of Energy')}).")
        tl2 = f"Example: {a_an(SHORT[h])} {esc(SHORT[h])}'s heat costs about <b>{E.fmt_usd(max(0, p - back))}/mo</b> instead of {E.fmt_usd(p)} for a space heater."
    bw = ""
    if "heatbit-bitwater" in TRACKED:
        bw = ("💧", "Hot water", 'The <a href="/models/heatbit-bitwater/">Heatbit Bitwater</a> mines inside an electric water tank. Pre-order, early 2027 per Heatbit.', "blue")
    faq = [("Can a Bitcoin miner heat a room?", "Yes. Nearly every watt becomes heat, so a 1,000 W miner warms a room like a 1,000 W heater."),
           ("Is a heater miner cheaper than a space heater?", "Usually a little: same heat for the same power, plus a small pool payback."),
           ("Is a heater miner cheaper than a heat pump?", "Usually not at typical US power prices. The US Department of Energy says a heat pump uses about half the electricity for the same warmth."),
           ("What about summer?", "Without a need for heat, the power is just a mining cost. Most owners turn them down or off.")]
    picks = [("avalon-mini-3", "Medium room, about 800 W"), ("heatbit-maxi", "Bigger room, up to 1,500 W"), ("avalon-nano-3s", "Desk-size warmth")]
    body = f"""<article>
{G.hero("Mining to heat your home", "A miner heats like an electric space heater and pays a little back. It beats a space heater, but usually not a heat pump.", g_chips(2, live=True), hero_img("heatbit-maxi"), rate_box())}
{G.tldr(["The heat isn't wasted: use one power bill twice, for warmth and for mining.", tl2 or "Same heat as a space heater, plus a small mining payback.", "A heat pump is usually still cheaper heat."])}
{G.section("h-1", "Same heat, three ways to pay", chart)}
{G.section("h-2", "Heater miners side by side", '<p>Type your power price above and the power column updates.</p>' + tbl + '<p><a href="/heat-calculator/">Which one fits my room?</a> · <a href="/heater-miners/">All heater miners</a></p>')}
{G.section("h-3", "What it beats, and what it doesn't", G.cards([
        ("✅", "Beats a space heater", "Same heat, plus the mining payback.", "green"),
        ("♨️", "Usually loses to a heat pump", "Unless your power is cheap.", "blue"),
        ("🔥", "Gas heat: it depends", "Compare your gas and power prices.", "yellow")]))}
{G.section("h-4", "Get the most from the heat", G.cards([c for c in (bw,) if c] + [
        ("🗓️", "Heating season only", "Down or off in summer.", "orange"),
        ("🛏️", "Where you need warmth", 'Cold office, basement or bedroom. <a href="/guides/how-heater-miners-work/#h-safe">Safety</a>', "purple")]))}
{buy_box(picks, "Heater miners, best price today")}
{G.faq(faq, esc)}
{G.more([("/guides/how-heater-miners-work/", "How a heater miner works"), ("/guides/solar-bitcoin-mining/", "Can solar power a miner?"), ("/guides/is-home-mining-worth-it/", "Is home mining worth it?"), ("/best/heating-a-room/", "Best for heating a room")],
        "Estimates, not financial advice. Follow the maker's guidance on circuits and placement.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Mining Bitcoin to heat your home", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# Pool guide (/guides/bitcoin-mining-pools/). Pool facts as published on each pool's own page, checked 2026-10-26:
# Public Pool web.public-pool.io ("NO FEES", Solo and PPLNS modes); solo.ckpool.org ("2% fee", solo, no registration);
# ocean.xyz ("2% fee, 1% fee for miners who make their own blocks using DATUM", TIDES, payout threshold 0.01048576 BTC);
# Braiins Academy rewards-and-payouts (FPPS, pool fee 2.5%, Lightning payouts from 1 sat, on-chain minimum 0.0002 BTC);
# Parasite Pool (1 BTC to the block finder, rest split by shares since the pool's last block, no fee, Lightning payouts)
# per CoinDesk, Apr 18 2026 (parasite.space itself is a JS app with no readable terms).
POOL_GUIDE_PATH = "/guides/bitcoin-mining-pools/"
POOLS_CHECKED = "2026-10-26"
OCEAN_THRESHOLD_BTC = 0.01048576
POOLS = [
    # name, url, type, fee text, how you get paid, best for
    ("Public Pool", "https://web.public-pool.io/", "Solo (also a shared mode)", "No fee",
     "Solo: if your miner finds a block, the reward goes straight to your Bitcoin address.", "Bitaxe-class solo miners who want zero fees"),
    ("Solo CKPool", "https://solo.ckpool.org/", "Solo", "2% of a block you find",
     "Only if your miner finds a block, paid to your address. No account needed.", "Solo miners who want a long-running service (since 2014)"),
    ("Parasite Pool", "https://parasite.space/", "Hybrid", "No fee",
     "The miner that finds a block gets 1 BTC. The rest is split by work done since the pool's last block, paid over Lightning.", "Small miners who want a lottery shot plus a share"),
    ("OCEAN", "https://ocean.xyz/", "Shared (TIDES)", "2% (1% with DATUM)",
     "Paid from blocks the pool finds, once you pass about 0.0105 BTC.", "Bigger miners who want payouts straight from the block"),
    ("Braiins Pool", "https://braiins.com/pool", "Shared (FPPS)", "2.5%",
     "Steady daily payouts whether or not the pool found a block. Lightning payouts from 1 sat.", "Heater and home miners who want small, steady sats"),
]


def build_guide_pools():
    if not (NET and NET_OK):
        return
    path = POOL_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Which pool?", path)]
    title = "Best Bitcoin mining pool for a Bitaxe or home miner (fees compared) | Bitaxe Radar"
    desc = "Which Bitcoin mining pool should a home miner use? Public Pool, CKPool, Parasite, OCEAN and Braiins compared: fees, payouts and live sats per miner."
    prow = "".join(f'<tr><td class="pool-name"><a href="{esc(u)}" rel="nofollow noopener" target="_blank">{esc(n)}</a></td><td data-label="Type">{esc(t)}</td>'
                   f'<td data-label="Fee">{esc(f)}</td><td class="pool-wide" data-label="How you get paid">{esc(how)}</td></tr>'
                   for n, u, t, f, how, best in POOLS)
    ptbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Pool</th><th>Type</th><th>Fee</th><th>How you get paid</th></tr></thead><tbody>{prow}</tbody></table></div>'
            f'<p class="hint">From each pool\'s own site, checked <time datetime="{POOLS_CHECKED}">Oct 26, 2026</time>; Parasite\'s rules per CoinDesk (Apr 2026). Terms can change.</p>')
    ex = [m for m in ("bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s", "avalon-mini-3", "avalon-q") if m in TRACKED]

    def sats(btc):
        s = btc * 1e8
        return f"{s:,.0f}" if s >= 100 else f"{s:.0f}"
    rows = []
    for m in ex:
        th = MODELS[m]["hashrate_ths"]
        fpps = E.pool_estimate(th, NET, fee=0.025)
        tides = E.pool_estimate(th, NET, fee=0.02)
        wait = E.fmt_wait(OCEAN_THRESHOLD_BTC / tides["btc_day"]) if tides["btc_day"] > 0 else "n/a"
        rows.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num" data-label="Stated hashrate">≈{th:g} TH/s</td>'
                    f'<td class="num" data-label="Shared pool, per day">≈{sats(fpps["btc_day"])} sats</td><td class="num" data-label="To reach OCEAN\'s payout">{wait}</td>'
                    f'<td class="num" data-label="Avg. wait for a solo block">{E.fmt_wait(1 / E.solo_rate(th, NET))}</td></tr>')
    ltbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Miner</th><th class="num">Stated hashrate</th><th class="num">Shared pool, per day</th>'
            f'<th class="num">To reach OCEAN\'s payout</th><th class="num">Avg. wait for a solo block</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>'
            f'<p class="hint">Live estimate (BTC ≈ ${NET["btc_usd"]:,.0f}, network ≈ {NET["network_hashrate_hs"] / 1e18:,.0f} EH/s, mempool.space). '
            "Braiins' 2.5% fee, OCEAN's 2%, 10% safety margin. Payouts vary daily.</p>") if rows else ""
    g = "bitaxe-gamma" if "bitaxe-gamma" in TRACKED else (ex[0] if ex else None)
    gline = ""
    if g:
        so = E.solo_odds(MODELS[g]["hashrate_ths"], NET)
        gline = (f'<p class="hint">A {esc(SHORT[g])}: about 1 in {E.fmt_big(so["one_in_year"])} a year. Solo, a win pays the whole block (about {block_usd_text(so)}); on Parasite, 1 BTC. Same odds, different prize.</p>')
    faq = [("What is the best mining pool for a Bitaxe?", "Most Bitaxe owners mine solo on Public Pool (no fee) or Solo CKPool (2% of a block you find). Parasite Pool is a middle ground."),
           ("Which pool should a heater miner use?", "Usually a shared pool. Braiins (FPPS) pays daily; OCEAN pays from its blocks once you pass its threshold."),
           ("Does the pool change my chance of finding a block?", "No. That depends on your hashrate versus the network. The pool only decides how rewards are shared."),
           ("Can I switch pools?", "Yes, anytime. It's a setting in your miner. Set a fallback pool too."),
           ("Do I need an account?", "Not for Public Pool, Solo CKPool or OCEAN: your Bitcoin address is the username. Braiins uses an account.")]
    picks = [("bitaxe-gamma", "The usual first solo miner"), ("avalon-nano-3s", "Quiet desk miner and small heater"), ("avalon-mini-3", "Room heater that pool-mines")]
    body = f"""<article>
{G.hero("Which mining pool should I use?", "Tiny miners usually go solo, heater miners join a shared pool, and hybrid pools sit in between.", g_chips(2, checked=f'Pools checked <time datetime="{POOLS_CHECKED}">Oct 26, 2026</time>'), hero_img("bitaxe-gamma"))}
{G.tldr(["<b>Bitaxe:</b> solo on Public Pool (no fee) or Solo CKPool (2% of a block you find).",
         "<b>Heater miner:</b> a shared pool like Braiins (daily payouts) or OCEAN.",
         "The pool never changes your odds. It only decides who gets paid what."])}
{G.section("h-1", "Three kinds of pool", G.cards([
        ("🎟", "Solo", "Whole block reward, or nothing.", "orange"),
        ("🤝", "Shared", "Everyone splits every block, minus a fee.", "blue"),
        ("🎯", "Hybrid", "Big prize for the finder, shares for the rest.", "purple")])
        + '<p><a href="/guides/solo-vs-pool-mining/">Solo vs pool, in one picture →</a></p>')}
{G.section("h-2", "Popular pools side by side", ptbl)}
{G.section("h-3", "What each choice pays your miner", ltbl + gline)}
{G.section("h-read", "How to choose without chasing a fee",
    "<p>The pool does not change your chance of finding a block. Your hashrate versus the whole network does. The pool decides who gets paid when a block is found, and what fee comes off the top. A Bitaxe usually solo mines on Public Pool or Solo CKPool. A heater miner usually joins a shared pool so the heat you already wanted returns a small, steadier trickle.</p>"
    "<p>Use your own Bitcoin address. Set a fallback pool. Ignore any service that asks for a token, a deposit, or a wallet you do not control. Live sats-per-day figures on this page are estimates from today's network and move every day.</p>")}
{G.section("h-4", "Which should you pick?", G.cards([
        ("🟧", "Bitaxe or tiny miner", "Solo: Public Pool or Solo CKPool. Parasite for a few sats too.", "orange"),
        ("🖥️", "Desk miner (5–10 TH/s)", "Either. Braiins pays a little daily over Lightning.", "green"),
        ("🔥", "Heater miner", "Shared: Braiins (daily) or OCEAN (threshold).", "red")]))}
{G.section("h-5", "Stay safe", G.cards([
        ("🔑", "Your own address", "From a wallet you control. Never one someone sends you.", "green"),
        ("🛟", "Set a fallback pool", "In case the first goes offline.", "blue"),
        ("🕵️", "Hidden firmware fees", "Use official open-source firmware.", "yellow"),
        ("🚩", "Skip token 'pools'", "A real pool needs only your miner and address.", "red")]))}
{buy_box(picks, "Still picking a miner? Best price today")}
{G.faq(faq, esc)}
{G.more([("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/solo-odds/", "Solo odds calculator"), ("/solo-wins/", "Recent solo block wins"), ("/guides/is-home-mining-worth-it/", "Is home mining worth it?")],
        "Not financial advice. We're not paid by any pool.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Which Bitcoin mining pool should I use?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# "Is my Bitaxe normal?" guide (/guides/is-my-bitaxe-normal/). Stock numbers come from the open-source AxeOS firmware
# (github.com/bitaxeorg/ESP-Miner, main/device_config.h and main/tasks/power_management_task.c at commit bb4fd0c, Oct 21 2026):
# expected hashrate = frequency (MHz) x small cores x chips / 1000 GH/s; the self-test passes at 85% of that (80% for BM1368);
# auto fan targets 60 C by default; mining stops ("overheat mode") above 75 C ASIC or 105 C voltage regulator.
NORMAL_GUIDE_PATH = "/guides/is-my-bitaxe-normal/"
AXEOS_CHECKED = "2026-10-28"
AXEOS_SRC = "https://github.com/bitaxeorg/ESP-Miner"
AXEOS_TEMP_TARGET, AXEOS_ASIC_STOP, AXEOS_VR_STOP = 60, 75, 105
AXEOS_BOARDS = [
    # model id, board numbers, chip text, stock MHz, stock mV, small cores per chip, chips, self-test pass share, input volts
    ("bitaxe-ultra", "204 / 205", "BM1366", 485, 1200, 894, 1, 0.85, 5),
    ("bitaxe-supra", "401 / 403", "BM1368", 490, 1166, 1276, 1, 0.80, 5),
    ("bitaxe-gamma", "601 / 602", "BM1370", 525, 1150, 2040, 1, 0.85, 5),
    ("bitaxe-gamma-duo", "650", "2x BM1370", 400, 1150, 2040, 2, 0.85, 5),
    ("bitaxe-gt-801", "801", "2x BM1370", 525, 1150, 2040, 2, 0.85, 12),
    ("bitaxe-naja-duo", "1201", "2x BM1373", 327, 1000, 6725, 2, 0.85, 12),
    ("bitaxe-gamma-hex", "1300", "6x BM1370", 690, 1200, 2040, 6, 0.85, 12),
]


def axeos_expected_ghs(mhz, cores, chips):
    """AxeOS's own expected-hashrate formula (GH/s)."""
    return mhz * cores * chips / 1000.0


def fmt_ghs(g):
    return f"{g / 1000:.2f} TH/s" if g >= 1000 else f"{g:,.0f} GH/s"


def build_guide_normal():
    path = NORMAL_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Is my Bitaxe normal?", path)]
    title = "Is my Bitaxe normal? Stock hashrate, temps and checks (new or used) | Bitaxe Radar"
    desc = "New or used Bitaxe? Check its hashrate, temps and settings against the stock numbers in the AxeOS firmware, board by board, and what to fix first."
    rows = []
    for m, boards, chip, mhz, mv, cores, chips, share, volts in AXEOS_BOARDS:
        exp = axeos_expected_ghs(mhz, cores, chips)
        name = f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' if m in TRACKED else esc(SHORT[m])
        watts = f"≈{MODELS[m]['watts']:g} W" if m in MODELS else "?"
        rows.append(f'<tr><td class="pool-name">{name} <small>({esc(boards)})</small></td><td data-label="Chip">{esc(chip)}</td>'
                    f'<td class="num" data-label="Stock settings">{mhz} MHz · {mv / 1000:.3g} V</td>'
                    f'<td class="num" data-label="Expected at stock"><b>≈{fmt_ghs(exp)}</b></td>'
                    f'<td class="num" data-label="Self-test pass mark">{fmt_ghs(exp * share)} ({share:.0%})</td>'
                    f'<td class="num" data-label="Seller-stated power">{watts}</td><td class="num" data-label="Power input">{volts} V</td></tr>')
    tbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Board</th><th>Chip</th><th class="num">Stock settings</th>'
           f'<th class="num">Expected at stock</th><th class="num">Self-test pass mark</th><th class="num">Seller-stated power</th><th class="num">Power input</th></tr></thead>'
           f'<tbody>{"".join(rows)}</tbody></table></div>'
           f'<p class="hint">From the open-source {g_ext(AXEOS_SRC, "AxeOS firmware (ESP-Miner)")} (frequency × cores × chips), checked <time datetime="{AXEOS_CHECKED}">Oct 28, 2026</time>. Pass mark = the firmware self-test.</p>')
    gx = axeos_expected_ghs(525, 2040, 1)
    faq = [("Why is my Bitaxe Gamma under 1.2 TH/s?",
            "At stock (525 MHz) the firmware expects about 1.07 TH/s. Listings quoting 1.2+ assume a higher frequency. Check the 10-minute average."),
           ("What temperature is normal for a Bitaxe?",
            f"The auto fan aims for {AXEOS_TEMP_TARGET}°C. Above {AXEOS_ASIC_STOP}°C on the chip, or {AXEOS_VR_STOP}°C on the regulator, it stops mining."),
           ("What does the error percentage mean?",
            "Work that came back wrong. Small is normal; high or rising usually means too hot or too little voltage."),
           ("Does a higher best difficulty mean I'm closer to a block?",
            "No. Every share is a fresh draw."),
           ("Is a used Bitaxe worth it?",
            "If it hits the stock numbers, runs official firmware and costs well under new. Re-enter the pool settings yourself.")]
    picks = [("bitaxe-gamma", "The usual first miner"), ("bitaxe-gt-801", "Two chips, about twice the hashrate"), ("bitaxe-naja-duo", "The newest two-chip board")]
    body = f"""<article>
{G.hero("Is my Bitaxe normal?", "New or used and not sure the numbers look right? Check them against the stock numbers in the Bitaxe's own firmware.", g_chips(2, checked=f'Firmware checked <time datetime="{AXEOS_CHECKED}">Oct 28, 2026</time>'), hero_img("bitaxe-gamma"))}
{G.tldr([f"A Gamma at stock lands near <b>≈{fmt_ghs(gx)}</b> (10-minute average), not the 1.2+ TH/s many listings quote.",
         f"The fan aims for <b>{AXEOS_TEMP_TARGET}°C</b>. Above {AXEOS_ASIC_STOP}°C the chip stops mining to protect itself.",
         "Bought used? Re-enter the pool and your own Bitcoin address yourself."])}
{G.section("h-1", "The one-minute check", "<p>Type the miner's IP address into a browser on the same Wi-Fi, then look at:</p>" + G.steps([
        ("📈", "Hashrate", "Use the 10-minute or 1-hour average. The live number swings."),
        ("🌡️", "ASIC temp", f"The auto fan aims for {AXEOS_TEMP_TARGET}°C."),
        ("⚡", "Power", "Close to the seller-stated figure below."),
        ("🎛️", "Frequency and voltage", "Stock values are below. A used miner may be overclocked."),
        ("🏊", "Pool and fallback", "Both pools you chose, paying your own address.")]))}
{G.section("h-temp", "What the temperatures mean", G.fig(G.temp_scale_svg(AXEOS_TEMP_TARGET, AXEOS_ASIC_STOP, AXEOS_VR_STOP), "From the AxeOS firmware defaults. Above the stop points it mines nothing and runs the fan at 100%."))}
{G.section("h-2", "Stock numbers for each Bitaxe", tbl)}
{G.section("h-3", "Hashrate too low? Try these in order", G.steps([
        ("Wait 10 minutes", "Read the average, not the live number."),
        ("Check the power supply", 'The 600-series and older run on 5 V; the 801, 1201 and 1300 on 12 V. <a href="/guides/bitaxe-power-supply/">Which supply?</a>'),
        ("Back to stock settings", "A previous owner's overclock can make a chip unstable."),
        ("Clean the cooling", "Dust, a loose heatsink or dry thermal paste make it hot and slow."),
        ("Update AxeOS", f'Get the latest official build from the {g_ext(AXEOS_SRC + "/releases", "releases page")}.')]))}
{G.section("h-5", "Bought it used? Check these too", G.cards([
        ("💾", "Firmware", 'Official AxeOS is open source. Can\'t find the version on the releases page? Reflash it. <a href="/guides/bitaxe-firmware/">Firmware guide</a>', "blue"),
        ("🕵️", "Hidden fees", "Modified firmware can send part of your hashrate to someone else.", "red"),
        ("🔑", "Pool settings", "Re-enter the pool, fallback and your own address yourself.", "green"),
        ("🔌", "Power supply", "Right voltage (5 V or 12 V) and not a no-name brick that runs hot.", "yellow")]))}
{buy_box(picks, "Buying used? Check today's new price first", "A used miner usually has no shop warranty. ")}
{G.faq(faq, esc)}
{G.more([("/guides/bitaxe-setup/", "First-hour setup checklist"), ("/guides/bitaxe-firmware/", "Bitaxe firmware compared"), ("/solo-odds/#h-best", "What your best difficulty means"), ("/guides/bitcoin-mining-pools/", "Which mining pool?"), ("/guides/bitaxe-monitoring-apps/", "Apps to monitor your Bitaxe")],
        "General guidance only. Follow the maker's instructions. We're not paid by any firmware project.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Is my Bitaxe normal?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# Firmware roundup (/guides/bitaxe-firmware/). Facts come from each project's GitHub repo and latest release (checked Oct 28 2026):
# license, latest release tag and date, and which boards the release ships images for. No fee or speed claims we can't source.
FIRMWARE_GUIDE_PATH = "/guides/bitaxe-firmware/"
FIRMWARE_CHECKED = "2026-10-28"
FIRMWARE = [
    # name, who makes it, repo, license, latest release, release date, boards it ships for, model ids we track, plain note
    ("AxeOS (ESP-Miner)", "the Bitaxe project (Open Source Miners United)", "https://github.com/bitaxeorg/ESP-Miner", "GPL-3.0", "v2.15.4", "Oct 21, 2026",
     "Bitaxe boards 102 to 801, plus 1201 (Naja Duo) and 1300 (Gamma Hex)", ("bitaxe-gamma", "bitaxe-gt-801", "bitaxe-naja-duo", "bitaxe-gamma-hex"),
     "The official firmware every Bitaxe ships with. Start here.", "https://bitaxeorg.github.io/bitaxe-web-flasher/"),
    ("NerdQAxe firmware", "shufps, the NerdQAxe designer (a fork of ESP-Miner)", "https://github.com/shufps/ESP-Miner-NerdQAxePlus", "GPL-3.0", "v1.1.0.1", "Sep 24, 2026",
     "NerdAxe, NerdAxe Gamma, NerdQAxe+, NerdQAxe++, NerdOCTAXE, NerdQX, NerdEKO, NerdHaxe Gamma", ("nerdaxe-gamma", "nerdqaxe-pp", "nerdoctaxe", "nerdqx"),
     "The official firmware for the Nerd*axe family.", "https://shufps.github.io/nerdqaxe-web-flasher/"),
    ("AxeForge", "IsSasoriDev, a community developer", "https://github.com/IsSasoriDev/AxeForge", "GPL-3.0", "v1.4.2", "Oct 28, 2026",
     "NerdQaxe++ only", ("nerdqaxe-pp",),
     "A new custom firmware with its own screen layouts. Small and young project, so expect changes.", ""),
    ("NerdMiner v2", "BitMaker", "https://github.com/BitMaker-hub/NerdMiner_v2", "MIT", "V1.8.3", "Sep 13, 2025",
     "Plain ESP32 dev boards (LILYGO T-Display S3 and others), no mining chip", (),
     "A lottery-ticket toy: it mines on the ESP32 itself, so its hashrate is tiny. Fun to learn on, not to earn.", ""),
]


def build_guide_firmware():
    path = FIRMWARE_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Bitaxe firmware", path)]
    title = "Bitaxe and NerdQaxe firmware compared (AxeOS, AxeForge) | Bitaxe Radar"
    desc = "AxeOS, NerdQAxe, AxeForge and NerdMiner compared: which boards each runs on, license, latest release, and how to update safely."
    tones = ("orange", "blue", "purple", "green")
    icons = ("🟧", "🟦", "🧪", "🎲")
    cards = []
    for i, (name, who, repo, lic, ver, date, boards, mids, note, flasher) in enumerate(FIRMWARE):
        links = ", ".join(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' for m in mids if m in TRACKED)
        txt = (f'{esc(note)} <br><small>Runs on: {esc(boards)}. Open source ({esc(lic)}). Latest {g_ext(repo + "/releases", esc(ver))} ({esc(date)}).'
               + (f' Install with the {g_ext(flasher, "web flasher")} (Chrome or Edge, USB).' if flasher else "")
               + (f" Miners we track: {links}." if links else "") + "</small>")
        cards.append((icons[i % 4], g_ext(repo, esc(name)), txt, tones[i % 4]))
    faq = [("Which firmware should I run on my Bitaxe?",
            "Official AxeOS. Pick the file matching your board number (601 or 602 for a Gamma)."),
           ("Which firmware runs on a NerdQaxe++?",
            "The official NerdQAxe firmware from shufps. AxeForge is a newer community option."),
           ("Can I put AxeOS on a NerdQaxe?",
            "No. Use the firmware made for your board."),
           ("How do I know my firmware has no hidden fee?",
            "Install it yourself from the project's GitHub releases page and set your own pool and address."),
           ("Will updating erase my settings?",
            "A dashboard update keeps them. A full USB flash can reset them, so write them down.")]
    picks = [("bitaxe-gamma", "Runs AxeOS"), ("nerdqaxe-pp", "Runs NerdQAxe firmware (or AxeForge)"), ("bitaxe-gt-801", "Runs AxeOS")]
    body = f"""<article>
{G.hero("Bitaxe and NerdQaxe firmware, compared", "Firmware is the software inside your miner: it runs the chip, the fan and the dashboard. Here's which one to run.", g_chips(1, checked=f'Releases checked <time datetime="{FIRMWARE_CHECKED}">Oct 28, 2026</time>'), hero_img("nerdqaxe-pp"))}
{G.tldr(["<b>Bitaxe:</b> run the official AxeOS.", "<b>NerdAxe, NerdQaxe, NerdOCTAXE, NerdQX:</b> run the official NerdQAxe firmware.",
         "Custom builds like AxeForge? Open source only, downloaded from the project's own GitHub."])}
{G.section("h-2", "The four options", G.cards(cards) + f'<p class="hint">From each project\'s GitHub page, checked <time datetime="{FIRMWARE_CHECKED}">Oct 28, 2026</time>. New versions come out often.</p>')}
{G.section("h-why", "Why the firmware choice matters",
    "<p>Firmware decides which board you can run, how you update, and whether the code is open for anyone to inspect. Official AxeOS is the Bitaxe project's firmware. NerdQaxe-family boards use the NerdQAxe firmware, not AxeOS. AxeForge is a community option for the NerdQaxe++ only. NerdMiner v2 is a toy miner on a plain ESP32, with no ASIC, so its hashrate is tiny.</p>"
    "<p>Install from the project's own GitHub releases or its web flasher. A dashboard update usually keeps Wi-Fi and pool settings; a full USB flash can reset them, so write the pool and your Bitcoin address down first. After any update, check that the miner is hashing and that the user field is still your address. Board-by-board stock numbers are on <a href=\"/guides/is-my-bitaxe-normal/\">Is my Bitaxe normal?</a>.</p>")}
{G.section("h-4", "Update safely in 5 steps", G.steps([
        ("🔢", "Find your board number", "On the board or the System page (like 602 or 801)."),
        ("⬇️", "Official download only", "The project's GitHub releases page or its web flasher."),
        ("📝", "Write down your settings", "Wi-Fi, pool and Bitcoin address, in case a full flash resets them."),
        ("⬆️", "Update from the dashboard", "Upload the firmware file, then the web file if there is one."),
        ("✅", "Check it after", 'Pool settings and hashrate. See <a href="/guides/is-my-bitaxe-normal/">Is my Bitaxe normal?</a>')]))}
{buy_box(picks)}
{G.faq(faq, esc)}
{G.more([("/guides/bitaxe-setup/", "First-hour setup checklist"), ("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/guides/bitcoin-mining-pools/", "Which mining pool?"), ("/guides/bitaxe-chips/", "Bitaxe chips compared"), ("/where-to-buy-bitaxe/", "Where to buy a Bitaxe")],
        "Flashing firmware is at your own risk; follow each project's instructions. We're not paid by any firmware project.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Bitaxe and NerdQaxe firmware compared", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# Chip guide (/guides/bitaxe-chips/): which Bitmain BM-series chip each home miner uses, grouped by chip, with the
# seller-stated hashrate and power from our model data, efficiency (J/TH = watts / TH/s) and today's cheapest in-stock price.
# No claims beyond our own data: no release dates or future-chip rumours.
CHIP_GUIDE_PATH = "/guides/bitaxe-chips/"
CHIP_FAMILIES = ("BM1366", "BM1368", "BM1370", "BM1373")
CHIP_RATE = 0.15   # $/kWh example rate, same as the compare pages


def chip_family(mid):
    c = MODELS[mid].get("chip") or ""
    m = re.search(r"BM13\d\d", c)
    return m.group(0) if m else None


def chip_count(mid):
    c = MODELS[mid].get("chip") or ""
    m = re.search(r"(\d+)\s*x\b|x\s*(\d+)", c)
    return int(m.group(1) or m.group(2)) if m else 1


def chip_groups():
    g = {f: [] for f in CHIP_FAMILIES}
    for mid in TRACKED:
        f = chip_family(mid)
        if f in g:
            g[f].append(mid)
    for f in g:
        g[f].sort(key=lambda m: (jth(m), MODELS[m]["hashrate_ths"]))
    return {f: ms for f, ms in g.items() if ms}


def build_guide_chips():
    path = CHIP_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Miner chips", path)]
    title = "BM1366 vs BM1368 vs BM1370 vs BM1373: Bitaxe chips compared | Bitaxe Radar"
    desc = "Which chip is in each Bitaxe and NerdQaxe, how much power each chip uses per TH/s, and what each one costs today."
    groups = chip_groups()
    sections, best_eff, picks = [], [], []
    for f, ms in groups.items():
        best_eff.append((f, min(jth(m) for m in ms), len(ms)))
        priced = [m for m in ms if STATS[m]["best"]]
        if priced:
            c = min(priced, key=lambda m: usd(STATS[m]["best"]))
            picks.append((c, f"Cheapest {f} board · {jth(c):.0f} J/TH"))
        rows = []
        for m in ms:
            mm, st = MODELS[m], STATS[m]
            b = st["best"]
            price = f'{money(b["price"], b["currency"])} <small>at {esc(sname(b["seller"]))}</small>' if b else "Out of stock"
            per = f'${st["per_th"]:,.0f}' if st["per_th"] else "–"
            rows.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num" data-label="Chips">{chip_count(m)}</td>'
                        f'<td class="num" data-label="Hashrate">{mm["hashrate_ths"]:g} TH/s</td><td class="num" data-label="Power">{mm["watts"]:g} W</td>'
                        f'<td class="num" data-label="Efficiency"><b>{jth(m):.0f} J/TH</b></td><td class="num" data-label="Power a year">${kwh_year(m) * CHIP_RATE:,.0f}</td>'
                        f'<td class="num" data-label="Cheapest in stock">{price}</td><td class="num" data-label="Per TH/s">{per}</td></tr>')
        sections.append(f'<details{" open" if f == "BM1370" else ""}><summary id="{f.lower()}">{f} miners ({len(ms)})</summary><div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Miner</th><th class="num">Chips</th>'
                        f'<th class="num">Hashrate</th><th class="num">Power</th><th class="num">Efficiency</th><th class="num">Power a year</th>'
                        f'<th class="num">Cheapest in stock</th><th class="num">Per TH/s</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></details>')
    tones = {"BM1366": "red", "BM1368": "yellow", "BM1370": "orange", "BM1373": "green"}
    chart = G.bars([(f"<b>{f}</b><small>{n} miner{'s' if n > 1 else ''} we track</small>", e, f"{e:.0f} J/TH", tones.get(f, "blue")) for f, e, n in best_eff],
                   max([e for _, e, _ in best_eff] or [1]), caption="Best efficiency per chip in our data: stated watts ÷ stated TH/s. Shorter bar = less electricity for the same work.")
    g, new = "bitaxe-gamma", groups.get("BM1373", [])
    ex = ""
    if g in TRACKED and new:
        n = new[0]
        ex = f"{a_an(SHORT[n]).capitalize()} {esc(SHORT[n])} (BM1373) uses about <b>{1 - jth(n) / jth(g):.0%} less power</b> than a {esc(SHORT[g])} (BM1370) for the same hashrate."
    faq = [("Which chip does the Bitaxe Gamma use?",
            "One BM1370, like most current Bitaxe and NerdQaxe boards."),
           ("What does J/TH mean?",
            "Joules per terahash: electricity per unit of work. Lower is better."),
           ("Should I wait for a newer chip?",
            "Newer chips use less power, but don't always cost less per TH/s. Cheap power: buy on price per TH/s. Expensive power: buy on J/TH."),
           ("Is a BM1366 Bitaxe Ultra still worth buying?",
            "Only if it's cheap. It uses noticeably more power per TH/s than a BM1370 board."),
           ("Why are these numbers different from my miner's dashboard?",
            "They're sellers' stated figures. Real numbers depend on frequency, voltage, cooling and power supply.")]
    body = f"""<article>
{G.hero("BM1366, BM1368, BM1370, BM1373: which chip is in your miner?", "The chip decides how much power a miner needs for each unit of work. Newer number, less power.", g_chips(1, live=True), hero_img("bitaxe-gamma"))}
{G.tldr(["Each newer chip uses less electricity per TH/s in our data.", "More chips = more hashrate, not better efficiency.",
         "Most boards on sale use the BM1370. The BM1373 is the newest we see in shops." + (f" {ex}" if ex else "")])}
{G.section("h-2", "Power per TH/s, chip by chip", chart)}
{G.section("h-3", "Every miner, by chip", "".join(sections) + f'<p class="hint">Sellers\' stated hashrate and power. Power a year at ${CHIP_RATE:.2f}/kWh, 24/7. Prices: cheapest in-stock offer at {fmt_time(latest["generated_at"])}.</p>')}
{G.section("h-4", "How to pick", G.cards([
        ("💲", "Cheap electricity", 'Under about $0.10/kWh: lowest price per TH/s wins. <a href="/price-per-th/">Leaderboard</a>', "green"),
        ("⚡", "Expensive electricity", "A lower J/TH saves money every month. Check the power column.", "orange"),
        ("🎟", "Just a lottery ticket", "Any single-chip board works. " + ('<a href="/best/under-100/">Best under $100</a>' if under_price(100) else '<a href="/best/beginners/">Best for beginners</a>'), "blue")]))}
{buy_box(picks[::-1], "Cheapest board per chip today")}
{G.faq(faq, esc)}
{G.more([("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/guides/bitaxe-firmware/", "Bitaxe firmware compared"), ("/guides/is-home-mining-worth-it/", "Is home mining worth it?"), ("/guides/bitaxe-power-supply/", "Which power supply?"), ("/compare/", "Compare two miners")])}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Bitaxe chips compared: BM1366, BM1368, BM1370, BM1373", desc), faq_ld(faq)], og_type="article")


# Power supply guide (/guides/bitaxe-power-supply/). Input voltage, connector and the supply each seller ships, taken from
# Solo Satoshi's own product pages (checked Nov 1 2026). Wattage comes from our model data. Per-listing "power supply in the
# box" comes only from what each listing says (the collector's config note); anything else shows as "check the listing".
PSU_GUIDE_PATH = "/guides/bitaxe-power-supply/"
PSU_CHECKED = "2026-11-01"
# mid: (input, connector, supply the seller offers or ships, note)
PSU_SPECS = {
    "bitaxe-supra": ("5V DC", "Barrel jack", "5V 6A (30 W) adapter", ""),
    "bitaxe-gamma": ("5V DC", "5.5 × 2.1 mm barrel, center-positive", "Optional 5V supply", "Draws about 18 to 20 W, so about 4 A at 5V. A 5V 6A (30 W) supply leaves room to spare."),
    "nerdaxe-gamma": ("5V DC", "5.5 × 2.1 mm barrel, center-positive", "Optional 5V supply", "Seller states 5 A minimum and more than 25 W."),
    "bitaxe-gamma-duo": ("5V DC", "5.5 × 2.1 mm barrel, center-positive", "Optional 5V 8A (40 W) supply", "Seller states at least 6 A for stock settings."),
    "bitaxe-gt-801": ("12V DC", "XT30", "Optional 12.4V 10A (124 W) supply", "Don't plug in a 5V Bitaxe Gamma supply."),
    "bitaxe-naja-duo": ("12V DC", "XT30", "Optional 12.4V 10A (124 W) supply", ""),
    "nerdqaxe-pp": ("12V DC", "XT30 (rated to 15 A)", "Optional 124 W supply", "Seller rates the 124 W supply for about 99 W continuous, fine at stock (about 70 W) but not for heavy overclocking."),
    "bitaxe-gamma-hex": ("12V DC", "6-pin (Molex 39-01-2060)", "Optional Mean Well 12V 21A (252 W) supply", ""),
    "supra-hex-701": ("12V DC", "Screw terminals", "12 V supply of 100 W or more", "Project Hash states the miner draws about 75 W and uses screw terminals, not a barrel jack."),
    "avalon-nano-3s": ("USB-C PD (28V)", "USB-C", "28V 5A (140 W) adapter in the box", ""),
}
# Listings where the seller's own page says the supply is in the box, beyond what the config note shows (checked PSU_CHECKED).
PSU_IN_BOX = {("solosatoshi", "avalon-nano-3s")}
PSU_YES = re.compile(r"power supply included|power supply: north americ|power supply \+ stand in the box|power supply is included|power supply and cable in the box|psu included|adapter: us", re.I)


def psu_included(o):
    if (o["seller"], o["model"]) in PSU_IN_BOX:
        return True
    cfg = o.get("config") or ""
    if re.search(r"not mentioned|unverified", cfg, re.I):
        return False
    return bool(PSU_YES.search(cfg))


PSU_NO_ASK = re.compile(r"miner-only|no power supply|without (?:a )?power supply|power supply not included|psu not included", re.I)
PSU_YES_TITLE_ASK = re.compile(r"(?:\bw/|\bwith|\+)\s*power supply|power supply miner|\+\s*power supply", re.I)
PSU_YES_CFG_ASK = re.compile(r"power supply included|power supply \+ stand(?: in the box| included)?|power supply and cable in the box|power supply is included|psu included|\d+\s*w power supply is included", re.I)


def psu_included_status(o):
    """Ask-facing PSU inclusion: yes / no / unknown. Region labels are never treated as proof."""
    if (o.get("seller"), o.get("model")) in PSU_IN_BOX:
        return "yes"
    title = o.get("title") or ""
    cfg = o.get("config") or ""
    if PSU_NO_ASK.search(title) or PSU_NO_ASK.search(cfg):
        return "no"
    if PSU_YES_TITLE_ASK.search(title) or PSU_YES_CFG_ASK.search(cfg):
        return "yes"
    return "unknown"


def psu_models():
    return [m for m in PSU_SPECS if m in TRACKED]


def psu_best(mid):
    offs = [o for o in offers_for(mid) if in_stock(o) and psu_included(o) and usd(o) is not None]
    return min(offs, key=usd) if offs else None


def build_guide_psu():
    path = PSU_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Power supplies", path)]
    title = "What power supply does a Bitaxe need? 5V vs 12V, by model | Bitaxe Radar"
    desc = ("5V vs 12V by Bitaxe model, supply size, sharing one brick across several miners, "
            "and cheapest listings with the supply in the box.")
    rows, buy = [], []
    for m in psu_models():
        v, conn, supply, note = PSU_SPECS[m]
        w = MODELS[m]["watts"]
        rows.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td data-label="Input"><b>{esc(v)}</b></td>'
                    f'<td data-label="Plug">{esc(conn)}</td><td class="num" data-label="Stated power">{w:g} W</td>'
                    f'<td data-label="Supply the seller offers">{esc(supply)}{"<br><small>" + esc(note) + "</small>" if note else ""}</td></tr>')
        b = psu_best(m)
        if b:
            buy.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td>'
                       f'<td class="num" data-label="Cheapest with a supply in the box">{money(b["price"], b["currency"])} <small>at {esc(sname(b["seller"]))}</small></td>'
                       f'<td data-label="">{offer_link(b, "View ↗")}</td></tr>')
        else:
            buy.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td>'
                       f'<td class="num" data-label="Cheapest with a supply in the box">none in stock today</td><td data-label=""><a href="/models/{m}/">All prices</a></td></tr>')
    spec_tbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Miner</th><th>Input</th><th>Plug</th><th class="num">Stated power</th>'
                f'<th>Supply the seller offers</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div>')
    buy_tbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Miner</th><th class="num">Cheapest with a supply in the box</th><th></th></tr></thead>'
               f'<tbody>{"".join(buy)}</tbody></table></div>')
    w_oct, w_nq = MODELS["nerdoctaxe"]["watts"], MODELS["nerdqaxe-pp"]["watts"]
    w_g, w_hex = MODELS["bitaxe-gamma"]["watts"], MODELS["bitaxe-gamma-hex"]["watts"]
    combo = w_oct + w_nq
    need80 = int(round(combo / 0.8))
    headroom350 = int(round(350 * 0.8))
    gauge = G.bars([(f'{esc(SHORT["nerdoctaxe"])} + {esc(SHORT["nerdqaxe-pp"])}', combo, f"{combo:g} W", "green"),
                    (f'+ a {esc(SHORT["bitaxe-gamma-hex"])}', combo + w_hex, f"{combo + w_hex:g} W", "red")], 350,
                   marker=(headroom350, f"80% of a 350 W supply = {headroom350:g} W"),
                   caption=f'Stated: <a href="/models/nerdoctaxe/">{esc(SHORT["nerdoctaxe"])}</a> ≈{w_oct:g} W, <a href="/models/nerdqaxe-pp/">{esc(SHORT["nerdqaxe-pp"])}</a> ≈{w_nq:g} W, {esc(SHORT["bitaxe-gamma-hex"])} ≈{w_hex:g} W. Two fit; a third goes over.')
    multi = G.section("h-4", "Several miners on one power supply", gauge + G.cards([
        ("🔁", "Same voltage only", f'12V boards only on a 12V brick. Never feed a 5V board like the <a href="/models/bitaxe-gamma/">{esc(SHORT["bitaxe-gamma"])}</a> from a 12V rail.', "red"),
        ("📊", "Stay under 80%", f"Of the continuous rating, 24/7. ≈{combo:g} W of boards wants {need80:g} W or more.", "green"),
        ("🔌", "Wall watts vs dashboard watts", "A wall meter often reads 15–20% higher. Size from the higher number.", "yellow"),
        ("🧯", "Mind the power strip", "Check its continuous rating, not just the surge number.", "blue")])
        + '<p class="hint">General guidance (Nov 3, 2026). Overclocking draws more.</p>')
    faq = [("Can I use a phone charger for my Bitaxe Gamma?",
            "No. It needs a steady 5V supply with a 5.5 × 2.1 mm barrel plug and about 4 A or more."),
           ("Can I plug a 12V supply into a 5V Bitaxe?",
            "No. 12V can damage 5V boards, and a 5V supply won't run 12V (XT30) boards."),
           ("Can several miners share one power supply?",
            f"Yes, if they share a voltage and stay under about 80% of the continuous rating. A NerdOCTaxe plus a NerdQaxe++ (≈{combo:g} W) wants about {need80:g} W or more."),
           ("How big a power supply should I get?",
            "At least a quarter more than the stated watts, more if you overclock."),
           ("Do all shops include the power supply?",
            "No. The table above only counts listings that say it's in the box.")]
    body = f"""<article>
{G.hero("What power supply does a Bitaxe need?", "Small Bitaxe boards run on 5 volts. Bigger ones run on 12 volts with a different plug. The wrong one can damage the board.", g_chips(2, live=True), hero_img("bitaxe-gt-801"))}
{G.tldr(["<b>5V:</b> Bitaxe Gamma, Gamma Duo, Nerdaxe Gamma (round barrel plug).", "<b>12V:</b> Bitaxe GT 801, Naja Duo, NerdQaxe++ (yellow XT30 plug). Never swap them.",
         "Size it above the draw: a Gamma (≈20 W) needs about 4 A, so a 6 A supply is plenty."])}
{G.section("h-1", "Know your plug", G.fig(G.plugs_svg(), "Round barrel = 5V. Yellow XT30 = 12V. (Gamma Hex: 6-pin. Avalon Nano 3S: USB-C.)"))}
{G.section("h-2", "Which supply each miner needs", spec_tbl + '<p class="hint">From Solo Satoshi\'s product pages, checked Nov 1, 2026.</p>')}
{G.section("h-3", "Cheapest with the power supply in the box", aff_note_for([psu_best(m) for m in psu_models()]) + buy_tbl + f'<p class="hint">In-stock listings that say the supply is included, checked {fmt_time(latest["generated_at"])}.</p>')}
{multi}
{G.faq(faq, esc)}
{G.more([("/guides/bitaxe-setup/", "First-hour setup checklist"), ("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/guides/bitaxe-chips/", "Bitaxe chips compared"), ("/best/gifts/", "Bitcoin miner gift ideas")],
        "General guidance only. Follow the maker's instructions for your board.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "What power supply does a Bitaxe need?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")



# Monitoring apps roundup (/guides/bitaxe-monitoring-apps/). Platforms, prices and features are taken from each app's own
# App Store, Google Play or website listing (checked MON_CHECKED). No affiliate deals with any of them; neutral list.
MON_GUIDE_PATH = "/guides/bitaxe-monitoring-apps/"
MON_CHECKED = "2026-11-01"
# (name, url, runs on, price as listed, what it watches, away from home?, best for)
MON_APPS = [
    ("HashWatcher", "https://apps.apple.com/us/app/hashwatcher-miner-dashboard/id6753040236",
     "iPhone, iPad, Mac, Android", "Free; Premium $2.99/mo, $19.99/yr or $39.99 lifetime (US App Store)",
     "Bitaxe family, NerdQaxe, NMMiner, Avalon Nano 3/3S, Avalon Q and Mini 3, Lucky Miner, plus Antminers on Braiins OS, LuxOS or VNish",
     "Yes, with their HashWatcher Hub device (sold separately). Alerts for temperature, offline, best difficulty and block found.",
     "Mixed fleets, including Avalon miners, and solar automation"),
    ("Bitaxe Baller", "https://bitaxeballer.com/",
     "Mac (Apple silicon), Windows, Umbrel; phone companion", "Free (open source, MIT); Pro $29/yr",
     "Bitaxe-family miners on your home network",
     "Pro sends Discord alerts when a miner goes offline or runs hot. The free version keeps 1 hour of history.",
     "A free desktop dashboard with tuning tips and power cost"),
    ("Miner Monitor", "https://www.addictingapps.org/apps/minermonitor/",
     "iPhone, iPad", "Free for 1 miner and 1 pool; Pro $2.99/mo, $19.99/yr or $49.99 lifetime",
     "Bitaxe, NerdQaxe and other AxeOS miners, plus your workers on public-pool.io and solo.ckpool.org",
     "Pool stats by payout address work from anywhere. Miner alerts only fire while the app is open.",
     "Checking solo pool stats when you're out"),
    ("AxeSentry", "https://apps.apple.com/us/app/axesentry/id6781810919",
     "iPhone, iPad", "$0.99 one-time",
     "Bitaxe, NerdAxe, NerdQAxe and NMAxe miners running AxeOS",
     "Home Wi-Fi only. Alerts for high temp, low hashrate, offline, new best share and block found; optional auto-reboot.",
     "A cheap watchdog that reboots a stuck miner"),
    ("Traxe", "https://apps.apple.com/us/app/traxe-track-bitaxe-hashrate/id6744660207",
     "iPhone, Apple Watch", "Free; Pro $2.99/mo or $9.99 one-time (5 miners)",
     "Bitaxe, NerdQAxe and other ESP-Miner (AxeOS) miners",
     "Finds miners on your Wi-Fi; Lock Screen and Home Screen widgets show total hashrate.",
     "A simple phone view with widgets"),
]


def build_guide_monitoring():
    path = MON_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Monitoring apps", path)]
    title = "Best Bitaxe monitoring apps: HashWatcher, Bitaxe Baller and more | Bitaxe Radar"
    desc = "Five apps that watch your Bitaxe, NerdQaxe or Avalon Nano: what each runs on, what it costs, and which ones can alert you when you're away from home."
    tones = ("blue", "orange", "green", "purple", "yellow")
    icons = ("📱", "🖥️", "🏊", "🛡️", "⌚")
    app_cards = G.cards([(icons[i], g_ext(u, esc(n)),
                          f"<b>{esc(best)}.</b> <br><small>📲 {esc(plat)}<br>💲 {esc(price)}<br>🌍 {esc(away)}</small>", tones[i])
                         for i, (n, u, plat, price, works, away, best) in enumerate(MON_APPS)])
    faq = [("Do I need an app to monitor my Bitaxe?",
            "No. Type its IP address into a browser on the same Wi-Fi. Apps add alerts and a phone view."),
           ("How can I check my Bitaxe when I'm not home?",
            "Free: look up your address on your pool's page (public-pool.io, solo.ckpool.org). Or HashWatcher's Hub, or Bitaxe Baller Pro alerts."),
           ("Should I open a port on my router to reach my miner?",
            "We wouldn't. The dashboard has no password, so anyone could change your pool."),
           ("Will an app slow down my miner?",
            "No. They only read the stats the miner already reports."),
           ("Which app works with the Avalon Nano 3S?",
            "Of these five, HashWatcher. The others are built for AxeOS miners.")]
    body = f"""<article>
{G.hero("Best apps to monitor your Bitaxe", "Your miner's dashboard only works on home Wi-Fi and never warns you. These apps add alerts and a phone view.", g_chips(2, checked=f'Apps checked <time datetime="{MON_CHECKED}">Nov 1, 2026</time>'), hero_img("bitaxe-gamma"))}
{G.tldr(["<b>One miner:</b> the free dashboard plus your pool's stats page is enough.",
         f'<b>iPhone + alerts:</b> {g_ext("https://apps.apple.com/us/app/axesentry/id6781810919", "AxeSentry")} ($0.99). <b>Free desktop:</b> {g_ext("https://bitaxeballer.com/", "Bitaxe Baller")}.',
         f'<b>Mixed fleet, Android or Avalon:</b> {g_ext("https://apps.apple.com/us/app/hashwatcher-miner-dashboard/id6753040236", "HashWatcher")}.'])}
{G.section("h-1", "At home vs away", G.fig(G.monitor_svg(), "At home your phone reads the miner over Wi-Fi. Away, your pool's stats page shows if it's still hashing."))}
{G.section("h-2", "The five apps", app_cards + '<p class="hint">Prices as listed on Nov 1, 2026. HashWatcher also supports Avalon miners. No deals with any app.</p>')}
{G.section("h-3", "Away from home", G.cards([
        ("🆓", "Free way", "Your pool's site. Zero hashrate = off or lost Wi-Fi.", "green"),
        ("🔔", "Phone alerts", "HashWatcher (with its Hub) or Bitaxe Baller Pro (Discord).", "blue"),
        ("🚫", "No port forwarding", "The miner's page has no login.", "red")]))}
{G.section("h-4", "What to watch for", G.cards([
        ("📉", "Low hashrate", '<a href="/guides/is-my-bitaxe-normal/">Is my Bitaxe normal?</a>', "orange"),
        ("🌡️", "Rising chip temp", "Near the stop point.", "red"),
        ("📴", "Offline or zero shares", 'Usually Wi-Fi or a pool typo. <a href="/guides/bitaxe-setup/">Setup checklist</a>', "yellow"),
        ("🏆", "Best difficulty", 'Your luckiest share so far. <a href="/solo-odds/#h-best">What it means</a>', "purple")]))}
{G.faq(faq, esc)}
{G.more([("/guides/bitaxe-setup/", "First-hour setup checklist"), ("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/guides/bitaxe-firmware/", "Bitaxe firmware compared"), ("/best/beginners/", "Best miners for beginners"), ("/guides/bitaxe-noise/", "How loud are home miners?")],
        "Bitaxe Radar is independent and not paid by any app listed here.")}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Best apps to monitor your Bitaxe", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")



# Noise comparison table (/guides/bitaxe-noise/). dB figures come only from the NOISE map above
# (maker/seller stated numbers with a source label). We do not invent or measure dB ourselves.
NOISE_GUIDE_PATH = "/guides/bitaxe-noise/"
NOISE_CHECKED = "2026-11-03"


def noise_models():
    """Tracked miners that have a cited noise figure, quietest first (fanless = 0)."""
    return sorted([m for m in NOISE if m in TRACKED and m not in NOINDEX_MODELS],
                  key=lambda m: (NOISE[m][0], MODELS[m]["watts"], SHORT[m]))


def build_guide_noise():
    path = NOISE_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Noise levels", path)]
    title = "How loud are home Bitcoin miners? Noise table (dB) | Bitaxe Radar"
    desc = "Stated noise levels for home Bitcoin miners side by side, quietest first, with today's price and a buy link. Figures are the makers' or sellers' own numbers."
    rows = []
    for m in noise_models():
        db, text, src = NOISE[m]
        best = STATS[m]["best"]
        price = (f'{money(best["price"], best["currency"])} <small>at {esc(sname(best["seller"]))}</small>' if best else "not in stock")
        go = offer_link(best, "Buy ↗", cls="btn sm") if best else f'<a href="/models/{m}/">See prices</a>'
        rows.append(f'<tr><td class="pool-name"><a href="/models/{m}/">{esc(SHORT[m])}</a></td>'
                    f'<td data-label="Stated noise"><b>{"silent (no fans)" if db == 0 else esc(text)}</b><br><small>{esc(src)}</small></td>'
                    f'<td class="num" data-label="Today\'s price">{price}</td><td data-label="">{go}</td></tr>')
    tbl = (f'<div class="tablewrap pool-wrap"><table class="pool-tbl"><thead><tr><th>Miner</th><th>Stated noise · source</th><th class="num">Today\'s price</th><th></th>'
           f'</tr></thead><tbody>{"".join(rows)}</tbody></table></div>')

    def tone(db):
        return "green" if db <= 35 else ("yellow" if db <= 45 else ("orange" if db <= 52 else "red"))
    chart = G.bars([(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>', NOISE[m][0], "silent" if NOISE[m][0] == 0 else f"{NOISE[m][0]:g} dB", tone(NOISE[m][0])) for m in noise_models()],
                   60, caption="Highest stated figure per model (fanless = 0). dB figures are the makers' or sellers' own numbers, not our lab measurements.")
    faq = [("Are these our measurements?",
            "No. They're the maker's or a shop's stated figures, with the source labeled."),
           ("How loud is 40 dB?",
            "A quiet library. Under about 35 dB suits a bedroom; over 50 dB is garage territory."),
           ("Are Bitaxe Gamma boards quiet?",
            "Most owners find them fairly quiet, but no shop publishes a dB figure, so we don't list it."),
           ("Does a lower power mode make a miner quieter?",
            "Usually yes. Cooler chips mean slower fans."),
           ("What if I need a silent room?",
            "Pick a fanless design (Heatbit Canvas or Bitwater) or put the miner in another room.")]
    quiet = [m for m in noise_models() if STATS[m]["best"]][:3]
    body = f"""<article>
{G.hero("How loud are home Bitcoin miners?", "Every miner we track that publishes a noise figure, quietest first, with today's price.", g_chips(1, live=True, checked=f'Noise checked <time datetime="{NOISE_CHECKED}">Nov 3, 2026</time>'), hero_img("avalon-nano-3s"))}
{G.tldr(['<b>Silent:</b> fanless heaters like the <a href="/models/heatbit-canvas/">Heatbit Canvas</a> (maker-stated: no fans).',
         "<b>Quiet desk miner:</b> look for about 30–40 dB stated.", "<b>Room heaters:</b> often 45–60 dB at full power. Look for a night mode."])}
{G.section("h-2", "Noise at a glance", chart)}
{G.section("h-3", "What the numbers sound like", G.cards([
        ("🤫", "~30 dB", "A whisper. Fine for most bedrooms.", "green"),
        ("📚", "~40 dB", "A quiet library. OK on a desk all day.", "yellow"),
        ("🗣️", "~50 dB", "Normal talking. Living room or garage.", "orange"),
        ("🍽️", "~60 dB", "A dishwasher. Utility room, or a door between you.", "red")])
        + "<p>Distance, a door and a low mode all help.</p>")}
{G.section("h-read", "How to read a noise figure",
    "<p>The numbers in the table are the makers' or sellers' stated figures, with the source named. They are not our lab measurements, and they are usually the top of a range or a full-power mode. Distance, a closed door, and a lower power mode all change what you hear. A fanless heater can be silent and still need space-heater clearance.</p>"
    "<p>If you need a bedroom machine, start with the quietest stated figures and read <a href=\"/best/quiet/\">quietest Bitcoin miners</a>. If you need room heat, noise and watts rise together; see <a href=\"/best/heating-a-room/\">safe heater miners for a bedroom</a>.</p>")}
{G.section("h-4", "Full table with buy links", aff_note_for([STATS[m]["best"] for m in noise_models()]) + tbl + '<p class="hint">Before shipping and tax. Miners without a published figure aren\'t listed.</p>')}
{buy_box([(m, f"Quiet pick · {NOISE[m][1]}") for m in quiet], "Quietest in stock today")}
{G.faq(faq, esc)}
{G.more([("/best/quiet/", "Quietest Bitcoin miners"), ("/compare/avalon-nano-3s-vs-hammer-bc04/", "Avalon Nano 3S vs Hammer BC04"), ("/guides/bitaxe-power-supply/", "Which power supply?"), ("/guides/bitcoin-mining-heat-your-home/", "Mining to heat your home"), ("/find-my-miner/", "Find my miner quiz")])}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "How loud are home Bitcoin miners?", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# First-hour setup checklist (/guides/bitaxe-setup/). Facts from the open-source AxeOS firmware (ESP-Miner), checked Oct 29 2026:
# setup hotspot named Bitaxe_XXXX (last 4 hex digits of its MAC), open network with a captive portal; the screen shows a QR code for it
# and, once connected, the miner's IP address; the ESP32-S3 chip it runs on has 2.4 GHz Wi-Fi only; default pool public-pool.io port 21496,
# default fallback solo.ckpool.org port 3333; the Pool page warns when the User field is still the default factory Bitcoin address.
SETUP_GUIDE_PATH = "/guides/bitaxe-setup/"
SETUP_CHECKED = "2026-10-29"
SETUP_DEFAULT_POOL = ("public-pool.io", 21496)
SETUP_DEFAULT_FALLBACK = ("solo.ckpool.org", 3333)


def build_guide_setup():
    path = SETUP_GUIDE_PATH
    trail = [("Home", "/"), ("Guides", "/guides/"), ("First-hour setup", path)]
    title = "Bitaxe setup: your first-hour checklist (Wi-Fi, pool, address) | Bitaxe Radar"
    desc = "Just unboxed a Bitaxe? Connect it to Wi-Fi, point it at a pool with your own Bitcoin address, and check it's running right, step by step."
    pu, pp = SETUP_DEFAULT_POOL
    fu, fp = SETUP_DEFAULT_FALLBACK
    faq = [("Why can't my Bitaxe find my Wi-Fi?",
            "It only works with 2.4 GHz Wi-Fi. If it can't see your network, turn on a separate 2.4 GHz network in your router."),
           ("What do I put in the User field?",
            "Your own Bitcoin address, optionally plus a miner name (youraddress.bitaxe1). Password: usually x."),
           ("Do I need an account with the pool?",
            "Not for Public Pool or Solo CKPool: your address is your login. Braiins asks you to sign up."),
           ("How do I find my Bitaxe's dashboard later?",
            "Type the IP address from its screen into a browser on the same Wi-Fi."),
           ("My Bitaxe is on, but the hashrate is 0. What's wrong?",
            "Usually a typo in the pool address or port, or it's not on Wi-Fi yet. Check Pool settings and save.")]
    body = f"""<article>
{G.hero("Bitaxe setup: your first-hour checklist", "Get it on Wi-Fi, point it at a pool that pays <em>your</em> Bitcoin address, and check it's running right.", g_chips(2, checked=f'AxeOS checked <time datetime="{SETUP_CHECKED}">Oct 29, 2026</time>'), hero_img("bitaxe-gamma"))}
{G.tldr(["Join the miner's own setup Wi-Fi, then give it your home Wi-Fi (2.4 GHz only).",
         "In Pool settings, replace the User field with <b>your own Bitcoin address</b>. Do the backup pool too.",
         "After 10 minutes, check shares are going up and the hashrate looks normal."])}
{G.section("h-0", "Have these ready", G.cards([
        ("🔑", "Your Bitcoin address", "From a wallet you own.", "orange"),
        ("📶", "Wi-Fi password", "2.4 GHz Wi-Fi only.", "blue"),
        ("🔌", "Its own power supply", '5 V or 12 V. <a href="/guides/bitaxe-power-supply/">Which?</a>', "yellow"),
        ("🌬️", "Airflow", "Fan side clear.", "green")]))}
{G.section("h-1", "4 steps to mining", G.fig(G.bitaxe_screen_svg(), "When you first plug it in, the screen shows a setup Wi-Fi name and a QR code.") + G.steps([
        ("📲", "Join its setup Wi-Fi", "Plug in. Scan the QR code or join <b>Bitaxe_XXXX</b> (no password)."),
        ("📶", "Add your home Wi-Fi", "Pick your 2.4 GHz network and save. The screen shows its new IP address."),
        ("🏊", "Set pool + your address", f"Type the IP in a browser → Pool. Default: Public Pool ({esc(pu)}, port {pp}), backup Solo CKPool ({esc(fu)}, port {fp}). Put your address in User on both."),
        ("✅", "Check it's mining", "Shares climb within minutes. After 10 minutes a Gamma averages near 1.07 TH/s at stock.")]))}
{G.section("h-4", "Is it healthy?", G.cards([
        ("📈", "Hashrate", 'Compare with <a href="/guides/is-my-bitaxe-normal/">stock numbers</a>.', "green"),
        ("🌡️", "Temperature", f"Fan aims for {AXEOS_TEMP_TARGET}°C; stops mining above {AXEOS_ASIC_STOP}°C.", "red"),
        ("⚠️", "Factory address warning", "Means the User field still needs your address.", "yellow"),
        ("🏆", "Best difficulty", '<a href="/solo-odds/#h-best">What it means</a>', "purple")]))}
{G.section("h-why", "What the first hour is actually doing",
    "<p>A new Bitaxe makes its own setup Wi-Fi, named like Bitaxe_XXXX. You join that network, give the miner your home Wi-Fi password, and then open its dashboard in a browser. The ESP32 in a Bitaxe only joins 2.4 GHz Wi-Fi. If the miner cannot see your network, the usual fix is a separate 2.4 GHz name on the router.</p>"
    "<p>The pool user field must be a Bitcoin address you control. The factory default address is not yours. Set the backup pool too. After about 10 minutes, shares should be climbing and the 10-minute hashrate should sit near the stock figure for your board. If hashrate stays at zero, check Wi-Fi, the pool host and port, and the address for typos.</p>")}
{G.section("h-5", "Nice to do in week one", G.cards([
        ("💾", "Latest firmware", '<a href="/guides/bitaxe-firmware/">Update safely</a>.', "blue"),
        ("💸", "Power cost", '<a href="/guides/is-home-mining-worth-it/">What it costs at your price</a>.', "orange"),
        ("🎟", "Your odds", '<a href="/solo-odds/">Solo odds calculator</a>.', "green"),
        ("📱", "Alerts", '<a href="/guides/bitaxe-monitoring-apps/">Monitoring apps</a>.', "purple")]))}
{G.faq(faq, esc)}
{G.more([("/guides/is-my-bitaxe-normal/", "Is my Bitaxe normal?"), ("/guides/bitcoin-mining-pools/", "Which mining pool?"), ("/guides/bitaxe-firmware/", "Bitaxe firmware compared"), ("/guides/bitaxe-power-supply/", "Which power supply?"), ("/guides/bitaxe-monitoring-apps/", "Monitoring apps")],
        f'Based on the open-source {g_ext(AXEOS_SRC, "AxeOS firmware")}, checked <time datetime="{SETUP_CHECKED}">Oct 29, 2026</time>. Menus can move between versions.')}
</article>"""
    layout(path, title, desc, body, crumbs=trail, jsonld=[guide_ld(path, "Bitaxe setup: your first-hour checklist", desc), faq_ld(faq)], lastmod=GUIDES_REFRESHED, og_type="article")


# ---------------------------------------------------------------------------------------------
# Solo odds calculator (/solo-odds/) and solo wins feed (/solo-wins/). Odds use the same network inputs as earnings.py.
# Wins come from data/solo_wins.json (collector/solo_wins.py: mempool.space pool tags + SoloLuck.io's CC BY 4.0 record).
# ---------------------------------------------------------------------------------------------
def _load_wins():
    try:
        d = json.loads((ROOT / "data" / "solo_wins.json").read_text())
        return d, [w for w in d.get("wins", []) if w.get("time")]
    except Exception:
        return {}, []


def _load_bitaxe_wins():
    """Curated, source-backed Bitaxe block finds. Hardware is never inferred from the chain."""
    try:
        d = json.loads((ROOT / "data" / "bitaxe_wins.json").read_text())
        return [w for w in d.get("wins", []) if w.get("height") and w.get("time") and w.get("source_url")]
    except Exception:
        return []


SOLO_DATA, SOLO_WINS = _load_wins()
BITAXE_WINS = _load_bitaxe_wins()
NOW = datetime.now(timezone.utc)
SOLO_CREDIT = ('Block list from <a href="https://mempool.space/mining">mempool.space</a> pool tags (Solo CKPool, Public Pool, Parasite, Braiins Solo, SoloPool.com). '
               'Extra solo blocks and reported miner details from SoloLuck.io, '
               '<a href="https://sololuck.io/legends">“The Solo Block Record”</a>, '
               '<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>.')


def fmt_date(iso):
    d = parse_t(iso)
    return f"{d:%b} {d.day}, {d.year}"


def fmt_hs(hs):
    for div, unit in ((1e15, "PH/s"), (1e12, "TH/s"), (1e9, "GH/s")):
        if hs >= div:
            return f"{float(f'{hs / div:.3g}'):g} {unit}"
    return f"{hs:,.0f} H/s"


def fmt_ths(th):
    return fmt_hs(th * 1e12)


def win_url(w):
    return f"https://mempool.space/block/{w.get('hash') or w['height']}"


def win_device(w):
    """(text, known) for the winning machine, from the winner's own public report only. Never guessed."""
    if w.get("rented"):
        return "Device: rented hashrate", True
    if w.get("hashrate_hs"):
        name = w.get("hardware") or "not named"
        return f'Device: {name} (≈{fmt_hs(w["hashrate_hs"])}, reported by winner)', True
    return "Device: unknown", False


def device_html(w):
    t, known = win_device(w)
    return f'<span class="dev{"" if known else " unk"}">{esc(t)}</span>'


def days_since(w):
    return max(0, (NOW - parse_t(w["time"])).days)


def size_match(mid):
    """Newest win whose publicly reported hashrate is within half to double this model's hashrate."""
    th = MODELS[mid]["hashrate_ths"]
    return next((w for w in SOLO_WINS if w.get("hashrate_hs") and not w.get("rented") and 0.5 <= w["hashrate_hs"] / 1e12 / th <= 2), None)


def solo_win_html(mid):
    if not SOLO_WINS:
        return ""
    w = SOLO_WINS[0]
    d = days_since(w)
    lines = [f'<p>Last solo block win: <b>{fmt_date(w["time"])}</b> ({plural(d, "day")} ago)<br>Pool: {esc(w["pool"])} · {device_html(w)}</p>']
    s = size_match(mid)
    if s:
        lines.append(f'<p>Last win by a miner this size: <b>{fmt_date(s["time"])}</b><br>Pool: {esc(s["pool"])} · {device_html(s)}</p>')
    th = MODELS[mid]["hashrate_ths"]
    return (f'<section class="solowin" aria-label="Solo block wins">{"".join(lines)}'
            f'<p class="hint"><a href="/solo-odds/?th={th:g}">Your solo odds</a> · <a href="/solo-wins/">All solo wins</a>'
            + (" · “This size” = winner-reported hashrate within 2× of this one." if s else "") + "</p></section>")


def wins_last_year():
    return [w for w in SOLO_WINS if NOW - parse_t(w["time"]) <= timedelta(days=365)]


def odds_tiles(th):
    rows, wait = E.solo_rows(th, NET)
    lab = {"day": "Per day", "year": "Per year", "5y": "Over 5 years"}
    t = "".join(f'<div class="etile"><small>{lab[k]}</small><b data-solo="{k}-in">{esc(one)}</b><span data-solo="{k}-pct">{esc(pct)}</span></div>' for k, pct, one in rows)
    t += f'<div class="etile"><small>Average wait</small><b data-solo="wait">{esc(wait.replace("about ", ""))}</b><span>for one block, on average</span></div>'
    return t


def build_solo_odds():
    if not NET:
        return
    path = "/solo-odds/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Solo odds calculator", path)]
    title = "Solo mining odds calculator: your chance of a Bitcoin block | Bitaxe Radar"
    desc = "Solo Bitcoin mining odds for any hashrate: your chance of a block per day, per year and over 5 years at today's network hashrate. Honest: it's a lottery."
    g = "bitaxe-gamma" if "bitaxe-gamma" in TRACKED else SOLO_SET[0]
    gth = MODELS[g]["hashrate_ths"]
    so = E.solo_odds(gth, NET)
    opts = "".join(f'<option value="{MODELS[m]["hashrate_ths"]:g}"{" selected" if m == g else ""}>{esc(SHORT[m])} ({fmt_ths(MODELS[m]["hashrate_ths"])})</option>'
                   for m in sorted(LIVE_TRACKED, key=lambda m: (MODELS[m]["hashrate_ths"], SHORT[m])))
    form = (f'<form class="solobox" id="solo-form" hidden><label for="solo-m">Pick a miner</label>'
            f'<select id="solo-m"><option value="">Your own hashrate</option>{opts}</select>'
            f'<label for="solo-h">or type your hashrate</label><span class="sin"><input id="solo-h" type="number" inputmode="decimal" min="0" step="any" value="{gth:g}">'
            '<select id="solo-u" aria-label="Unit"><option value="gh">GH/s</option><option value="th" selected>TH/s</option><option value="ph">PH/s</option></select></span></form>')
    ex = sorted([m for m in SOLO_SET if m in LIVE_TRACKED], key=lambda m: MODELS[m]["hashrate_ths"])
    rows = ""
    for m in ex:
        th = MODELS[m]["hashrate_ths"]
        r, wait = E.solo_rows(th, NET)
        rows += (f'<tr><td><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num">{fmt_ths(th)}</td><td class="num nw">{esc(r[1][2])}</td>'
                 f'<td class="num nw">{esc(wait.replace("about ", ""))}</td></tr>')
    tbl = (f'<div class="tablewrap"><table class="calc-tbl"><thead><tr><th>Miner</th><th class="num">Hashrate</th><th class="num">Chance per year</th>'
           f'<th class="num">Avg. wait</th></tr></thead><tbody>{rows}</tbody></table></div>')
    ly = wins_last_year()
    small = [w for w in SOLO_WINS if w.get("hashrate_hs") and not w.get("rented") and w["hashrate_hs"] <= 10e12]
    eh = NET["network_hashrate_hs"] / 1e18
    faq = [("What are my odds of solo mining a Bitcoin block?",
            f"Your share of the network's hashrate, times 144 blocks a day. With the network at about {eh:,.0f} EH/s, a {SHORT[g]} ({fmt_ths(gth)}) has about a 1 in {E.fmt_big(so['one_in_year'])} chance a year. Type your own hashrate above."),
           ("Has anyone actually won a block with a small miner?",
            f"Yes, rarely. Solo pools found {len(ly)} blocks in the past 12 months"
            + (f", and some winners reported small miners, for example ≈{fmt_hs(small[0]['hashrate_hs'])} on {fmt_date(small[0]['time'])}" if small else "")
            + ". Thousands of people solo mine, so a few lucky ones win while almost everyone wins nothing."),
           ("If I keep mining longer, am I due for a win?",
            "No. Every block is a fresh draw, and past attempts don't add up. The 5-year figure is the chance of at least one block in 5 years if the network stayed the same size. It usually grows, which makes the odds worse."),
           ("Is solo mining worth it?",
            "Not as income. Think of it as a lottery ticket you pay for with electricity. A tiny miner costs a few dollars a month to run, and the most likely result is no block at all."),
           ("What is best difficulty (best diff)?",
            f"It's the highest-scoring share your miner has found since it started, shown on its dashboard (for example 240K or 4.29G). Think of it as a high score. A block needs a share at network difficulty, about {E.fmt_diff(NET['difficulty'])} right now. A high best diff doesn't bring you closer: every hash is a fresh try."),
           ("Why do the odds change?",
            "They depend on the network's total hashrate, which changes daily as miners join or leave. Bitcoin's difficulty adjusts about every two weeks to keep blocks near 10 minutes apart.")]
    body = f"""<article>
<header class="hero"><h1>Solo odds calculator</h1>
<p class="lede">Your real chance of finding a whole Bitcoin block on your own. Plain truth first: solo mining is a lottery, and most solo miners never win.</p>
<p class="meta">Network ≈ {eh:,.0f} EH/s from mempool.space · updated {tag_time(NET["fetched_at"])}</p>
{form}</header>
<section class="earnbox" aria-labelledby="h-odds"><h2 id="h-odds">Chance of finding a block at <span data-solo="th">{fmt_ths(gth)}</span></h2>
<div class="etiles four">{odds_tiles(gth)}</div>
<p class="netline">A block pays about {block_usd_text(so)} right now (≈{E.block_btc(NET):.3f} BTC), all to the one miner who finds it.</p>
<p class="hint">The math: your share of the network's hashrate × 144 blocks a day. Assumes the network stays its current size. Odds, not a forecast. Not financial advice.</p>
{how_we_calculate("solo")}</section>
{best_diff_section(gth)}
<section aria-labelledby="h-ours"><h2 id="h-ours">Odds for the solo miners we track</h2>{tbl}
<p class="hint">Seller-stated hashrate. <a href="/solo-miners/">Prices for solo miners →</a></p></section>
<section aria-labelledby="h-wins"><h2 id="h-wins">People do win, sometimes</h2>
<p>{solo_wins_line()}</p><p><a class="btn ghost" href="/solo-wins/">See recent solo wins</a></p></section>
<section aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>{"".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)}
<p><a href="/guides/solo-vs-pool-mining/">Solo vs pool, in plain words</a> · <a href="/guides/is-home-mining-worth-it/">Is home mining worth it?</a></p></section>
</article>"""
    scripts = f'<script>window.RADAR_SOLO={json.dumps({"network_hashrate_hs": NET["network_hashrate_hs"], "difficulty": NET["difficulty"]})};</script>\n<script src="/solo.js" defer></script>\n'
    app = {"@context": "https://schema.org", "@type": "WebApplication", "name": "Solo mining odds calculator", "url": BASE + path, "applicationCategory": "UtilitiesApplication",
           "operatingSystem": "Any", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "description": desc}
    layout(path, title, desc, body, crumbs=trail, jsonld=[app, faq_ld(faq)], scripts=scripts)


def best_diff_section(th):
    """'What does my best difficulty mean?' box on /solo-odds/. The hashrate comes from the calculator above (site/solo.js)."""
    nd = E.fmt_diff(NET["difficulty"])
    ms = "".join(f'<tr><td>{d}</td><td class="num nw" data-solo="ms{i}">{esc(w)}</td></tr>' for i, (d, w) in enumerate(E.milestone_rows(th)))
    return f"""<section class="earnbox" aria-labelledby="h-best"><h2 id="h-best">What does my best difficulty mean?</h2>
<p>Your miner's dashboard shows a <b>best difficulty</b> (often "best diff"), like 240K or 4.29G. It's your miner's high score: the luckiest share it has found. To win a block, one share has to reach the network difficulty, which is <b>{nd}</b> right now.</p>
<form class="solobox" id="best-form" hidden><label for="best-d">Type your best difficulty</label>
<input id="best-d" type="text" inputmode="decimal" autocomplete="off" placeholder="e.g. 4.29G or 240K" spellcheck="false">
<p class="hint" id="best-bad" hidden>Type a number, with K, M, G or T after it if your dashboard shows one.</p></form>
<div id="best-out" class="bestout" hidden><p>Your best: <b id="best-you"></b>. A block needs <b id="best-net">{nd}</b>, <span id="best-times"></span>.</p>
<p>At <span data-solo="th">{fmt_ths(th)}</span>, a share this high shows up <b id="best-often"></b> on average.</p></div>
<p class="hint">A high best diff isn't progress toward a block. Every hash is a fresh try, so a lucky high score last week doesn't make the next block any closer.</p>
<h3>How often a share this high turns up at <span data-solo="th">{fmt_ths(th)}</span></h3>
<div class="tablewrap"><table class="calc-tbl"><thead><tr><th>Best difficulty</th><th class="num">Average wait</th></tr></thead><tbody>{ms}</tbody></table></div>
<p class="hint">Average wait = difficulty × 2³² hashes ÷ your hashrate. Change the hashrate at the top to update it. K = thousand, M = million, G = billion, T = trillion.</p></section>"""


def bitaxe_win_record(curated):
    """Prefer the collector's on-chain fields when the same height is already in solo_wins.json."""
    live = next((w for w in SOLO_WINS if w.get("height") == curated["height"]), None)
    out = dict(curated)
    if live:
        for k in ("hash", "time", "pool", "reward_btc"):
            if live.get(k) not in (None, ""):
                out[k] = live[k]
    return out


def bitaxe_wins_box():
    """Fact box for /solo-wins/: documented Bitaxe blocks, with on-chain links and source notes."""
    wins = [bitaxe_win_record(w) for w in BITAXE_WINS]
    if not wins:
        return ""
    n = len(wins)
    items = []
    for w in wins:
        rw = f'{w["reward_btc"]:.3f} BTC' if w.get("reward_btc") else ""
        src = ""
        if w.get("source_url") and w.get("source_label"):
            src = f'<a href="{esc(w["source_url"])}" rel="noopener">{esc(w["source_label"])} ↗</a>'
        items.append(
            f'<li><div class="wtop"><b>{fmt_date(w["time"])}</b><span>{rw}</span></div>'
            f'<div class="wpool">Pool: {esc(w["pool"])}</div>'
            f'<p class="bnote">{esc(w.get("note") or "")}</p>'
            f'<div class="blinks"><a href="https://mempool.space/block/{int(w["height"])}" rel="noopener">Block {int(w["height"]):,} on mempool.space ↗</a>'
            f'{src}</div></li>'
        )
    return f"""<section class="bitaxe-wins" aria-labelledby="h-bitaxe"><h2 id="h-bitaxe">Has a Bitaxe ever found a Bitcoin block?</h2>
<p class="bitaxe-yes"><b>Yes — {plural(n, "documented Bitcoin block")}.</b></p>
<p>The blockchain does not record the mining device, so hardware attribution comes from pool logs, pool operators, or owner reports.</p>
<ol class="bitaxe-list">{"".join(items)}</ol>
<p class="hint">Most rows below still say Device: unknown because the blockchain never stores miner hardware. We only list Bitaxe wins backed by pool logs, pool operator posts, or owner reports.</p></section>"""


def solo_wins_line():
    if not SOLO_WINS:
        return "Solo blocks are rare: across all public solo pools, about one a month."
    w, n = SOLO_WINS[0], len(wins_last_year())
    return (f"The last solo block was found {plural(days_since(w), 'day')} ago, on {fmt_date(w['time'])} (pool: {esc(w['pool'])}). "
            f"Solo pools found {plural(n, 'block')} in the past 12 months, out of about 52,000.")


def build_solo_wins():
    if not SOLO_WINS:
        return
    path = "/solo-wins/"
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Solo wins", path)]
    w0, ly = SOLO_WINS[0], wins_last_year()
    title = f"Solo Bitcoin block wins: latest {fmt_date(w0['time'])} ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = (f"Recent Bitcoin blocks found by solo miners: {len(ly)} in the past 12 months. Last one {fmt_date(w0['time'])} on {w0['pool']}. Dates, pools, rewards and reported miners.")

    def li(w):
        rw = f'{w["reward_btc"]:.3f} BTC' if w.get("reward_btc") else ""
        return (f'<li><div class="wtop"><b>{fmt_date(w["time"])}</b><span>{rw}</span></div>'
                f'<div class="wpool">Pool: {esc(w["pool"])}</div><div class="wminer">{device_html(w)}</div>'
                f'<a href="{esc(win_url(w))}" rel="noopener">Block {w["height"]:,} on mempool.space ↗</a></li>')
    first, rest = SOLO_WINS[:20], SOLO_WINS[20:]
    since = SOLO_WINS[-1]
    body = f"""<article>
<header class="hero"><h1>Solo block wins</h1>
<p class="lede">Every Bitcoin block found by a solo miner gives the whole reward to one person. Here are the recent ones we know of.</p>
<p class="bigline"><b>{plural(days_since(w0), "day")}</b> since the last solo win ({fmt_date(w0["time"])}, pool: {esc(w0["pool"])})</p>
<p class="hint">Pool = the service the winner mined through. Device = the machine they used, if they shared it.</p>
<p class="meta">{plural(len(ly), "solo block")} in the past 12 months · checked {tag_time(SOLO_DATA.get("checked_at") or SOLO_DATA.get("fetched_at"))}</p></header>
{bitaxe_wins_box()}
<section aria-labelledby="h-list"><h2 id="h-list">Recent solo wins</h2>
<ul class="wins">{"".join(li(w) for w in first)}</ul>
{f'<details class="more"><summary>Older wins, back to {fmt_date(since["time"])}</summary><ul class="wins">{"".join(li(w) for w in rest)}</ul></details>' if rest else ""}
<p class="hint">Most winners never share their device, so it shows as unknown. We don't guess. Reward = block subsidy + fees.</p></section>
<section aria-labelledby="h-odds"><h2 id="h-odds">What are your odds?</h2>
<p>About 52,000 blocks are found a year and solo miners get only a handful. For one small miner it's a long-shot lottery.</p>
<p><a class="btn" href="/solo-odds/">Check your solo odds</a></p>
<p><a href="/solo-miners/">Best miners for solo mining</a> · <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a></p></section>
<section><p class="hint">Data: {SOLO_CREDIT} Blocks since the April 2024 halving. Checked every 6 hours.</p></section>
</article>"""
    layout(path, title, desc, body, crumbs=trail, lastmod=SOLO_DATA.get("fetched_at"))


# ---------------------------------------------------------------------------------------------
# Room heat calculator (/heat-calculator/). Mirrors site/heat.js (tests/test_heat_calc.py).
# ---------------------------------------------------------------------------------------------
HEAT_WPSF = {"good": 7, "average": 10, "poor": 13}     # rule-of-thumb watts of heat per sq ft (8 ft ceiling)
HEAT_FIT_LABEL = {"fits": "Can heat this room", "helps": "Adds warmth, won't heat it alone", "big": "More heat than this room needs",
                  "small": "Too small for this room"}


def heat_need(sqft, ins="average"):
    return sqft * HEAT_WPSF.get(ins, HEAT_WPSF["average"])


def heat_fit(heat_w, need_w):
    r = heat_w / need_w
    return "big" if r > 1.6 else "fits" if r >= 0.8 else "helps" if r >= 0.3 else "small"


def heat_rank(heat_w, need_w):
    return {"fits": 0, "helps": 1, "big": 2, "small": 3}[heat_fit(heat_w, need_w)] * 1e6 + abs(heat_w - need_w)


NOT_ROOM_HEAT = {"heatbit-bitwater"}   # heats a water tank, not the room


def heat_candidates():
    """Miners that give off enough heat to matter in a room (100 W+), with a price a shopper can see."""
    return [m for m in LIVE_TRACKED if draw_watts(m) >= 100 and show_price(m) is not None and m not in NOT_ROOM_HEAT]


def build_heat_calc():
    path = "/heat-calculator/"
    ms = heat_candidates()
    if not ms:
        return
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Room heat calculator", path)]
    title = "Room heat calculator: which Bitcoin heater miner fits your room? | Bitaxe Radar"
    desc = "Type your room size and see how much heat it needs, and which heater and home Bitcoin miners can heat it, with today's prices."
    sq0, ins0 = 150, "average"
    n0 = heat_need(sq0, ins0)

    def li(m):
        hw, ft = draw_watts(m), heat_fit(draw_watts(m), n0)
        st = STATS[m]
        price = f"from {money(show_price(m))}" + ("" if st["best"] else " (pre-order)")
        return (f'<li data-w="{hw:g}"{" hidden" if ft == "small" else ""}><a class="hn" href="/models/{m}/">{esc(SHORT[m])}</a><span class="hp">{price}</span>'
                f'<span class="hs">≈{hw:,g} W · ≈{btu(hw):,.0f} BTU/h at full power</span><span class="fit f-{ft}">{esc(HEAT_FIT_LABEL[ft])}</span></li>')
    items = "".join(li(m) for m in sorted(ms, key=lambda m: heat_rank(draw_watts(m), n0)))
    form = ('<form class="solobox" id="heat-form" hidden><label for="heat-a">Room size</label>'
            f'<span class="sin"><input id="heat-a" type="number" inputmode="decimal" min="1" step="any" value="{sq0}">'
            '<select id="heat-u" aria-label="Unit"><option value="sqft" selected>sq ft</option><option value="m2">m²</option></select></span>'
            '<label for="heat-i">How well does the room hold heat?</label><select id="heat-i">'
            '<option value="good">Well (newer home, good windows)</option><option value="average" selected>Average</option>'
            '<option value="poor">Poorly (drafty, old windows, basement)</option></select></form>')
    faq = [("How much heat does a room need?",
            "A common rule of thumb for electric heat is about 10 watts per square foot for an average room with an 8-foot ceiling. "
            "Use less for a well-sealed room and more for a drafty one. It's a starting point, not an exact number."),
           ("Does a miner heat as well as a space heater?",
            "Yes, watt for watt. Nearly all the electricity a miner uses comes out as heat, like an electric space heater."),
           ("What if the miner gives more heat than my room needs?",
            "Most heater miners have lower power modes or a thermostat, so they can run cooler. At full power a big one will overheat a small room."),
           ("What does 1,500 W mean for my outlet?",
            "A US 15 A, 120 V circuit should carry about 1,440 W continuously. Put big units on their own circuit and follow the maker's guidance.")]
    body = f"""<article>
<header class="hero"><h1>Room heat calculator</h1>
<p class="lede">Type your room size. See how much heat it needs and which miners can warm it while they mine.</p>
{form}</header>
<section class="earnbox" aria-labelledby="h-need"><h2 id="h-need">Your room needs about <span data-heat="w">{n0:,.0f} W</span></h2>
<p class="netline">That's about <span data-heat="btu">{btu(n0):,.0f} BTU/h</span> of heat to keep it warm on a cold day.</p>
<p class="hint">Rule of thumb: about 10 W per sq ft for an average room with an 8 ft ceiling (7 W if it holds heat well, 13 W if it's drafty). An estimate, not a heating survey.</p></section>
<section aria-labelledby="h-fit"><h2 id="h-fit">Miners that fit</h2>
<ul class="heatlist" id="heat-list">{items}</ul>
<p id="heat-none" hidden>None of the miners we track give off enough heat for a room this big. Try a smaller room, or use a miner as a top-up next to your normal heat.</p>
<p class="hint">Heat = stated full-power watts × 3.412. Prices are before shipping and tax. <a href="/heater-miners/">All heater miners →</a> · <a href="/guides/solar-bitcoin-mining/">Can solar power a Bitcoin miner?</a> · <a href="/best/heating-a-room/">Safe bedroom heater miners</a></p>
{how_we_calculate("cost")}</section>
<section aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>{"".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)}
<p><a href="/guides/how-heater-miners-work/">How heater miners work</a> · <a href="/best/heating-a-room/">Best for heating a room</a> · <a href="/guides/is-home-mining-worth-it/">Is home mining worth it?</a></p></section>
</article>"""
    app = {"@context": "https://schema.org", "@type": "WebApplication", "name": "Room heat calculator for Bitcoin heater miners", "url": BASE + path,
           "applicationCategory": "UtilitiesApplication", "operatingSystem": "Any", "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "description": desc}
    layout(path, title, desc, body, crumbs=trail, jsonld=[app, faq_ld(faq)], scripts='<script src="/heat.js" defer></script>\n')

# ---------------------------------------------------------------------------------------------
# Should I mine? (/calculator/). Client math lives in site/mine.js (tests/test_mining_calc.py).
# ---------------------------------------------------------------------------------------------
HOSTED_MINERS = [
    dict(id="s21-pro", name="Antminer S21 Pro", ths=234, watts=3510, price=3300, hosted=True, solo=False,
         url="https://projecthash.net/miners/bitmain-antminer-s21-pro-234th/"),
    dict(id="s21-xp", name="Antminer S21 XP", ths=270, watts=3645, price=4500, hosted=True, solo=False,
         url="https://projecthash.net/miners/bitmain-antminer-s21-xp-270th/"),
]


def mining_presets():
    """Tracked home miners with a stated hashrate and wattage, plus the hosted Antminers."""
    rows = []
    for mid in LIVE_TRACKED:
        th, watts = model_hashrate_ths(mid), MODELS[mid].get("watts")
        if not th or not watts:
            continue
        price = show_price(mid)
        rows.append(dict(id=mid, name=SHORT[mid], ths=th, watts=watts, price=price, hosted=False,
                         solo=not is_home(mid), href=""))
    for h in HOSTED_MINERS:
        href = with_aff(h["url"], aff_param("projecthash"))
        rows.append(dict(id=h["id"], name=h["name"], ths=h["ths"], watts=h["watts"], price=h["price"],
                         hosted=True, solo=False, href=href))
    return rows


def build_mining_calc():
    path = "/calculator/"
    presets = mining_presets()
    if not presets or not NET:
        return
    style = MINE_STYLE
    trail = [("Home", "/"), ("Guides", "/guides/"), ("Should I mine?", path)]
    title = "Should I mine? Bitcoin mining profit calculator | Bitaxe Radar"
    desc = "Pick a miner, enter your electricity price, and see daily and monthly revenue, power cost, net profit, payback, and Bitaxe solo odds."
    options = []
    home = [p for p in presets if not p["hosted"]]
    hosted = [p for p in presets if p["hosted"]]
    options.append('<optgroup label="Home miners we track">')
    for p in home:
        sel = " selected" if p["id"] == "bitaxe-gamma" else ""
        options.append(f'<option value="{esc(p["id"])}"{sel}>{esc(p["name"])} · {p["ths"]:g} TH/s · {p["watts"]:g} W</option>')
    options.append("</optgroup><optgroup label=\"Hosted Antminers\">")
    for p in hosted:
        options.append(f'<option value="{esc(p["id"])}">{esc(p["name"])} · {p["ths"]:g} TH/s · {p["watts"]:g} W</option>')
    options.append("</optgroup>")
    host_href = with_aff(HOSTED_MINERS[0]["url"], aff_param("projecthash"))
    host_aff = is_affiliate_link("projecthash", HOSTED_MINERS[0]["url"])
    cfg = {
        "network_hashrate_hs": NET["network_hashrate_hs"],
        "subsidy_btc": NET.get("subsidy_btc") or 3.125,
        "avg_fees_btc": NET.get("avg_fees_btc") or 0,
        "btc_usd": NET["btc_usd"],
        "fetched_at": NET.get("fetched_at"),
        "miners": presets,
    }
    form = f"""<form class="mine-form" id="mine-form" hidden>
<label for="mine-miner">Miner</label>
<select id="mine-miner">{"".join(options)}</select>
<label for="mine-kwh">Electricity price ($/kWh)</label>
<input id="mine-kwh" type="number" inputmode="decimal" min="0" max="2" step="0.01" value="0.15">
<label for="mine-btc">BTC price (USD, optional)</label>
<input id="mine-btc" type="number" inputmode="decimal" min="0" step="1" placeholder="Live price">
<label for="mine-price">Machine price (USD)</label>
<input id="mine-price" type="number" inputmode="decimal" min="0" step="1">
<label class="mine-toggle"><input id="mine-double" type="checkbox"> What if BTC doubles?</label>
</form>"""
    results = """<section class="mine-results" aria-labelledby="h-mine-out">
<h2 id="h-mine-out">Estimate</h2>
<p class="mine-verdict" data-mine="verdict">Pick a miner to see the estimate.</p>
<dl class="mine-grid">
<div><dt>Revenue / day</dt><dd data-mine="rev-day">–</dd></div>
<div><dt>Revenue / month</dt><dd data-mine="rev-month">–</dd></div>
<div><dt>Power cost / day</dt><dd data-mine="power-day">–</dd></div>
<div><dt>Power cost / month</dt><dd data-mine="power-month">–</dd></div>
<div><dt>Net / day</dt><dd data-mine="net-day">–</dd></div>
<div><dt>Net / month</dt><dd data-mine="net-month">–</dd></div>
<div><dt>Payback</dt><dd data-mine="payback">–</dd></div>
<div id="mine-solo"><dt>Solo block wait</dt><dd data-mine="solo">–</dd></div>
</dl>
<p class="hint" id="mine-status">Network figures load from mempool.space. If that fails, the calculator uses the snapshot saved when the site was built.</p>
<p class="hint">Hashprice <span data-mine="hashprice">–</span> · BTC <span data-mine="btc">–</span>. Revenue is hashrate × hashprice, before pool fees. A month is 365/12 days. Payback is machine price divided by monthly net, and only shows when the miner earns more than its power costs.</p>
</section>"""
    host = f"""<aside class="mine-host" id="mine-host" hidden>
<p><b>Host this Antminer.</b> Project Hash can rack it in Texas. The $0.08 default is a round hosted power price; their published rate starts near $0.078/kWh plus a small monthly fee on small contracts.</p>
<p><a class="btn" href="{esc(host_href)}" target="_blank" rel="sponsored nofollow noopener"{click_attrs("projecthash", url=HOSTED_MINERS[0]["url"])}>Host at Project Hash{aff_mark(host_aff)}</a></p>
{AFF_NOTE if host_aff else ""}
</aside>"""
    body = f"""<article class="mine-page" data-mine-style="{style}">
<header class="hero"><h1>Should I mine?</h1>
<p class="lede">See whether a miner earns more than its electricity costs. Home miners start at $0.15/kWh. Hosted Antminers start at $0.08/kWh.</p>
{form}</header>
{results}
{host}
<section aria-labelledby="h-mine-notes"><h2 id="h-mine-notes">Read this before you buy</h2>
<p>The next Bitcoin halving, expected in 2028, cuts the block subsidy from 3.125 BTC to 1.5625 BTC. Mining rewards roughly halve unless the coin price or fees rise to make up the difference. Difficulty also moves, so today's hashprice will not stay put.</p>
<p>A Bitaxe is a solo lottery ticket. The wait shown is the average time to find one block at today's network hashrate. It can happen tomorrow or not for a very long time. Pool mining pays small amounts instead of one block.</p>
<p class="hint">Not financial advice. These figures are estimates from public network data and the specs on this site. Check the shop price, your power bill, and the miner's real hashrate before you spend money.</p>
<p><a href="/guides/is-home-mining-worth-it/">Is home mining worth it?</a> · <a href="/solo-odds/">Solo odds calculator</a> · <a href="/price-per-th/">Price per TH/s</a></p>
</section>
</article>"""
    scripts = (f'<script>window.RADAR_MINE={json.dumps(cfg, separators=(",", ":"))};</script>\n'
               '<script src="/mine.js" defer></script>\n')
    app = {"@context": "https://schema.org", "@type": "WebApplication", "name": "Should I mine? Bitcoin mining profit calculator",
           "url": BASE + path, "applicationCategory": "FinanceApplication", "operatingSystem": "Any",
           "offers": {"@type": "Offer", "price": "0", "priceCurrency": "USD"}, "description": desc}
    layout(path, title, desc, body, crumbs=trail, jsonld=[app], scripts=scripts)
# ---------------------------------------------------------------------------------------------
# $/TH leaderboard (/price-per-th/): best value per stated TH/s, plus "is this a good price now?" from our own price log
# ---------------------------------------------------------------------------------------------
def model_price_low(mid):
    """Lowest in-stock USD price we have logged for this model at any tracked shop, and when tracking started.
    Non-USD points use today's conversion rate (same as the offer's current estimate)."""
    lo, lo_t, first = None, None, None
    for o in STATS[mid]["offers"]:
        rate = (usd(o) / o["price"]) if usd(o) and o["price"] else None
        if not rate:
            continue
        for pt in hist_pts(o["id"]):
            first = pt["t"] if first is None or pt["t"] < first else first
            if pt.get("in_stock") and pt.get("price"):
                v = pt["price"] * rate
                if lo is None or v < lo - 0.005:
                    lo, lo_t = v, pt["t"]
    return lo, lo_t, first


def logged_in_stock_low(mid, since=None):
    """(usd, iso_time, seller) for the lowest in-stock price we logged, or None. Never invents a point."""
    best = None
    for o in STATS[mid]["offers"]:
        rate = (usd(o) / o["price"]) if usd(o) and o["price"] else None
        if not rate:
            continue
        for pt in hist_pts(o["id"]):
            if since is not None and parse_t(pt["t"]) < since:
                continue
            if pt.get("in_stock") and pt.get("price"):
                v = pt["price"] * rate
                if best is None or v < best[0] - 0.005:
                    best = (v, pt["t"], o["seller"])
    return best


def model_typical_usd(mid, days=14):
    """Median of daily cheapest in-stock USD prices over the previous `days` days. None if history is thin."""
    by_day = {}
    cutoff = GEN - timedelta(days=days)
    today = GEN.date()
    for o in STATS[mid]["offers"]:
        rate = (usd(o) / o["price"]) if usd(o) and o["price"] else None
        if not rate:
            continue
        for pt in hist_pts(o["id"]):
            t = parse_t(pt["t"])
            if t < cutoff or t.date() == today:
                continue
            if pt.get("in_stock") and pt.get("price"):
                day = t.date()
                v = pt["price"] * rate
                if day not in by_day or v < by_day[day]:
                    by_day[day] = v
    if len(by_day) < 2:
        return None
    vals = sorted(by_day.values())
    n = len(vals)
    return vals[n // 2] if n % 2 else (vals[n // 2 - 1] + vals[n // 2]) / 2


def cheapest_in_stock_bar(mid, st, best):
    """Highlight the cheapest in-stock offer at the top of the compare table."""
    alert = '<a class="btn ghost sm" href="#alerts">Set price alert</a>'
    if best:
        eu = best["currency"] != "USD"
        price = ("≈ " if eu else "") + money(usd(best))
        buy = offer_link(best, "Buy ↗", cls="btn")
        return (f'<div class="cheap-bar"><div class="cheap-copy"><small>Cheapest in stock</small>'
                f'<p><b>{price}</b> at {esc(sname(best["seller"]))}</p></div>'
                f'<div class="cheap-actions">{buy}{alert}</div></div>')
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    if pre:
        o = min(pre, key=usd)
        return (f'<div class="cheap-bar soldout"><div class="cheap-copy"><small>{esc(STATUS[o["stock_status"]])} only</small>'
                f'<p><b>{money(usd(o))}</b> at {esc(sname(o["seller"]))}</p></div>'
                f'<div class="cheap-actions">{offer_link(o, "Buy ↗", cls="btn")}{alert}</div></div>')
    low = st["low_any"]
    listed = f' Lowest listed: {money(usd(low))} at {esc(sname(low["seller"]))}.' if low else ""
    return (f'<div class="cheap-bar soldout"><div class="cheap-copy"><small>Sold out right now</small>'
            f'<p>None of the shops we check have it in stock.{listed}</p></div>'
            f'<div class="cheap-actions">{alert}</div></div>')


def historical_lows_box(mid):
    """All-time / 30-day / current lows from logged history only."""
    def cell(label, rec):
        if not rec:
            return f'<div class="hlow"><small>{esc(label)}</small><b>No in-stock low logged</b></div>'
        price, t, seller = rec
        return (f'<div class="hlow"><small>{esc(label)}</small><b>{money(price)}</b>'
                f'<span>at {esc(sname(seller))} · {esc(fmt_day(t))}</span></div>')
    all_time = logged_in_stock_low(mid)
    d30 = logged_in_stock_low(mid, since=GEN - timedelta(days=30))
    best = STATS[mid]["best"]
    current = (usd(best), STATS[mid]["checked"], best["seller"]) if best and usd(best) is not None else None
    return ('<aside class="hist-lows" aria-labelledby="h-lows"><h2 id="h-lows">Historical lows</h2>'
            + cell("All-time low we've logged", all_time)
            + cell("30-day low", d30)
            + cell("Current lowest", current)
            + '<p class="hint">From prices we logged at the shops we check. Nothing here is estimated.</p></aside>')


def price_check(mid):
    """(css class, short verdict) comparing today's cheapest in-stock price with the lowest we've logged."""
    b = STATS[mid]["best"]
    if not b:
        return "", "Not in stock"
    cur = usd(b)
    lo, lo_t, first = model_price_low(mid)
    if lo is None or first is None:
        return "", "New, no history yet"
    days = (GEN - parse_t(first)).days
    if days < 2:
        return "", f"Tracking since {fmt_day(first)}"
    if cur <= lo + 0.01:
        return "pc-low", f"Lowest since {fmt_day(first)}"
    pct = (cur / lo - 1) * 100
    if pct <= 5:
        return "pc-near", f"Within {max(pct, 1):.0f}% of our low ({money(lo)})"
    return "pc-high", f"{pct:.0f}% above our low of {money(lo)} ({fmt_day(lo_t)})"


def new_lows_box():
    """'New lows this week' on /price-per-th/: miners whose cheapest in-stock price fell below every in-stock price we logged before, and still is."""
    lows = newlows.new_lows(MODELS, OFFERS, history, GEN, days=7, live=LIVE_TRACKED)
    if not lows:
        return ('<section aria-labelledby="h-lows" class="newlows"><h2 id="h-lows">New lows this week</h2>'
                '<p>No miner hit a new low price in the last 7 days. We check every 6 hours.</p></section>')
    items = []
    for d in lows:
        c = d["current"]
        how = "Price dropped" if d["kind"] == "drop" else "Back in stock"
        items.append(f'<li><a href="/models/{d["model"]}/"><b>{esc(SHORT[d["model"]])}</b></a> {"≈ " if c["currency"] != "USD" else ""}<b>{money(usd(c))}</b> at {esc(sname(c["seller"]))}. '
                     f'{how} {esc(fmt_day(d["t"]))}, {money(d["old_low"] - usd(c))} under our previous low of {money(d["old_low"])}. {offer_link(c, "View ↗", cls="lnk")}</li>')
    return (f'<section aria-labelledby="h-lows" class="newlows"><h2 id="h-lows">New lows this week</h2><ul>{"".join(items)}</ul>'
            '<p class="hint">Compared with the lowest in-stock price we have logged for that miner at any shop we track. Shown only while the price is still that low.</p></section>')


PTH_GROUPS = [("bitaxe", "Bitaxe and open-source miners", "Small boards and desk miners, mostly bought as a solo lottery ticket."),
              ("home", "Home, heater and bigger miners", "Finished boxes, heaters and 10 TH/s+ home miners.")]


def build_price_per_th():
    path = "/price-per-th/"
    trail = [("Home", "/"), ("Deals", "/deals/"), ("Price per TH/s", path)]
    groups = {"bitaxe": [m for m in BITAXE_TRACKED if m in LIVE_TRACKED], "home": [m for m in HOME_TRACKED if m in LIVE_TRACKED]}
    ranked_all, sections = [], []
    for key, h2, sub in PTH_GROUPS:
        ms = sorted([m for m in groups[key] if STATS[m]["per_th"]], key=lambda m: STATS[m]["per_th"])
        if not ms:
            continue
        ranked_all += ms
        rows = []
        for i, mid in enumerate(ms, 1):
            st, b = STATS[mid], STATS[mid]["best"]
            cls, verdict = price_check(mid)
            rows.append(f'<tr><td class="num">{i}</td><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a><br><small>≈{MODELS[mid]["hashrate_ths"]:g} TH/s · ≈{MODELS[mid]["watts"]:,g} W</small></td>'
                        f'<td class="num"><b>{money(st["per_th"])}</b></td><td class="num">{"≈ " if b["currency"] != "USD" else ""}{money(usd(b))}<br><small>{esc(sname(b["seller"]))}</small></td>'
                        f'<td class="num">≈{jth(mid):.1f}</td><td><span class="pc {cls}">{esc(verdict)}</span></td><td>{offer_link(b, "View ↗")}</td></tr>')
        sections.append(f'<section aria-labelledby="h-{key}"><h2 id="h-{key}">{esc(h2)}</h2><p class="hint">{esc(sub)}</p>'
                        '<div class="tablewrap"><table><thead><tr><th class="num">#</th><th>Miner</th><th class="num">$ per TH/s</th><th class="num">Cheapest in stock</th>'
                        f'<th class="num">J/TH</th><th>Price check</th><th>Buy</th></tr></thead><tbody>{"".join(rows)}</tbody></table></div></section>')
    pre = sorted([m for m in LIVE_TRACKED if not STATS[m]["best"] and show_price(m) is not None], key=lambda m: show_price(m) / MODELS[m]["hashrate_ths"])
    pre_rows = "".join(f'<tr><td><a href="/models/{m}/">{esc(SHORT[m])}</a></td><td class="num">{money(show_price(m) / MODELS[m]["hashrate_ths"])}</td>'
                       f'<td class="num">{money(show_price(m))}</td><td class="num">≈{jth(m):.1f}</td><td>{badge(STATS[m]["low_any"]["stock_status"])}</td></tr>' for m in pre)
    pre_html = (f'<section aria-labelledby="h-pre"><h2 id="h-pre">Pre-order and sold out</h2><p class="hint">Not in stock, so not ranked. The price per TH/s uses the lowest listed price.</p>'
                '<div class="tablewrap"><table><thead><tr><th>Miner</th><th class="num">$ per TH/s</th><th class="num">Lowest listed</th><th class="num">J/TH</th><th>Status</th></tr></thead>'
                f'<tbody>{pre_rows}</tbody></table></div></section>') if pre else ""
    top = {k: next((m for m in ranked_all if m in groups[k]), None) for k in groups}
    first_t = min((p["t"] for pts in history.values() for p in pts), default=latest["generated_at"])
    lead = " ".join(f"Best value {lbl}: <strong>{esc(SHORT[m])}</strong> at {money(STATS[m]['per_th'])} per TH/s." for k, lbl in (("bitaxe", "small miner"), ("home", "home miner")) if (m := top.get(k)))
    faq = [("What does price per TH/s mean?",
            "The price you pay for each terahash per second of mining power: today's cheapest in-stock price divided by the hashrate the maker states. Lower means more hashrate for your money."),
           ("Is the cheapest price per TH/s always the best buy?",
            "Not always. J/TH (power per terahash) decides your electricity bill, which over a year can cost more than the miner. Noise, heat and size matter too. A cheap-per-TH miner that is loud or power hungry may not suit a bedroom."),
           ("How do you know if a price is good right now?",
            f"We log every tracked listing's price and stock about every 6 hours since {fmt_day(first_t)}. Price check compares today's cheapest in-stock price with the lowest in-stock price we have logged for that miner at any tracked shop. Our history is short, so it can't say whether a price is low for the year."),
           ("Do you include shipping and tax?",
            "No. Prices are before shipping, tax and import fees. Euro and Canadian-dollar prices are converted to US dollars as an estimate.")]
    body = f"""<article>
<header class="hero"><h1>Price per TH/s leaderboard</h1>
{deal_pills(path)}
<p class="lede">Which miners give you the most hashrate per dollar today, and whether today's price is a good one.</p>
<p>{lead}</p>
<p class="meta">Checked {tag_time(latest['generated_at'])} · updated every 6 hours · hashrate is the maker's stated figure</p></header>
{aff_note_for([STATS[m]["best"] for m in LIVE_TRACKED if STATS[m]["best"]])}
{new_lows_box()}
{"".join(sections)}
{pre_html}
<section aria-labelledby="h-faq"><h2 id="h-faq">Questions</h2>{"".join(f"<details><summary>{esc(q)}</summary><p>{esc(a)}</p></details>" for q, a in faq)}</section>
<section><h2>Related</h2><p><a href="/deals/">Best deals</a> · <a href="/in-stock/">In stock now</a> · <a href="/find-my-miner/">Find my miner</a> · <a href="/guides/is-home-mining-worth-it/">Is home mining worth it?</a> · <a href="/alerts/">Price alerts</a></p></section>
</article>"""
    title = f"Bitcoin miner price per TH/s: best value home miners ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = "Home Bitcoin miners ranked by price per TH/s at today's cheapest in-stock price, with J/TH and a price check against our own price log."
    items = [(SHORT[m], f"/models/{m}/") for m in ranked_all]
    layout(path, title, desc, body, crumbs=trail, jsonld=[itemlist("Bitcoin miners ranked by price per TH/s", items), faq_ld(faq)])



def build_method():
    path = "/how-we-track/"
    trail = [("Home", "/"), ("About & how we track", path)]
    src_rows = "".join(f'<tr><td>{seller_a(sid)}</td><td>{esc(SELLERS[sid]["currency"])}</td><td>{esc(SELLER_COPY.get(sid, {}).get("region", ""))}</td></tr>' for sid in COUNTED_SELLERS)
    paused = [sid for sid in SELLERS if sid not in COUNTED_SELLERS]
    paused_note = (f'<p class="hint">{N_SHOPS} shops had listings at the last check. Also checked, but with nothing listed right now: '
                   + ", ".join(esc(sname(sid)) for sid in paused) + ". They come back automatically when they list a miner again.</p>") if paused else ""
    title = "How Bitaxe Radar tracks prices and stock (methodology) | Bitaxe Radar"
    desc = "How Bitaxe Radar collects Bitaxe and NerdQaxe prices and stock: sources, schedule, currency conversion, history, which sellers we list and affiliate income."
    body = f"""<article>
<header class="hero"><h1>About Bitaxe Radar</h1>
<p class="lede">We check the shops that sell Bitaxe-style miners and heater and home miners every 6 hours, and show you who has each one in stock and for how much.</p></header>
<section><h2>Where the prices come from</h2>
<p>Straight from each shop's own product pages. We show the price and stock status the shop itself reports, and link you to that page so you can check it. Last check: {tag_time(latest['generated_at'])}.</p>
<div class="tablewrap"><table><thead><tr><th>Shop</th><th>Currency</th><th>Pricing</th></tr></thead><tbody>{src_rows}</tbody></table></div>{paused_note}</section>
<section><h2>What a price means</h2><ul>
<li>The shop's listed price for the bundle shown, <strong>before</strong> shipping, import duties and (unless noted) tax.</li>
<li>Euro and Canadian-dollar prices are converted to US dollars at the ECB reference rates (€1 = ${esc(FX.get('EUR_USD', 'n/a'))}, CA$1 = ${esc(FX.get('CAD_USD', 'n/a'))} on {esc(FX.get('date', ''))}), so treat them as estimates.</li>
<li>Bundles differ (power supply, stand, fan, revision). We note what's included when the shop says so.</li>
<li>Hashrate and power are the shop's stated figures, not our own measurements.</li></ul></section>
<section><h2>What "in stock" means</h2><p>Only listings the shop says are available now. Pre-orders and backorders are labelled separately because they ship later. Stock can change within minutes, so always confirm on the shop's page.</p></section>
<section><h2>Price history</h2><p>We log a point whenever a price or stock status changes, and about once a day otherwise. Charts start when we started tracking; nothing is filled in after the fact.</p></section>
<section><h2>Which shops we list</h2><p>Shops with real stock, consistent prices and normal payment methods. We leave out shops we can't vet, like ones with prices far below everyone else or wire/crypto-only payment.</p></section>
<section><h2>How Bitaxe Radar earns money</h2>
<p>Some shop links are affiliate links: if you buy through one, we may earn a commission at no extra cost to you. They're marked with * and never change prices, rankings or sort order. Any sponsored placement is clearly labelled (see <a href="/advertise/">advertise</a>).</p>
<p>We don't publish ratings or reviews, because we haven't tested the hardware, and nothing here is financial advice. Solo mining with a small miner is a lottery: once you count electricity, you should expect to lose money.</p></section>
<section><h2>What we count when you visit</h2>
<p>Cloudflare Web Analytics counts page views. It does not use cookies.</p>
<p>When you click a shop link, we add one to a daily total so we can see whether people reach the shops. The total stores the shop, the miner when we know it, the page you clicked from, whether the link was an affiliate link, and the date. We do not use cookies for this, and we do not store IP addresses, browser details, or anything that identifies you. Shop links still work if JavaScript is off; those clicks are simply not counted.</p></section>
<section><h2>How we check the AI chat</h2>
<p>Ask Bitaxe Radar is tested with automatic quizzes. Code grades every answer against today's prices and the price-history database. <a href="/evals/">See the scores over time, and which questions failed</a>.</p></section>
<section><h2>Spotted a mistake?</h2><p>Write to <a href="mailto:{CONTACT}">{CONTACT}</a>. Shops can ask us to correct a listing the same way.</p></section>
</article>"""
    ld = {"@context": "https://schema.org", "@type": "AboutPage", "name": "How Bitaxe Radar tracks prices and stock", "url": BASE + path, "dateModified": METHODOLOGY_UPDATED}
    layout(path, title, desc, body, crumbs=trail, jsonld=[ld], lastmod=METHODOLOGY_UPDATED)


def build_advertise():
    path = "/advertise/"
    trail = [("Home", "/"), ("Advertise", path)]
    n_models = N_MODELS
    mail = f"mailto:{CONTACT}?subject=" + "Sponsor%20spot%20on%20Bitaxe%20Radar"
    title = "Advertise on Bitaxe Radar: sponsor spots for Bitaxe sellers | Bitaxe Radar"
    desc = "Sponsor spots on Bitaxe Radar from $49/month. Featured shop placement on miner pages, always labelled, never affecting rankings."
    body = f"""<article>
<header class="hero"><h1>Advertise on Bitaxe Radar</h1>
<p class="lede">People come to Bitaxe Radar when they're deciding where to buy a miner. That's the moment you want your shop in front of them.</p>
<p><a class="btn" href="{esc(mail)}">Email {CONTACT}</a></p></header>
<section><h2>What is available</h2><ul>
<li><strong>Featured shop spot</strong> on our {n_models} miner pages, right under the price table, labelled "Sponsor". Introductory launch price: <strong>$49/month</strong>.</li>
<li><strong>Accessory spot</strong> for stands, cases, heatsinks, fans and power supplies.</li>
<li><strong>Get listed in the tracker</strong>: if you sell Bitaxe-class miners and we don't track you yet, write to us. Being listed in the price table is free and never paid for.</li></ul></section>
<section><h2>The rules</h2><ul>
<li>Every sponsored placement is clearly labelled "Sponsor" and uses rel="sponsored" links.</li>
<li>Sponsors never change price rankings, sort order or stock data. The cheapest in-stock listing is always shown first.</li>
<li>We only take sponsors we would be comfortable sending readers to (real stock, consistent prices, normal payment methods).</li></ul></section>
<section><h2>Stats and pricing</h2>
<p>Introductory launch price: <strong>$49/month</strong> for a featured shop sponsor spot across the miner pages. The placement is clearly labelled "Sponsor", uses <code>rel="sponsored"</code> links, and never affects price rankings, sort order or stock data.</p>
<p>Write to us for current traffic stats. Early sponsors lock in this launch rate.</p>
<p><a class="btn" href="{esc(mail)}">Email {CONTACT}</a></p></section>
</article>"""
    layout(path, title, desc, body, crumbs=trail, lastmod=METHODOLOGY_UPDATED)


def build_404():
    body = '<article><header class="hero"><h1>Page not found</h1><p class="lede">That page does not exist. Try the <a href="/">home page</a>, <a href="/in-stock/">what is in stock now</a> or <a href="/where-to-buy-bitaxe/">where to buy</a>.</p></header></article>'
    layout("/404.html", "Page not found | Bitaxe Radar", "This page does not exist on Bitaxe Radar.", body, noindex=True, index_in_sitemap=False)


# ---------------------------------------------------------------------------------------------
# HOME PAGE (template + pre-rendered summary)
# ---------------------------------------------------------------------------------------------
HOME_TIERS = [(0, 1.5), (1.5, 2), (2, 3), (3, 5), (5, 9), (9, 1e9)]   # TH/s size bands, one pick each
HOME_CARDS = 3      # the homepage shows this many: the best $/TH among the size-band picks (3 keeps the grid even)


def pick_price(mid):
    """Offer a home card shows: the cheapest US-dollar listing in stock, else the cheapest anywhere."""
    st = STATS[mid]
    return st["best_usd"] or st["best"]


def home_picks():
    """Best $/TH Bitaxe-class desk miner (no heaters or boxed home miners) per size band, then the HOME_CARDS best of those
    by $/TH, US shops first; never two with the same hashrate and watts. Shown smallest to biggest."""
    cands = [m for m in LIVE_TRACKED if m not in NOINDEX_MODELS and MODELS[m].get("category") != "home" and pick_price(m)]
    def key(m):
        o = pick_price(m)
        return (o["currency"] != "USD", usd(o) / MODELS[m]["hashrate_ths"], usd(o))
    seen, uniq = set(), []
    for m in sorted(cands, key=key):
        spec = (MODELS[m]["hashrate_ths"], MODELS[m]["watts"])
        if spec not in seen:
            seen.add(spec)
            uniq.append(m)
    picks = []
    for lo, hi in HOME_TIERS:
        tier = [m for m in uniq if lo <= MODELS[m]["hashrate_ths"] < hi]
        if tier:
            picks.append(min(tier, key=key))
    picks = sorted(picks, key=key)[:HOME_CARDS]
    return sorted(picks, key=lambda m: (pick_price(m)["currency"] != "USD", MODELS[m]["hashrate_ths"]))


def home_card(mid, best_value):
    st, m = STATS[mid], MODELS[mid]
    b = pick_price(mid)
    ribbon = '<span class="ribbon" title="Most hashrate per dollar">Best value</span>' if mid == best_value else ""
    if b:
        eu = b["currency"] != "USD"
        price = (f'{"≈ " if eu else ""}{money(usd(b))}' + ('<small>EU shop</small>' if eu else ""))
        where = f'at {esc(sname(b["seller"]))}' + (f' · in stock at {plural(len(st["in_stock"]), "shop")}' if len(st["in_stock"]) > 1 else "")
        status, cls = badge("in_stock"), "card"
    else:
        low = st["low_any"]
        price = "Sold out"
        where = f'Last listed {money(usd(low))}' if low else ""
        status, cls = '<span class="badge b-out_of_stock">Sold out</span>', "card soldout"
    return (f'<article class="{cls}">{ribbon}<div class="art{" photo" if mid in MODEL_IMG else ""}">{model_img(mid)}</div><div class="body">'
            f'<h3><a href="/models/{mid}/">{esc(SHORT[mid])}</a></h3>'
            f'<div class="spec">≈{m["hashrate_ths"]:g} TH/s · ≈{m["watts"]:g} W</div>'
            f'<div class="price">{price}</div><div class="where">{where}</div>{earn_line(mid)}'
            + (f'<div class="row">{status}</div>{buy_row(mid, b)}' if b and in_stock(b) else
               f'<div class="row">{status}<a class="btn sm" href="/models/{mid}/" aria-label="See {esc(SHORT[mid])} prices">See prices</a></div>')
            + "</div></article>")


# The homepage used to end with these questions. The Ask chat answers them now, so they live on /faq/ (with FAQPage
# schema) instead of making the homepage longer. The power-cost calculator moved with them (/faq/#cost).
HOME_FAQ = [
    ("What is a Bitaxe?", "A small, open-source Bitcoin miner about the size of a phone. It uses about as much power as a light bulb and runs quietly on a desk. NerdQaxe and Nerdaxe are similar boards from other makers."),
    ("Can a small miner make money?", 'Not reliably. It "solo mines": if it ever finds a block it wins the whole reward (about 3.125 BTC), but the odds are tiny and electricity costs money every year. Think of it as a lottery ticket and a fun gadget, not income. Nothing here is financial advice.'),
    ("How much does it cost to run?", "Enter your electricity rate from your power bill. Watts are the sellers' stated figures, running 24/7."),
    ("Which one should I buy?", "The Bitaxe Gamma is the usual first pick: cheap, quiet and efficient. Want more hashrate? Look at the GT 801 or NerdQaxe++, which use more power."),
    ("Where do your prices come from?", "Straight from each shop's own product pages, checked every 6 hours. Prices are before shipping and tax, and stock can change fast, so always confirm on the shop's page."),
    ("How does Bitaxe Radar make money?", "Some shop links are affiliate links: if you buy through one, the shop may pay us a small commission at no extra cost to you. It never changes which price we show first."),
]


def build_faq():
    path = "/faq/"
    extra = {
        "How much does it cost to run?": ('<div class="calc"><label>Your rate ($ per kWh) <input id="rate" type="number" min="0" step="0.01" value="0.15" inputmode="decimal"></label></div>'
                                          '<div class="tablewrap"><table id="costTable"><thead><tr><th>Miner</th><th class="num">Watts</th><th class="num">Per month</th><th class="num">Per year</th></tr></thead><tbody></tbody></table></div>'
                                          '<noscript><p class="hint">The calculator needs JavaScript. Each model page shows its yearly cost at three power prices.</p></noscript>'
                                          + how_we_calculate("cost")),
        "Which one should I buy?": "<p>Side by side:</p><ul class=\"links\">" + "".join(f'<li><a href="{compare_url(a, b)}">{esc(compare_label(a, b))}</a></li>' for a, b in BUILT_PAIRS) + "</ul>",
        "Where do your prices come from?": '<p><a href="/how-we-track/">More about how we track</a>.</p>',
    }
    items = "".join(
        f'<details{' id="cost"' if q.startswith("How much") else ""}{" open" if i == 0 else ""}><summary>{esc(q)}</summary><p>{esc(a)}</p>{extra.get(q, "")}</details>'
        for i, (q, a) in enumerate(HOME_FAQ))
    body = f"""<article><header class="hero"><h1>Questions</h1>
<p class="lede">Quick answers about home Bitcoin miners and this site. Got a different question? <a href="/ask/">Ask Bitaxe Radar</a>, it answers from today's prices and our guides.</p></header>
<section id="faq" aria-label="Frequently asked questions">{items}</section></article>"""
    layout(path, "Bitaxe Radar FAQ: what a Bitaxe is, running cost, which to buy | Bitaxe Radar",
           "What a Bitaxe is, whether a small miner makes money, what it costs to run (calculator), which to buy, and where our prices come from.",
           body, crumbs=[("Home", "/"), ("FAQ", path)], jsonld=[faq_ld(HOME_FAQ)],
           scripts='<script src="/data.js"></script>\n<script src="/app.js"></script>\n')


POPULAR_DEFAULT = [
    "bitaxe-gamma", "avalon-nano-3s", "nerdqaxe-pp", "hammer-bc04",
    "bitaxe-gamma-hex", "nerdoctaxe", "bitaxe-gamma-duo", "bitaxe-gt-801",
    "avalon-q", "nerdaxe-gamma", "avalon-mini-3", "heatbit-trio",
    "hammer-bc01", "bitaxe-touch", "nerdqx",
]


def shops_stocking(mid):
    return len({o["seller"] for o in STATS[mid]["in_stock"]})


def load_popularity(path=None):
    """Daily demand scores from data/popularity.json. Empty dict if missing or unreadable."""
    path = Path(path) if path else (ROOT / "data" / "popularity.json")
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict) or not isinstance(data.get("models"), dict):
        return {}
    return data


def carousel_available(mid):
    """Homepage carousel: in stock at a tracked shop, with a real USD from-price."""
    offer = pick_price(mid)
    return shops_stocking(mid) > 0 and offer is not None and usd(offer) is not None


def demand_score(mid, popularity=None):
    """Demand score from popularity.json, else stocking breadth + seller count."""
    popularity = load_popularity() if popularity is None else popularity
    rec = (popularity.get("models") or {}).get(mid) if popularity else None
    if isinstance(rec, dict) and rec.get("score") is not None:
        return rec["score"]
    return shops_stocking(mid) * 10 + STATS[mid]["sellers"] * 3


def popular_miners(limit=15, popularity=None):
    """In-stock live models ranked by demand score. POPULAR_DEFAULT is only a tie-breaker."""
    popularity = load_popularity() if popularity is None else popularity
    default_pos = {m: i for i, m in enumerate(POPULAR_DEFAULT)}
    cands = [m for m in LIVE_TRACKED if carousel_available(m)]
    cands.sort(key=lambda m: (-demand_score(m, popularity), default_pos.get(m, 10_000), SHORT[m].lower()))
    return cands[:limit]


def verified_discount_pct(mid, o):
    """Largest verified % off vs a seller was-price or the 14-day typical. None if neither applies."""
    deal = verified_deal(mid, o)
    return deal["pct"] if deal else None


def verified_deal(mid, o):
    """Verified % off and the real reference price behind it. None if neither list nor typical applies."""
    if not o or usd(o) is None:
        return None
    now = usd(o)
    cands = []
    if o.get("compare_at") and o["price"] and o["compare_at"] > o["price"]:
        pct = (1 - o["price"] / o["compare_at"]) * 100
        was = o["compare_at"] * (now / o["price"])
        cands.append({"pct": pct, "ref": was, "kind": "list"})
    typical = model_typical_usd(mid)
    if typical and now is not None and typical > 0:
        drop = (typical - now) / typical * 100
        if drop >= 3:
            cands.append({"pct": drop, "ref": typical, "kind": "typical"})
    return max(cands, key=lambda c: c["pct"]) if cands else None


def from_price_html(mid, o):
    """gg.deals-style From: price, plus a compact discount pill when a verified drop exists."""
    if not o or usd(o) is None:
        return '<div class="from-line"><span class="from-lbl">From:</span> <b class="from-price">Sold out</b></div>'
    eu = o["currency"] != "USD"
    price = f'{"≈ " if eu else ""}{money(usd(o))}'
    pct = verified_discount_pct(mid, o)
    pill = f'<span class="pct-pill">-{pct:.0f}%</span>' if pct else ""
    return (f'<div class="from-line"><span class="from-lbl">From:</span> '
            f'<b class="from-price">{price}</b>{pill}</div>')


def popular_card(mid, rank, deal_mid=None):
    b = pick_price(mid)
    return (f'<article class="card pop-card">'
            f'<div class="pop-art{" photo" if mid in MODEL_IMG else ""}">{model_img(mid, lazy=rank > 5)}'
            f'<span class="pop-rank">#{rank}</span></div>'
            f'<div class="pop-body"><h3><a href="/models/{mid}/">{esc(SHORT[mid])}</a></h3>'
            f'{from_price_html(mid, b)}</div></article>')


def deal_strip_html(rec):
    """Slim one-line deal of the day for the homepage. Full card stays on /deals/."""
    if not rec or not DOTD.is_real(rec):
        return ""
    mid = rec.get("miner_id")
    name = SHORT.get(mid, rec.get("miner_name") or "Miner")
    price = DOTD.money(rec["price_usd"])
    shop = rec.get("retailer_name") or ""
    drop = rec.get("drop_pct")
    drop_bit = f" · {drop:g}% under typical" if drop is not None else ""
    href = f"/models/{mid}/" if mid else "/deals/daily/"
    return (f'<section class="dotd dotd-slim" aria-label="Deal of the day">'
            f'<a href="{esc(href)}">Deal of the day: {esc(name)} {esc(price)} at {esc(shop)}{esc(drop_bit)} →</a>'
            f'</section>')


HOME_CAT_ICONS = {
    "solo": ('<svg viewBox="0 0 24 24" aria-hidden="true">'
             '<rect x="5.5" y="5.5" width="13" height="13" rx="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<rect x="9" y="9" width="6" height="6" rx="1" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<path d="M12 3.2v1.6M12 19.2v1.6M3.2 12h1.6M19.2 12h1.6" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
             '<path d="M17.6 3.6 18.3 5l1.5.2-1.1 1 .3 1.5-1.4-.8-1.4.8.3-1.5-1.1-1 1.5-.2z" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round"/>'
             "</svg>"),
    "pool": ('<svg viewBox="0 0 24 24" aria-hidden="true">'
             '<circle cx="12" cy="5.4" r="2.15" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<circle cx="5.6" cy="16.6" r="2.15" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<circle cx="18.4" cy="16.6" r="2.15" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<circle cx="12" cy="12.2" r="1.7" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<path d="M12 7.55v2.9M10.5 13.3 7.2 15.2M13.5 13.3l3.3 1.9M7.75 16.6h8.5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
             "</svg>"),
    "heat": ('<svg viewBox="0 0 24 24" aria-hidden="true">'
             '<rect x="4.2" y="10.2" width="15.6" height="9.2" rx="1.6" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<path d="M8 10.2v9.2M12 10.2v9.2M16 10.2v9.2" fill="none" stroke="currentColor" stroke-width="1.8"/>'
             '<path d="M8.2 7.4c.7-1.1.7-2.2 0-3.3M12 7.4c.7-1.1.7-2.2 0-3.3M15.8 7.4c.7-1.1.7-2.2 0-3.3" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/>'
             "</svg>"),
    "quiet": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v4h3l4 3V7L7 10H4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M16 9.5c.8.8.8 4.2 0 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M18.5 8c1.6 1.6 1.6 6.4 0 8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
}


def home_best_deals(limit=5):
    """Best in-stock deals: biggest verified % off, then best-value standouts if fewer than `limit`."""
    discounted, standouts = [], []
    for mid in LIVE_TRACKED:
        offer = pick_price(mid)
        if not offer or usd(offer) is None:
            continue
        now = usd(offer)
        th = MODELS[mid]["hashrate_ths"]
        deal = verified_deal(mid, offer)
        low, _, _ = model_price_low(mid)
        rec = dict(mid=mid, offer=offer, price=now, deal=deal, per_th=(now / th) if th else None,
                   at_low=(low is not None and now <= low + 0.02))
        (discounted if deal else standouts).append(rec)
    discounted.sort(key=lambda r: (-r["deal"]["pct"], r["price"], SHORT[r["mid"]]))
    picks = discounted[:limit]
    if len(picks) < limit:
        used = {r["mid"] for r in picks}
        rest = [r for r in standouts if r["mid"] not in used]
        rest.sort(key=lambda r: (r["per_th"] if r["per_th"] is not None else 1e9, r["price"]))
        for rec in rest:
            rec = dict(rec)
            if rec["at_low"]:
                rec["value_badge"] = "Lowest price"
            elif rec["per_th"] is not None:
                rec["value_badge"] = f"${rec['per_th']:.0f}/TH"
            else:
                rec["value_badge"] = "In stock"
            picks.append(rec)
            if len(picks) >= limit:
                break
    return picks


def home_best_deals_html(deals=None):
    """Style 1 glass deal cards for the homepage."""
    deals = home_best_deals() if deals is None else deals
    if not deals:
        return ""
    cards = []
    for rec in deals:
        mid, offer = rec["mid"], rec["offer"]
        was = f'<s class="deal-was">{money(rec["deal"]["ref"])}</s>' if rec.get("deal") else ""
        badge = (f'<span class="deal-off">-{rec["deal"]["pct"]:.0f}%</span>' if rec.get("deal")
                 else f'<span class="value-badge">{esc(rec.get("value_badge") or "In stock")}</span>')
        eu = offer.get("currency") != "USD"
        price = f'{"≈ " if eu else ""}{money(rec["price"])}'
        cards.append(
            f'<article class="deal-card">'
            f'<a class="deal-art" href="/models/{mid}/">{model_img(mid)}</a>'
            f'<div class="deal-body"><h3><a href="/models/{mid}/">{esc(SHORT[mid])}</a></h3>'
            f'<p class="deal-shop">{esc(sname(offer["seller"]))}</p>'
            f'<p class="deal-price">{was}<b class="deal-now">{price}</b>{badge}</p>'
            f'{offer_link(offer, "Buy", cls="btn sm deal-buy")}</div></article>'
        )
    return ('<section id="best-deals" class="best-deals" aria-labelledby="h-deals">'
            '<div class="pop-head"><div class="pop-title"><h2 id="h-deals">Best Deals</h2>'
            '<a class="see-all" href="/deals/">SEE ALL ▸</a></div></div>'
            f'<div class="deal-grid">{"".join(cards)}</div></section>')


def home_category_stats():
    """Live in-stock count and starting price for the four homepage category tiles."""
    def collect(pred):
        rows = []
        for mid in LIVE_TRACKED:
            if not pred(mid):
                continue
            offer = pick_price(mid)
            if offer and usd(offer) is not None:
                rows.append(usd(offer))
        return len(rows), (min(rows) if rows else None)

    quiet = lambda m: m in NOISE and UX.noise_class(NOISE[m][0]) in ("whisper", "quiet")
    return [
        ("solo", "Solo Miners", "/miners/?type=solo", "Open-source boards · USB or 120V", *collect(lambda m: m in SOLO_SET)),
        ("pool", "Pool Miners", "/miners/?type=pool", "App setup · higher hashrate", *collect(lambda m: m in POOL_SET)),
        ("heat", "Home Heaters", "/miners/?type=heat", "Heater mode · room-scale watts", *collect(lambda m: m in HEAT_SET)),
        ("quiet", "Quiet / Bedroom", "/miners/?noise=bedroom", "Stated 45 dB or quieter", *collect(quiet)),
    ]


def home_browse_category_html():
    tiles = []
    for key, title, href, specs, count, start in home_category_stats():
        price = f"From {money(start)}" if start is not None else "See prices"
        tiles.append(
            f'<a class="cat-tile cat-{key}" href="{esc(href)}">'
            f'<span class="cat-ico">{HOME_CAT_ICONS[key]}</span>'
            f'<span class="cat-tile-copy"><b>{esc(title)}</b>'
            f'<small>{esc(specs)}</small>'
            f'<span class="cat-meta">{count} in stock · {esc(price)}</span></span></a>'
        )
    return ('<section id="browse-category" class="browse-category feed-cats" aria-labelledby="h-cats">'
            '<div class="pop-head"><div class="pop-title"><h2 id="h-cats">Browse by Category</h2></div></div>'
            f'<div class="cat-tiles">{"".join(tiles)}</div></section>')


def build_home():
    tpl = (ROOT / "templates" / "home.html").read_text().replace("<!--N-SHOPS-->", str(N_SHOPS)).replace("<!--N-MODELS-->", str(N_MODELS))
    t = re.search(r"<title>(.*?)</title>", tpl, re.S).group(1)
    d = re.search(r'<meta name="description" content="(.*?)">', tpl, re.S).group(1)
    picks = popular_miners()
    items = [(SHORT[m], f"/models/{m}/") for m in picks]
    head = f"""<link rel="canonical" href="{BASE}/">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico" sizes="48x48">
<meta property="og:site_name" content="Bitaxe Radar"><meta property="og:type" content="website">
<meta property="og:title" content="{t}"><meta property="og:description" content="{d}">
<meta property="og:url" content="{BASE}/"><meta property="og:image" content="{BASE}/og-image.png">
<meta name="twitter:card" content="summary_large_image">
{jsonld_tag({"@context": "https://schema.org", "@graph": [
    {"@type": "Organization", "@id": BASE + "/#org", "name": "Bitaxe Radar", "url": BASE + "/", "email": CONTACT},
    {"@type": "WebSite", "@id": BASE + "/#site", "name": "Bitaxe Radar", "url": BASE + "/", "publisher": {"@id": BASE + "/#org"}}]})}
{jsonld_tag(itemlist("Popular home Bitcoin miners tracked by Bitaxe Radar", items))}"""
    deal_fresh = DOTD.is_fresh(DEAL, today_et().isoformat())
    deal_mid = DEAL.get("miner_id") if deal_fresh and DEAL else None
    dotd = deal_strip_html(DEAL) if deal_fresh else ""
    deals = home_best_deals()
    cards = f"""<section id="popular" class="popular" aria-labelledby="h-popular">
    <div class="pop-head">
      <div class="pop-title"><h2 id="h-popular">Most Popular Miners</h2><a class="see-all" href="/miners/">SEE ALL ▸</a></div>
      <div class="pop-nav" role="group" aria-label="Popular miners carousel">
        <button type="button" class="pop-btn" data-pop-prev aria-label="Previous popular miners">←</button>
        <button type="button" class="pop-btn" data-pop-next aria-label="Next popular miners">→</button>
      </div>
    </div>
    <div class="pop-viewport"><div class="pop-track" id="pop-track">{"".join(popular_card(m, i, deal_mid) for i, m in enumerate(picks, 1))}</div></div>
  </section>""" + home_best_deals_html(deals) + home_browse_category_html()
    if dotd:
        cards = dotd + cards
    out = (tpl.replace("<!--HEAD-->", head).replace("<!--HEADER-->", header_html())
           .replace("<!--CARDS-->", cards)
           .replace("<!--SIGNUP-->", signup_html("any").replace('<section id="alerts"', '<section id="alerts" class="signup-bottom"', 1))
           .replace("<!--FOOTER-->", footer_html())
           .replace('<script src="/app.js"></script>', '<script src="/app.js"></script>\n<script src="/popular.js" defer></script>\n' + SIGNUP_SCRIPTS + '\n' + SIGNUP_PROMPT_SCRIPT + '<script src="/motion.js" defer></script>')
           .replace("</body>", ask_widget_scripts() + CLICK_SCRIPT + FEEDBACK_SCRIPT + THEME_SCRIPT + ANALYTICS + "</body>"))
    assert "<!--" not in out, "unfilled placeholder in home template"
    (SITE / "index.html").write_text(out)
    PAGES.append(dict(path="/", lastmod=sitemap_lastmod.resolve(SITEMAP_STATE, "/", out, BUILD_DAY)))


# ---------------------------------------------------------------------------------------------
# sitemap, robots
# ---------------------------------------------------------------------------------------------
def write_sitemap():
    PAGES.sort(key=lambda p: (p["path"] != "/", p["path"]))
    urls = "".join(f"  <url><loc>{BASE}{p['path']}</loc><lastmod>{p['lastmod']}</lastmod></url>\n" for p in PAGES)
    (SITE / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + urls + "</urlset>\n")
    (SITE / "robots.txt").write_text(f"User-agent: *\nAllow: /\n\n# Plain-text site summary for AI assistants: {BASE}/llms.txt (full: {BASE}/llms-full.txt)\nSitemap: {BASE}/sitemap.xml\n")
    sitemap_lastmod.save_state(ROOT, SITEMAP_STATE, {p["path"] for p in PAGES})


# ---------------------------------------------------------------------------------------------
# NAVIGATION BUILD (docs/NAV_AUDIT.md): /miners/ with filters, /find-my-miner/ quiz, /alerts/,
# index pages for /models/ /sellers/ /best/ /guides/ /compare/, and /home-miners/ -> /miners/.
# ---------------------------------------------------------------------------------------------
CAT_CRUMB = {"solo": ("Solo miners", "/solo-miners/"), "pool": ("Pool miners", "/pool-miners/"), "heat": ("Heater miners", "/heater-miners/")}


def primary_cat(mid):
    if mid in HEAT_SET and mid not in SOLO_SET:
        return "heat"
    if mid in SOLO_SET:
        return "solo"
    if mid in POOL_SET:
        return "pool"
    return None


def model_trail(mid, short, path):
    c = primary_cat(mid)
    return [("Home", "/"), ("All miners", "/miners/")] + ([CAT_CRUMB[c]] if c else []) + [(short, path)]


def show_price(mid):
    """USD price a shopper would see on the card: cheapest in stock, else cheapest pre-order/backorder, else None."""
    st = STATS[mid]
    if st["best"]:
        return usd(st["best"])
    pre = [usd(o) for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    return min(pre) if pre else None


def card_data(mid):
    st, m = STATS[mid], MODELS[mid]
    types = " ".join(k for k, _, _, _, members, _ in CATS if mid in members)
    p = show_price(mid)
    stock = 2 if st["best"] else 1 if p is not None else 0
    noise = NOISE[mid][0] if mid in NOISE else ""
    ncls = UX.noise_class(noise if noise != "" else None)
    outlet = UX.outlet_kind(m)
    return (f' data-mid="{mid}" data-type="{types}" data-price="{"" if p is None else round(p, 2)}" data-w="{m["watts"]:g}" '
            f'data-hw="{m.get("heat_watts", m["watts"]):g}" data-th="{m["hashrate_ths"]:g}" data-stock="{stock}" data-db="{noise}" '
            f'data-jth="{jth(mid):.2f}" data-outlet="{outlet}" data-noise="{ncls}"')


def miners_sorted():
    return sorted(LIVE_TRACKED, key=card_sort_key)


FILTERS = [("type", "Type", [("", "All"), ("solo", "Solo"), ("pool", "Pool"), ("heat", "Heater")]),
           ("price", "Price", [("", "Any"), ("0-100", "Under $100"), ("100-300", "$100–300"), ("300-1000", "$300–1,000"), ("1000-", "$1,000+")]),
           ("power", "Power", [("", "Any"), ("0-100", "Under 100 W"), ("100-500", "100–500 W"), ("500-", "500 W+")]),
           ("outlet", "Which outlet do you have?", [("", "All"), ("120", "Standard 120V wall outlet"), ("240", "240V dedicated circuit")]),
           ("noise", "Noise level", [("", "Any"), ("whisper", "Whisper"), ("quiet", "Quiet"), ("bedroom", "Quiet / Bedroom"), ("loud", "Loud")])]

MINERS_JS = """<script>
(function(){
var f=document.getElementById('mf'),grid=document.getElementById('grid'),n=document.getElementById('mcount');if(!f||!grid)return;
f.hidden=false;[].forEach.call(document.querySelectorAll('.nojs'),function(e){e.hidden=true;});var cards=[].slice.call(grid.children),q=new URLSearchParams(location.search);
var table=document.getElementById('mtable'),rows=table?[].slice.call(table.querySelectorAll('tbody tr')):[];
['type','price','power','outlet','noise','sort'].forEach(function(k){var v=q.get(k);if(v===null)return;var el=f.querySelector('[name="'+k+'"][value="'+v+'"]')||(k==='sort'&&f.elements.sort);if(el){if(el.tagName==='SELECT')el.value=v;else el.checked=true;}});
if(q.get('stock')==='0')f.elements.stock.checked=false;
if(q.get('max')&&f.elements.max)f.elements.max.value=q.get('max');
var tg=document.getElementById('mftoggle');function openF(o){f.classList.toggle('fopen',o);tg.setAttribute('aria-expanded',o?'true':'false');}
tg.addEventListener('click',function(){openF(!f.classList.contains('fopen'));});
if(q.get('type')||q.get('price')||q.get('power')||q.get('outlet')||q.get('noise')||q.get('max')||location.hash==='#rate')openF(true);
function rng(v,x){if(!v)return true;if(x==='')return false;var p=v.split('-');x=+x;return x>=+p[0]&&(p[1]===''||x<+p[1]);}
function val(k){var el=f.querySelector('[name="'+k+'"]:checked');return el?el.value:'';}
function noiseOk(nz,cls){if(!nz)return true;if(nz==='bedroom')return cls==='whisper'||cls==='quiet';return cls===nz;}
function match(d,t,pr,pw,out,nz,mx,st){return (!t||d.type.split(' ').indexOf(t)>-1)&&rng(pr,d.price)&&rng(pw,d.w)&&(!out||d.outlet===out)&&noiseOk(nz,d.noise)&&(mx===''||(d.price!==''&&+d.price<=+mx))&&(!st||d.stock==='2');}
function cmp(so){return function(a,b){var A=a.dataset,B=b.dataset;
  if(so==='th')return (+B.th)-(+A.th);
  if(so==='quiet'){var da=A.db===''?1e9:+A.db,db=B.db===''?1e9:+B.db;return da-db||(+A.w)-(+B.w);}
  if(so==='jth')return (+A.jth)-(+B.jth);
  var pa=A.price===''?1e9:+A.price,pb=B.price===''?1e9:+B.price;return (B.stock-A.stock)||(pa-pb);};}
var VIEW_KEY='radar-miners-view';
var VIEWS={5:1,3:1,1:1,table:1};
function normView(v){if(v==='cards'||v==null||v==='')return '5';return VIEWS[v]?String(v):'5';}
function setView(v){v=normView(v);try{localStorage.setItem(VIEW_KEY,v);}catch(e){}
 document.body.classList.add('miners-page');
 document.body.classList.remove('miners-5','miners-3','miners-1','miners-table');
 document.body.classList.add(v==='table'?'miners-table':'miners-'+v);
 if(grid)grid.hidden=v==='table';if(table)table.hidden=v!=='table';
 [].forEach.call(document.querySelectorAll('[data-view]'),function(b){var on=b.getAttribute('data-view')===v;b.setAttribute('aria-pressed',on?'true':'false');b.classList.toggle('on',on);});}
function run(){var t=val('type'),pr=val('price'),pw=val('power'),out=val('outlet'),nz=val('noise'),mx=f.elements.max?f.elements.max.value:'',st=f.elements.stock.checked,so=f.elements.sort.value,shown=0;
 cards.forEach(function(c){var ok=match(c.dataset,t,pr,pw,out,nz,mx,st);c.hidden=!ok;if(ok)shown++;});
 rows.forEach(function(r){r.hidden=!match(r.dataset,t,pr,pw,out,nz,mx,st);});
 var s=cards.slice().sort(cmp(so));s.forEach(function(c){grid.appendChild(c);});
 if(table){var tb=table.querySelector('tbody');rows.slice().sort(cmp(so)).forEach(function(r){tb.appendChild(r);});}
 n.textContent='Showing '+shown+' of '+cards.length+' miners'+(st?', in stock only':'');
 var o=new URLSearchParams();if(t)o.set('type',t);if(pr)o.set('price',pr);if(pw)o.set('power',pw);if(out)o.set('outlet',out);if(nz)o.set('noise',nz);if(mx)o.set('max',mx);if(!st)o.set('stock','0');if(so!=='price')o.set('sort',so);
 history.replaceState(null,'',location.pathname+(o.toString()?'?'+o:''));}
f.addEventListener('change',run);f.addEventListener('input',run);f.addEventListener('submit',function(e){e.preventDefault();});
document.getElementById('mreset').addEventListener('click',function(){f.reset();run();});
[].forEach.call(document.querySelectorAll('[data-view]'),function(b){b.addEventListener('click',function(){setView(b.getAttribute('data-view'));});});
var saved='5';try{saved=localStorage.getItem(VIEW_KEY)||'5';}catch(e){}
if(q.get('view'))saved=q.get('view');
setView(saved);run();
})();
</script>"""


def miner_table_row(mid):
    st, m = STATS[mid], MODELS[mid]
    b = st["best"]
    pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
    offer = b or (min(pre, key=usd) if pre else None) or st["low_any"]
    if b:
        price = (("≈ " if b["currency"] != "USD" else "") + money(usd(b)))
    elif pre:
        o = min(pre, key=usd)
        price = (("≈ " if o["currency"] != "USD" else "") + money(usd(o)) + " · not in stock yet")
    else:
        price = "Sold out"
    ship = shipping_html(offer["seller"], offer) if offer else ""
    shop = offer_link(offer, cls="btn sm") if offer and (b or pre) else (f'<a href="/models/{mid}/">See prices</a>' if offer else "—")
    if mid in NOISE:
        db = NOISE[mid][0]
        noise = ("Silent" if db == 0 else f"{UX.noise_label(UX.noise_class(db))} · {db:g} dB")
    else:
        noise = "Noise not published"
    return (f'<tr{card_data(mid)}><td><a href="/models/{mid}/">{esc(SHORT[mid])}</a></td>'
            f'<td class="num">{m["hashrate_ths"]:g} TH/s</td><td class="num">{m["watts"]:g} W</td>'
            f'<td>{esc(UX.outlet_label(m))}</td><td>{esc(noise)}</td>'
            f'<td class="num price-cell">{price}{ship}</td><td class="buy-cell">{shop}</td></tr>')


def build_miners():
    path = "/miners/"
    ms = miners_sorted()
    offs = [o for m in ms for o in STATS[m]["offers"]]
    n_in = sum(1 for o in offs if in_stock(o))
    groups = "".join(f'<fieldset><legend>{esc(lab)}</legend><div class="opts">' + "".join(
        f'<label><input type="radio" name="{k}" value="{v}"{" checked" if v == "" else ""}><span>{esc(t)}</span></label>' for v, t in opts) + "</div></fieldset>"
        for k, lab, opts in FILTERS)
    form = f"""<form id="mf" class="filters" hidden aria-label="Filter miners">
<button type="button" class="ftoggle" id="mftoggle" aria-expanded="false" aria-controls="mfg">Filters: type, price, outlet, noise<span aria-hidden="true"></span></button>
<div class="fgroups" id="mfg">{groups}
<label class="maxprice">Max price <span class="rin">$<input type="number" name="max" inputmode="decimal" min="0" step="1" placeholder="Any" aria-label="Maximum price in US dollars"></span></label>
</div>
<div class="frow"><label class="tog"><input type="checkbox" name="stock" value="1" checked><span>In stock only</span></label>
<label class="sortby">Sort <select name="sort"><option value="price">Lowest price</option><option value="quiet">Quietest</option><option value="th">Highest hashrate</option><option value="jth">Best efficiency (J/TH)</option></select></label>
<button type="button" class="btn ghost sm" id="mreset">Reset</button></div>
<p class="meta" id="mcount" role="status" aria-live="polite"></p>
</form>"""
    view = ('<div class="viewtog" role="group" aria-label="Catalog view">'
            '<button type="button" data-view="5" aria-pressed="true" class="on">5</button>'
            '<button type="button" data-view="3" aria-pressed="false">3</button>'
            '<button type="button" data-view="1" aria-pressed="false">1 Detailed</button>'
            '<button type="button" data-view="table" aria-pressed="false">Table</button></div>')
    older = [m for m in TRACKED if m in NOINDEX_MODELS]
    older_html = ('<p class="older">Older models: ' + " · ".join(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' for m in older) + "</p>") if older else ""
    cards = "".join(miners_card(m) for m in ms)
    rows = "".join(miner_table_row(m) for m in ms)
    table = (f'<div class="tablewrap miners-tablewrap" id="mtable" hidden><table class="miners-tbl">'
             f'<thead><tr><th>Miner</th><th class="num">Hashrate</th><th class="num">Watts</th><th>Outlet</th><th>Noise</th>'
             f'<th class="num">Lowest price</th><th><span class="sr">Shop</span></th></tr></thead><tbody>{rows}</tbody></table></div>')
    body = f"""<article>
<header class="hero"><h1>All home Bitcoin miners</h1>
<p class="lede">Every miner we track, from small Bitaxe boards to room heaters. Not sure? <a href="/find-my-miner/">Find my miner</a>.</p>
<p class="meta">{len(ms)} miners · {n_in} of {len(offs)} listings in stock · checked {tag_time(latest['generated_at'])}</p>
<p class="mlinks"><a href="/compare/#pick">⇄ Compare any two miners</a><a href="/in-stock/">In stock, cheapest first →</a></p>
<div class="nojs">{browse_pills("/miners/")}</div>
{best_pills()}</header>
{form}
{view}
{rate_box(anchor=True, compact=True)}
<section aria-label="Miners"><div class="cards" id="grid">{cards}</div>{table}{older_html}</section>
<section class="guides-line"><p>By type: <a href="/solo-miners/">Solo miners</a> · <a href="/pool-miners/">Pool miners</a> · <a href="/heater-miners/">Heater miners</a></p>
<p>New to this? <a href="/glossary/">Beginner glossary</a> · <a href="/guides/solo-vs-pool-mining/">Solo vs pool</a> · <a href="/guides/how-heater-miners-work/">How heater miners work</a> · <a href="/guides/solar-bitcoin-mining/">Can solar power a Bitcoin miner?</a> · <a href="/guides/bitcoin-mining-heat-your-home/">Mining to heat your home</a></p>
<p class="hint">Hashrate and watts are the sellers' stated figures. Prices are before shipping and tax; euro and Canadian-dollar prices are converted as an estimate. Pool and power figures are estimates; {EARN_NOTE.lower()}</p></section>
</article>"""
    title = f"All home Bitcoin miners: prices and stock ({fmt_day(GEN)}) | Bitaxe Radar"
    desc = f"All {N_MODELS} home Bitcoin miners we track, Bitaxe to heaters: {n_in} listings in stock. Filter by outlet, noise, price and stock. Checked every 6 hours."
    layout(path, title, desc, body, crumbs=[("Home", "/"), ("All miners", path)], scripts=MINERS_JS,
           jsonld=[itemlist("Home Bitcoin miners tracked by Bitaxe Radar", [(SHORT[m], f"/models/{m}/") for m in ms])])


def build_redirect(old, new, label):
    out = SITE / old.strip("/") / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><title>Moved to {esc(label)} | Bitaxe Radar</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="description" content="This page moved to {esc(label)} on Bitaxe Radar.">
<meta name="robots" content="noindex,follow"><link rel="canonical" href="{BASE}{new}">
<meta http-equiv="refresh" content="0; url={new}"><script>location.replace("{new}"+location.search+location.hash)</script></head>
<body><h1>This page moved</h1><p>Go to <a href="{new}">{esc(label)}</a>.</p></body></html>
""")


QUIZ = [("budget", "What's your budget?", [("100", "Under $100"), ("500", "$100 to $500"), ("500up", "$500 or more")]),
        ("goal", "What do you want it to do?", [("solo", "Take a lottery shot at a whole block"), ("pool", "Earn small, steady payouts"), ("heat", "Heat a room while it mines")]),
        ("place", "Where will it live?", [("desk", "On my desk or in a bedroom (quiet)"), ("room", "A room I use (some fan noise is OK)"), ("garage", "Garage or basement (noise is fine)")])]

QUIZ_JS = """<script>
(function(){
var f=document.getElementById('quiz'),out=document.getElementById('qres'),pool=[].slice.call(document.querySelectorAll('#qpool article'));if(!f)return;
f.hidden=false;
function v(k){var e=f.querySelector('[name="'+k+'"]:checked');return e?e.value:null;}
function money(x){return '$'+Math.round(x).toLocaleString('en-US');}
function quiet(d,place){var db=d.db===''?null:+d.db,w=+d.w;if(place==='desk')return db!==null?db<=40:w<=60;if(place==='room')return db!==null?db<=50:w<=200;return true;}
function inBudget(b,x){return b==='500up'?x>=500:x<=+b;}
function pick(b,g,p,relax){return pool.filter(function(c){var d=c.dataset;if(d.price==='')return false;
  if(d.type.split(' ').indexOf(g)<0)return false;if(relax<2&&!inBudget(b,+d.price))return false;if(relax<1&&!quiet(d,p))return false;return true;});}
function score(d,g){return g==='heat'?+d.hw:+d.th;}
function why(d,g,b,p){var s=[];
  if(g==='solo')s.push((+d.th).toLocaleString('en-US')+' TH/s of lottery tickets for '+money(+d.price));
  if(g==='pool')s.push('Most hashrate'+(b==='500up'?'':' under '+money(+b))+': '+(+d.th).toLocaleString('en-US')+' TH/s');
  if(g==='heat')s.push('About '+Math.round(+d.hw*3.412).toLocaleString('en-US')+' BTU/h of heat');
  if(d.db!==''&&p!=='garage')s.push(+d.db===0?'silent, no fans':d.db+' dB stated');
  if(d.stock!=='2')s.push('not in stock yet');return s.join(' · ');}
f.addEventListener('submit',function(e){e.preventDefault();var b=v('budget'),g=v('goal'),p=v('place');
  if(!b||!g||!p){out.innerHTML='<p class="hint">Pick one answer for each question.</p>';return;}
  function rank(l,byPrice){return l.sort(function(A,B){var a=A.dataset,c=B.dataset;return (c.stock-a.stock)||(byPrice?(a.price-c.price):(score(c,g)-score(a,g)))||(a.price-c.price);});}
  var list=[],seen={},relax=0;
  function add(more){more.forEach(function(c){var k=c.dataset.th+'|'+c.dataset.w;if(list.length<3&&list.indexOf(c)<0&&!seen[k]){seen[k]=1;list.push(c);}});}
  add(rank(pick(b,g,p,0),false));
  if(list.length<3){var n0=list.length;add(rank(pick(b,g,p,1),false));if(list.length>n0)relax=1;}
  if(!list.length){relax=2;var edge=b==='500up'?500:+b;
    add(pick(b,g,p,2).sort(function(A,B){return (B.dataset.stock-A.dataset.stock)||(Math.abs(A.dataset.price-edge)-Math.abs(B.dataset.price-edge));}));}
  out.innerHTML='';var h=document.createElement('h2');h.textContent=list.length===1?'Your best match':'Your top '+list.length;out.appendChild(h);
  var note=relax===1?'Some picks may be louder than you asked for, because fewer than 3 matched every answer.':relax===2?'Nothing matched your budget, so these are the closest picks outside it.':list.length<3?'Only '+list.length+' miner'+(list.length===1?'':'s')+' matched all your answers.':'';
  if(note){var n=document.createElement('p');n.className='hint';n.textContent=note;out.appendChild(n);}
  var g2=document.createElement('div');g2.className='cards';
  list.slice(0,3).forEach(function(c,i){var k=c.cloneNode(true);var w=k.querySelector('.why');w.textContent=why(c.dataset,g,b,p);w.hidden=false;
   var r=k.querySelector('.ribbon');r.textContent='#'+(i+1);g2.appendChild(k);});
  out.appendChild(g2);var m=document.createElement('p');m.innerHTML='<a href="/miners/">See all miners →</a>';out.appendChild(m);
  out.scrollIntoView({behavior:'smooth',block:'start'});});
})();
</script>"""


def build_quiz():
    path = "/find-my-miner/"
    qs = "".join(f'<fieldset class="q"><legend><i>{i}</i>{esc(t)}</legend><div class="opts col">' + "".join(
        f'<label><input type="radio" name="{k}" value="{v}" required><span>{esc(lab)}</span></label>' for v, lab in opts) + "</div></fieldset>"
        for i, (k, t, opts) in enumerate(QUIZ, 1))
    cards = "".join(hub_card(m, heat=(m in HEAT_SET), rank=1, why=" ", attrs=card_data(m), buy=True).replace('<div class="why"> </div>', '<div class="why" hidden></div>')
                    for m in miners_sorted() if show_price(m) is not None)
    body = f"""<article>
<header class="hero"><h1>Find my miner</h1>
<p class="lede">Three quick questions. We show up to 3 best matches from today's prices.</p></header>
<form id="quiz" class="quiz" hidden>{qs}<button type="submit" class="btn">Show my top 3</button></form>
<noscript><p>The quiz needs JavaScript. Try <a href="/miners/">All miners</a> or the <a href="/best/">best-for lists</a> instead.</p></noscript>
{aff_note_for([STATS[m]["best"] for m in miners_sorted() if STATS[m]["best"]])}
<section id="qres" aria-live="polite"></section>
<div id="qpool" hidden>{cards}</div>
<section class="guides-line"><p>Or browse: <a href="/best/beginners/">Best for beginners</a> · <a href="/best/quiet/">Quietest</a> · <a href="/heater-miners/">Heater miners</a></p>
<p class="hint">Picks follow simple rules: your budget, the miner's type, and its stated noise or power. Prices are before shipping and tax. No miner is a sure way to earn money.</p></section>
</article>"""
    layout(path, "Find my miner: pick a home Bitcoin miner in 3 questions | Bitaxe Radar",
           "Answer 3 questions (budget, goal, where it lives) and see the 3 best home Bitcoin miners for you from today's prices and stock.",
           body, crumbs=[("Home", "/"), ("Find my miner", path)], scripts=QUIZ_JS)


def build_alerts():
    path = "/alerts/"
    form = signup_html("any") or '<p>Price alerts are paused right now. Check back soon.</p>'
    body = f"""<article>
<header class="hero"><h1>Price-drop alerts</h1>
<p class="lede">Tell us a miner and your price. We email you once when it's in stock at or under it.</p></header>
{form}
<h2>Or get a short weekly roundup</h2>
{nl_signup()}
<p class="hint">Past issues: <a href="/newsletter/">Home Mining Weekly</a> · Questions? <a href="mailto:{CONTACT}">{CONTACT}</a></p>
</article>"""
    layout(path, "Free price-drop alerts for home Bitcoin miners | Bitaxe Radar",
           "Get one email when a Bitaxe, NerdQaxe, Avalon or heater miner is in stock at or under your price. Free, no spam, one-click unsubscribe.",
           body, crumbs=[("Home", "/"), ("Alerts", path)], scripts=NL_SCRIPTS or SIGNUP_SCRIPTS)


# ---------------------------------------------------------------------------------------------
# ASK BITAXE RADAR (/ask/): question box -> Worker POST /ask -> Claude answers from live data (worker/src/ask.js)
# noindex until it's launched; not linked from the nav yet.
# ---------------------------------------------------------------------------------------------
def build_ask():
    path = "/ask/"
    # Example chips fill the box and submit. Keep wording short and concrete.
    chips = [
        ("What's the cheapest miner with at least 1 TH/s in stock?", "Cheapest 1+ TH/s in stock"),
        ("Has the Bitaxe Gamma gotten cheaper this month?", "Has the Gamma gotten cheaper this month?"),
        ("What power supply does a Bitaxe Gamma need?", "What power supply does a Bitaxe Gamma need?"),
        ("What's the best quiet miner for a bedroom?", "Best quiet miner for a bedroom"),
    ]
    chip_html = "".join(
        f'<li><button type="button" class="ask-chip" data-q="{esc(q)}">{esc(label)}</button></li>'
        for q, label in chips
    )
    send_ico = ('<svg class="ask-ico-send" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
                '<path fill="currentColor" d="M12 4.5 5.2 12h4.3v7.5h5V12h4.3L12 4.5z"/></svg>')
    stop_ico = ('<svg class="ask-ico-stop" viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
                '<rect x="7" y="7" width="10" height="10" rx="2" fill="currentColor"/></svg>')
    new_ico = ('<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">'
               '<path fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" '
               'd="M12 5v14M5 12h14"/></svg>')
    body = f"""<div class="ask-page is-empty" id="ask-page">
<header class="ask-topbar">
<a class="brand" href="/" aria-label="Bitaxe Radar home">{WORDMARK}</a>
<div class="ask-top-actions">{THEME_TOGGLE}<button type="button" class="ask-new" id="ask-new" disabled>{new_ico}<span class="ask-new-label">New chat</span></button></div>
</header>
<main class="ask-shell" id="main">
<div class="ask-col">
<div class="ask-stage">
<header class="hero ask-hero ask-reveal" id="ask-welcome">
<h1>What can I help you find?</h1>
<p class="lede">Ask about home Bitcoin miners. Answers use today&rsquo;s prices and our guides.</p>
</header>
<div id="ask-answer" class="ask-answer" aria-live="polite"></div>
</div>
<div class="ask-dock ask-reveal">
<section class="ask-composer" aria-labelledby="ask-q-label">
<form id="ask-form">
<label id="ask-q-label" class="sr" for="ask-q">Your question</label>
<textarea id="ask-q" name="question" maxlength="300" rows="1" required autocomplete="off" enterkeyhint="send" placeholder="Ask about miners or prices…"></textarea>
<div class="ask-bar">
<span class="ask-count" aria-live="polite"><span id="ask-count">0</span>/300</span>
<button class="btn ask-submit" type="submit" disabled aria-label="Ask"><span class="ask-submit-label">Ask</span>{send_ico}{stop_ico}</button>
</div>
</form>
</section>
<ul class="ask-chips" aria-label="Example questions">{chip_html}</ul>
<section class="ask-how" aria-labelledby="h-ask-how">
<h2 id="h-ask-how">How it works</h2>
<ul class="ask-how-grid">
<li><b>Live prices</b><span>Tools look up today's table, not a remembered number.</span></li>
<li><b>Price history</b><span>SQL answers “has it gotten cheaper?” from the database.</span></li>
<li><b>Guide search</b><span>How-to questions pull from the site's guides, with sources.</span></li>
<li><b>Checked by evals</b><span>Automatic quizzes grade the answers. <a href="/evals/">See the scores</a>.</span></li>
</ul>
</section>
<noscript><p class="ask-noscript">The answer box needs JavaScript to send your question to the chat.</p></noscript>
<p class="ask-disclaimer">Answers can be wrong. Prices change often; check the miner page before you buy. Questions are sent to Anthropic's API; don't type personal info.</p>
</div>
</div>
</main>
</div>"""
    # ask-api.js + chat-widget.js come from ask_widget_scripts() in layout(); ask.js wires the page form.
    # Full-height chat chrome (no site header/footer). Still noindex and left out of the nav and sitemap.
    scripts = '<script src="/ask.js" defer></script>'
    layout(path, "Ask Bitaxe Radar: AI answers from live miner prices | Bitaxe Radar",
           "Ask a question about home Bitcoin miners and get an AI answer based only on Bitaxe Radar's live prices and specs.",
           body, noindex=True, scripts=scripts, app=True)


# ---------------------------------------------------------------------------------------------
# NEWSLETTER (Home Mining Weekly): web copies of each issue, from data/newsletter/*.json (see newsletter.py)
# ---------------------------------------------------------------------------------------------
NL_NAME = "Home Mining Weekly"
NL_SCRIPTS = (SIGNUP_SCRIPTS + '\n<script src="/nl-signup.js" defer></script>') if SIGNUP_ENABLED else ""


def nl_signup():
    if not SIGNUP_ENABLED:
        return f'<section class="signup"><h2 style="margin-top:0">Get the weekly email</h2><p>Signups are paused right now. Write <a href="mailto:{CONTACT}">{CONTACT}</a> and we\'ll add you.</p></section>'
    return f"""<section class="signup" aria-labelledby="h-nl"><h2 id="h-nl" style="margin-top:0">Get the weekly email</h2>
<p>One short email a week: best prices, new miners, one plain-words explainer. Free, no spam, unsubscribe anytime.</p>
<form id="nlsignup" novalidate>
  <div class="row nl-row"><label>Email <input type="email" id="nlEmail" name="email" autocomplete="email" placeholder="you@example.com" maxlength="254" required></label></div>
  <div style="position:absolute;left:-9999px" aria-hidden="true"><label>Website <input type="text" id="nlWebsite" name="website" tabindex="-1" autocomplete="off"></label></div>
  <div class="row signup-actions"><div id="nlTurnstile" class="turnstile-slot"></div><button type="submit" id="nlBtn">Get {NL_NAME}</button></div>
  <p class="hint">You'll get one email to confirm first. Never sold. Separate from price alerts.</p>
  <p class="hint" id="nlMsg" role="status" aria-live="polite"></p>
  <noscript><p class="hint">The sign-up form needs JavaScript for its bot check. Or write <a href="mailto:{CONTACT}">{CONTACT}</a>.</p></noscript>
</form></section>"""


def build_newsletter():
    iss = NL.issues()
    for i in iss:
        path = f"/newsletter/{i['slug']}/"
        rows = "".join(f'<tr><td>{model_a(p["model"], esc(SHORT.get(p["model"], p["name"])))}<br><small class="hint">at {esc(p["seller_name"])}</small></td>'
                       f'<td class="num"><b>{esc(NL.price_label(p))}</b></td><td>{offer_link(dict(seller=p["seller"], url=p["url"], model=p["model"]), "Shop ↗", "btn sm")}</td></tr>'
                       for p in i["prices"])
        new = "".join("<li>" + model_a(n["model"], f'<b>{esc(SHORT.get(n["model"], n["name"]))}</b>'
                      + (f' · from {money(n["from_usd"])}' if n.get("from_usd") else "")) + f' {esc(n["blurb"])}</li>' for n in i["new_miners"])
        ex = i["explainer"]
        ft = i.get("feature")
        feature = (f'<section aria-labelledby="h-f"><h2 id="h-f">{esc(ft["title"])}</h2>' + "".join(f"<p>{esc(x)}</p>" for x in ft["paras"])
                   + f'<p><a class="btn" href="{esc(ft["link"])}">{esc(ft["button"])}</a></p></section>') if ft else ""
        body = f"""<article>
<header class="hero"><h1>{esc(i["title"])}</h1>
<p class="lede">{esc(i["intro"])}</p>
<p class="meta">Issue #{i["num"]} · <time datetime="{i["date"]}">{NL.pretty_date(i["date"])}</time> · 2-minute read</p></header>
<section aria-labelledby="h-p"><h2 id="h-p">This week's best prices</h2>
{aff_note_for([dict(seller=p["seller"]) for p in i["prices"]])}
<div class="tablewrap"><table><thead><tr><th>Miner</th><th class="num">Price</th><th></th></tr></thead><tbody>{rows}</tbody></table></div>
<p class="hint">Cheapest in-stock listing we found, checked {esc(NL.et_time(i["snapshot_at"]))}. These were the prices when the issue went out; they change fast. <a href="/deals/">See today's live prices</a>.</p></section>
{feature}
<section aria-labelledby="h-n"><h2 id="h-n">{plural(len(i["new_miners"]), "new miner")} on the site</h2><ul>{new}</ul><p><a href="/miners/">Browse all miners →</a></p></section>
<section aria-labelledby="h-q"><h2 id="h-q">Not sure which one fits you?</h2><p>Answer 3 quick questions and we'll suggest a miner.</p><p><a class="btn" href="/find-my-miner/">Take the Find my miner quiz</a></p></section>
<section aria-labelledby="h-e"><h2 id="h-e">{esc(ex["title"])}</h2>{"".join(f"<p>{esc(t)}</p>" for t in ex["paras"])}<p><a href="{esc(ex["link"])}">Read the 2-minute guide →</a></p></section>
<section aria-labelledby="h-a"><h2 id="h-a">Want a heads-up when a price drops?</h2><p>Pick a miner and your price. We email you once when it's in stock at or under it.</p><p><a class="btn" href="/alerts/">Set a free price alert</a></p></section>
{nl_signup()}
<p class="hint">{esc(NL.NO_PROMISE)} <a href="/newsletter/">All issues</a></p>
</article>"""
        layout(path, f"{i['title']}: best home Bitcoin miner prices | Bitaxe Radar", i["preheader"], body,
               crumbs=[("Home", "/"), ("Newsletter", "/newsletter/"), (f"Issue #{i['num']}", path)], lastmod=i["date"], og_type="article", scripts=NL_SCRIPTS)
    lis = "".join(f'<li><a href="/newsletter/{i["slug"]}/"><b>{esc(i["title"])}</b><span>{NL.pretty_date(i["date"])} · {esc(i["preheader"])}</span></a></li>' for i in iss)
    body = f"""<article>
<header class="hero"><h1>{NL_NAME}</h1>
<p class="lede">A short weekly email about home Bitcoin miners: the best prices we found, new miners, and one quick explainer. Every issue is also posted here.</p></header>
{nl_signup()}
<h2>All issues</h2><ul class="glist">{lis or "<li>The first issue is coming soon.</li>"}</ul>
<p class="hint">Rather get one email when a specific miner drops in price? <a href="/alerts/">Set a price alert</a>.</p>
</article>"""
    layout("/newsletter/", f"{NL_NAME}: a weekly home Bitcoin mining email | Bitaxe Radar",
           "A short weekly email on home Bitcoin miners: best Bitaxe, NerdQaxe, Avalon and heater miner prices, new models and plain-words explainers. Free.",
           body, crumbs=[("Home", "/"), ("Newsletter", "/newsletter/")], lastmod=iss[0]["date"] if iss else None, scripts=NL_SCRIPTS)


def tile(href, mid, title, sub):
    img = (f'<img src="/img/models/{mid}.webp" width="{MODEL_IMG[mid][0]}" height="{MODEL_IMG[mid][1]}" alt="{esc(MODEL_IMG[mid][2])}" loading="lazy" decoding="async">'
           if mid in MODEL_IMG else miner_art(mid))
    return f'<a class="btile" href="{href}"><span class="bimg">{img}</span><b>{esc(title)}</b><small>{esc(sub)}</small></a>'


def compare_data():
    """Per-model facts for the pick-two compare tool. Every number comes from the same helpers the miner pages use."""
    out = {}
    for mid in sorted(LIVE_TRACKED, key=lambda m: SHORT[m].lower()):
        st, m = STATS[mid], MODELS[mid]
        b = st["best"]
        pre = [o for o in st["offers"] if o["stock_status"] in ("preorder", "backorder") and usd(o) is not None]
        o = b or (min(pre, key=usd) if pre else None)
        e = earn(mid)
        d = {"n": SHORT[mid], "th": m["hashrate_ths"], "w": m["watts"], "jth": round(jth(mid), 1),
             "img": f"/img/models/{mid}.webp" if mid in MODEL_IMG else "",
             "stock": "in" if b else ("pre" if pre else "out"),
             "types": [lab for key, path, lab, h1, members, _ in CATS if mid in members]}
        if o:
            aff = is_affiliate_link(o["seller"], o["url"])
            d.update(p=round(usd(o), 2), eu=o["currency"] != "USD", shop=sname(o["seller"]), sid=o["seller"], href=offer_href(o),
                     rel="sponsored nofollow noopener" if aff else "nofollow noopener", aff=bool(aff))
            if b:
                d["pth"] = round(usd(b) / m["hashrate_ths"], 2)
        if e:
            d["pow"] = round(e["power"], 2)
            d["odds"] = E.fmt_big(e["solo"]["one_in_year"])
        if mid in NOISE:
            d["db"] = NOISE[mid][0]
        out[mid] = d
    pages = {f"{a}|{b}": compare_url(a, b) for a, b in BUILT_PAIRS}
    return out, pages


def compare_picker():
    data, pages = compare_data()
    ids = list(data)
    opts = "".join(f'<option value="{m}">{esc(data[m]["n"])}</option>' for m in ids)
    payload = json.dumps({"m": data, "pages": pages}, separators=(",", ":")).replace("</", "<\\/")
    note = AFF_NOTE if any(d.get("aff") for d in data.values()) else ""
    return f"""<section id="pick" class="pick" aria-labelledby="h-pick"><h2 id="h-pick">Pick two miners</h2>
{note}
<form class="pick-form" id="pickf" hidden><label><span>Miner 1</span><select name="a">{opts}</select></label>
<span class="pick-vs" aria-hidden="true">vs</span><label><span>Miner 2</span><select name="b">{opts}</select></label>
<button type="button" class="btn ghost sm" id="pickswap" aria-label="Swap the two miners">⇄ Swap</button></form>
<div id="pickout" aria-live="polite"></div>
<noscript><p>The picker needs JavaScript. Every miner page has its full specs and prices: <a href="/models/">models A to Z</a>.</p></noscript>
<p class="hint">Prices are today's cheapest in-stock listing (or the cheapest pre-order, labelled), before shipping and tax; euro and Canadian-dollar prices are converted as an estimate. Hashrate and watts are the sellers' stated figures. Power cost assumes ${E.POWER_RATE:.2f}/kWh, 24/7. Checked {tag_time(latest['generated_at'])}.</p>
<script type="application/json" id="pickdata">{payload}</script></section>"""


COMPARE_JS = """<script>
(function(){
var f=document.getElementById('pickf'),out=document.getElementById('pickout'),D=JSON.parse(document.getElementById('pickdata').textContent);if(!f)return;
f.hidden=false;var M=D.m,ids=Object.keys(M),q=new URLSearchParams(location.search);
function ok(x){return x&&M[x]?x:null;}
var a=ok(q.get('a'))||'bitaxe-gamma',b=ok(q.get('b'));if(!M[a])a=ids[0];
if(!b||b===a){b=a!=='nerdqaxe-pp'&&M['nerdqaxe-pp']?'nerdqaxe-pp':ids.filter(function(x){return x!==a;})[0];}
f.elements.a.value=a;f.elements.b.value=b;
function esc(s){return String(s).replace(/[&<>"]/g,function(c){return {'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c];});}
function usd(x){return '$'+(Math.abs(x-Math.round(x))<0.005?Math.round(x).toLocaleString('en-US'):x.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:2}));}
function price(d){if(d.p==null)return 'Sold out';return (d.eu?'≈ ':'')+usd(d.p)+(d.stock==='pre'?' <small>pre-order</small>':'');}
function buy(d){if(d.p==null||d.stock!=='in')return '<a href="/models/'+d.id+'/">See all prices</a>';
 return '<a class="btn sm" href="'+esc(d.href)+'" target="_blank" rel="'+d.rel+'" data-shop="'+esc(d.sid)+'" data-model="'+esc(d.id)+'" data-aff="'+(d.aff?'1':'0')+'">View at '+esc(d.shop)+' ↗'+(d.aff?' <span class="aff" title="Affiliate link"><span aria-hidden="true">*</span><span class="sr">Affiliate link</span></span>':'')+'</a><div><a href="/models/'+d.id+'/">See all prices</a></div>';}
// row: label, value(d), number for "better" (or null), lower is better?
var ROWS=[['Price today',price,function(d){return d.p;},true],
 ['Hashrate',function(d){return '≈'+d.th+' TH/s';},function(d){return d.th;},false],
 ['Power',function(d){return '≈'+d.w.toLocaleString('en-US')+' W';},function(d){return d.w;},true],
 ['Efficiency',function(d){return d.jth+' J/TH';},function(d){return d.jth;},true],
 ['Price per TH/s',function(d){return d.pth!=null?usd(d.pth):'–';},function(d){return d.pth;},true],
 ['Power cost',function(d){return d.pow!=null?usd(d.pow)+'/mo':'–';},function(d){return d.pow;},true],
 ['Noise',function(d){return d.db==null?'not stated':(d.db===0?'silent (no fans)':d.db+' dB stated');},function(d){return d.db;},true],
 ['Solo block odds',function(d){return d.odds?'1 in '+d.odds+'/yr':'–';},null,false],
 ['Best for',function(d){return d.types.join(', ')||'–';},null,false]];
function run(){a=f.elements.a.value;b=f.elements.b.value;var A=M[a],B=M[b];A.id=a;B.id=b;
 if(a===b){out.innerHTML='<p class="hint">Pick two different miners.</p>';return;}
 var h='<div class="tablewrap"><table class="pick-t"><thead><tr><th><span class="sr">Spec</span></th>';
 [A,B].forEach(function(d){h+='<th scope="col"><a class="pick-h" href="/models/'+d.id+'/" data-img="'+esc(d.img)+'"><span>'+esc(d.n)+'</span></a></th>';});
 h+='</tr></thead><tbody>';
 ROWS.forEach(function(r){var va=r[2]?r[2](A):null,vb=r[2]?r[2](B):null,wa='',wb='';
  if(va!=null&&vb!=null&&va!==vb){var aw=r[3]?va<vb:va>vb;wa=aw?' class="win"':'';wb=aw?'':' class="win"';}
  h+='<tr><th scope="row">'+r[0]+'</th><td'+wa+'>'+r[1](A)+'</td><td'+wb+'>'+r[1](B)+'</td></tr>';});
 h+='<tr class="pick-buy"><th scope="row"><span class="sr">Buy</span></th><td>'+buy(A)+'</td><td>'+buy(B)+'</td></tr></tbody></table></div>';
 var s=[];if(A.p!=null&&B.p!=null){var c=A.p<=B.p?A:B,x=c===A?B:A;if(Math.abs(A.p-B.p)>=0.01)s.push('The '+esc(c.n)+' is '+usd(x.p-c.p)+' cheaper today.');}
 var hr=A.th>=B.th?A:B,lr=hr===A?B:A;if(A.th!==B.th)s.push('The '+esc(hr.n)+' has '+(hr.th/lr.th).toFixed(1)+'× the hashrate and uses '+(hr.w/lr.w).toFixed(1)+'× the power.');
 var pg=D.pages[a+'|'+b]||D.pages[b+'|'+a];if(pg)s.push('<a href="'+pg+'">Read our full comparison →</a>');
 out.innerHTML=(s.length?'<p class="pick-sum">'+s.join(' ')+'</p>':'')+h;
 [].forEach.call(out.querySelectorAll('.pick-h[data-img]'),function(el){var src=el.getAttribute('data-img');if(!src)return;var im=document.createElement('img');im.src=src;im.alt='';im.width=80;im.height=80;el.insertBefore(im,el.firstChild);});
 history.replaceState(null,'',location.pathname+'?a='+a+'&b='+b+'#pick');}
f.addEventListener('change',run);
document.getElementById('pickswap').addEventListener('click',function(){var t=f.elements.a.value;f.elements.a.value=f.elements.b.value;f.elements.b.value=t;run();});
run();
})();
</script>"""


def models_az_rows(style):
    """A-to-Z model cards with $/TH. style A/B/C only change how the figure is shown."""
    live = sorted(LIVE_TRACKED, key=lambda m: SHORT[m].lower())
    pths = [STATS[m]["per_th"] for m in live if STATS[m]["per_th"] is not None]
    best_pth = min(pths) if pths else None
    worst_pth = max(pths) if pths else None
    rows = []
    for m in live:
        hr = model_hashrate_ths(m)
        hr_txt = f"≈{hr:g} TH/s" if hr else "hashrate n/a"
        price = f"from {money(show_price(m))}" if show_price(m) is not None else "sold out"
        pth = STATS[m]["per_th"]
        pth_txt = fmt_pth(pth)
        price_n = show_price(m)
        data = (f' data-name="{esc(SHORT[m].lower())}" data-price="{price_n if price_n is not None else ""}"'
                f' data-pth="{pth if pth is not None else ""}"')
        name = f'<a href="/models/{m}/">{esc(SHORT[m])}</a>'
        meta = f'<span class="az-meta">{hr_txt} · {price}</span>'
        if style == "B":
            best = pth is not None and best_pth is not None and abs(pth - best_pth) < 0.005
            chip = (f'<span class="pth-chip{" best" if best else ""}">{esc(pth_txt)}</span>'
                    + ('<span class="pth-best">Best value</span>' if best else ""))
            rows.append(f"<li{data}>{name}{meta}{chip}</li>")
        elif style == "C":
            if pth is not None and worst_pth:
                width = max(8, round(100 * pth / worst_pth))
                meter = (f'<span class="pth-meter" title="{esc(pth_txt)}, lower is better">'
                         f'<span class="pth-meter-fill" style="width:{width}%"></span></span>'
                         f'<b class="pth-meter-val">{esc(pth_txt)}</b>')
            else:
                meter = '<span class="pth-meter empty"></span><b class="pth-meter-val">–</b>'
            rows.append(f'<li class="az-meter-row"{data}>{name}{meta}<span class="pth-meter-wrap">{meter}</span></li>')
        else:
            rows.append(f'<li{data}>{name}{meta}<span class="az-pth"><b>{esc(pth_txt)}</b></span></li>')
    return "".join(rows)


def models_az_toolbar(style):
    note = "Price per TH/s is today's cheapest in-stock price divided by stated hashrate. Euro and CAD prices use the same USD conversion as the rest of the site. A dash means no in-stock price or no hashrate."
    if style == "A":
        return (f'<div class="az-toolbar"><p class="hint">{note} Lower is better.</p>'
                '<div class="az-sort" role="group" aria-label="Sort models">'
                '<button type="button" data-az-sort="az" aria-pressed="true">A to Z</button>'
                '<button type="button" data-az-sort="price" aria-pressed="false">Price</button>'
                '<button type="button" data-az-sort="pth" aria-pressed="false">$/TH</button>'
                "</div></div>"
                "<script>(function(){function bind(){var list=document.getElementById('az-list');if(!list)return;"
                "var btns=[].slice.call(document.querySelectorAll('[data-az-sort]'));"
                "function num(el,k){var v=el.getAttribute(k);return v===''||v==null?Infinity:parseFloat(v);}"
                "function sort(key){var items=[].slice.call(list.children);items.sort(function(a,b){"
                "if(key==='az')return a.getAttribute('data-name').localeCompare(b.getAttribute('data-name'));"
                "var d=num(a,'data-'+key)-num(b,'data-'+key);return d||a.getAttribute('data-name').localeCompare(b.getAttribute('data-name'));});"
                "items.forEach(function(li){list.appendChild(li);});"
                "btns.forEach(function(b){b.setAttribute('aria-pressed',b.getAttribute('data-az-sort')===key?'true':'false');});}"
                "btns.forEach(function(b){b.addEventListener('click',function(){sort(b.getAttribute('data-az-sort'));});});}"
                "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bind);else bind();"
                "})();</script>")
    if style == "B":
        return f'<p class="hint">{note} The best-value chip marks the lowest in-stock $/TH.</p>'
    return f'<p class="hint">{note} Longer bars cost more per TH/s.</p>'


def build_indexes():
    # /models/: A to Z, with $/TH in one of three owner-review styles (PRICE_TH_STYLE, default A)
    style = PRICE_TH_STYLE
    older = " · ".join(f'<a href="/models/{m}/">{esc(SHORT[m])}</a>' for m in TRACKED if m in NOINDEX_MODELS)
    list_cls = {"A": "az az-style-a", "B": "az az-style-b", "C": "az az-style-c"}[style]
    body = f"""<article class="models-az" data-pth-style="{style}"><header class="hero"><h1>Every model, A to Z</h1>
<p class="lede">Want filters and photos? Use <a href="/miners/">All miners</a>. Each model shows today's price per TH/s.</p></header>
{models_az_toolbar(style)}
<ul class="{list_cls}" id="az-list">{models_az_rows(style)}</ul>{f'<p class="older">Older models: {older}</p>' if older else ""}</article>"""
    layout("/models/", "All home Bitcoin miner models A to Z | Bitaxe Radar", f"An A to Z list of the {N_MODELS} home Bitcoin miners Bitaxe Radar tracks, with today's lowest price and price per TH/s.",
           body, crumbs=[("Home", "/"), ("All miners", "/miners/"), ("Models A to Z", "/models/")])
    # /sellers/
    shops, shop_ids = [], []
    for sid, s in SELLERS.items():
        if sid not in SELLER_COPY or not any(o["seller"] == sid for o in OFFERS):
            continue
        shop_ids.append(sid)
        offs = [o for o in COUNTED_OFFERS if o["seller"] == sid]   # same counting rule as the homepage and In stock
        n_in = sum(1 for o in offs if in_stock(o))
        shops.append(f'<li><a class="shop" href="/sellers/{sid}/"><b>{esc(s["name"])}</b><span>{plural(len({o["model"] for o in offs}), "miner")} · {n_in} in stock · prices in {esc(s["currency"])}</span></a></li>')
    body = f"""<article><header class="hero"><h1>Shops we check</h1>
<p class="lede">{len(shops)} shops, checked every 6 hours. Tap one to see everything it sells and its shipping notes, or compare them in the table below.</p></header>
<ul class="shops">{"".join(shops)}</ul>
<section aria-labelledby="h-f"><h2 id="h-f">Compare shops</h2>{facts_table(shop_ids)}{FACTS_NOTE}</section>
<p><a href="/where-to-buy-bitaxe/">Where to buy a Bitaxe</a> · <a href="/how-we-track/">How we pick shops</a></p></article>"""
    layout("/sellers/", "Shops we check for home Bitcoin miners | Bitaxe Radar", f"The {len(shops)} US, Canadian and EU shops Bitaxe Radar checks every 6 hours for home Bitcoin miner prices and stock.",
           body, crumbs=[("Home", "/"), ("Shops", "/sellers/")])
    # /best/
    tiles = "".join(tile(f"/best/{k}/", v["picks"][0][0], v["label"], v["h1"]) for k, v in BEST.items() if v["picks"])
    body = f"""<article><header class="hero"><h1>Best miners for…</h1>
<p class="lede">Short ranked lists with a one-line reason for each pick.</p></header>
<div class="btiles wide">{tiles}</div>
<p>Bedroom heat: <a href="/best/heating-a-room/">which Bitcoin miners double as safe space heaters for a bedroom?</a></p>
<p class="older">Not sure? <a href="/find-my-miner/">Find my miner</a> asks 3 questions.</p></article>"""
    layout("/best/", "Best home Bitcoin miners by need: beginners, quiet, cheap, heating | Bitaxe Radar",
           "Ranked picks of home Bitcoin miners for beginners, quiet rooms, under $100, heating a room and gifts, from today's prices.", body, crumbs=[("Home", "/"), ("Best for", "/best/")])
    # /compare/
    pairs = BUILT_PAIRS
    body = f"""<article><header class="hero"><h1>Compare miners</h1>
<p class="lede">Pick any two miners and see them side by side: today's price, hashrate, power and running cost.</p></header>
{compare_picker()}
<section aria-labelledby="h-pairs"><h2 id="h-pairs">Popular match-ups, explained</h2>
<ul class="links">{"".join(f'<li><a href="{compare_url(a, b)}">{esc(compare_label(a, b))}</a></li>' for a, b in pairs)}</ul></section></article>"""
    layout("/compare/", "Compare home Bitcoin miners side by side | Bitaxe Radar", "Pick any two home Bitcoin miners and compare price, hashrate, power use and running cost side by side, from today's prices.",
           body, crumbs=[("Home", "/"), ("Guides", "/guides/"), ("Compare", "/compare/")], scripts=COMPARE_JS)
    # /guides/ hub: three "start here" cards, then every guide and tool as an icon tile, grouped by what you're doing.
    feat = [("/guides/is-home-mining-worth-it/", "💸", "Is home mining worth it?", "Check it at your power price, with live numbers.", "orange", "2-min read"),
            ("/guides/solo-vs-pool-mining/", "🎟", "Solo vs pool mining", "Lottery ticket or small, steady payouts?", "blue", "1-min read"),
            ("/guides/how-heater-miners-work/", "🔥", "How heater miners work", "A space heater that mines. Safe in a bedroom?", "red", "2-min read")]
    groups = [("h-heat", "🔥 Heat and solar", [
                  ("/guides/bitcoin-mining-heat-your-home/", "♨️", "Mining to heat your home", "Miner vs space heater vs heat pump.", "red"),
                  ("/guides/solar-bitcoin-mining/", "☀️", "Solar Bitcoin mining", "How many panels each miner needs.", "yellow"),
                  ("/best/heating-a-room/", "🛋️", "Best for heating a room", "Ranked heater miners, live prices.", "orange"),
                  ("/heat-calculator/", "📐", "Room heat calculator", "Which heater miner fits your room.", "purple")]),
              ("h-own", "🛠️ Got a Bitaxe?", [
                  ("/guides/bitaxe-setup/", "🚀", "First-hour setup", "Wi-Fi, pool and your Bitcoin address.", "green"),
                  ("/guides/is-my-bitaxe-normal/", "🩺", "Is my Bitaxe normal?", "Stock hashrate and temps, board by board.", "blue"),
                  ("/guides/bitcoin-mining-pools/", "🏊", "Which mining pool?", "Fees and payouts compared.", "blue"),
                  ("/guides/bitaxe-power-supply/", "🔌", "Which power supply?", "5V or 12V, by model.", "yellow"),
                  ("/guides/bitaxe-firmware/", "💾", "Firmware compared", "AxeOS, NerdQAxe, AxeForge, NerdMiner.", "purple"),
                  ("/guides/bitaxe-monitoring-apps/", "📱", "Monitoring apps", "Five apps that watch your miner.", "green"),
                  ("/guides/bitaxe-noise/", "🤫", "How loud is it?", "Stated dB by model, quietest first.", "orange"),
                  ("/guides/bitaxe-chips/", "🧩", "Chips compared", "BM1366 to BM1373, power per TH/s.", "red")]),
              ("h-tools", "🧮 Odds, prices and tools", [
                  ("/calculator/", "⛏️", "Should I mine?", "Revenue, power cost, payback, and solo odds.", "orange"),
                  ("/solo-odds/", "🎲", "Solo odds calculator", "Your real chance of finding a block.", "purple"),
                  ("/solo-wins/", "🏆", "Solo block wins", "Recent blocks won by small miners.", "yellow"),
                  ("/price-per-th/", "📊", "Price per TH/s", "Most hashrate per dollar today.", "green"),
                  ("/where-to-buy-bitaxe/", "🛒", "Where to buy a Bitaxe", "Every shop, ranked by today's price.", "orange"),
                  ("/how-we-track/", "🔍", "How we track prices", "Where the numbers come from.", "blue")])]
    feat_html = "".join(f'<a class="g-feat t-{tone}" href="{p}" data-reveal-item><span class="g-feat-ic" aria-hidden="true">{ic}</span><b>{esc(t)}</b><span>{esc(d)}</span><em>{rt} →</em></a>'
                        for p, ic, t, d, tone, rt in feat)
    group_html = "".join(f'<section class="g-sec" aria-labelledby="{gid}" data-reveal><h2 id="{gid}">{esc(gt)}</h2><ul class="g-tiles">'
                         + "".join(f'<li data-reveal-item><a class="t-{tone}" href="{p}"><span class="g-ic" aria-hidden="true">{ic}</span><b>{esc(t)}</b><span>{esc(d)}</span></a></li>' for p, ic, t, d, tone in items)
                         + "</ul></section>" for gid, gt, items in groups)
    n_guides = sum(1 for _, _, items in groups for it in items if it[0].startswith("/guides/")) + len(feat)
    art = "".join(model_img(m, lazy=False) for m in ("bitaxe-gamma", "avalon-mini-3", "nerdqaxe-pp") if m in MODEL_IMG)
    body = f"""<article>{G.hero("Guides", "Short, visual answers about home Bitcoin mining. Most take a minute or two.", [f"📚 {n_guides} guides", "⏱ 1–2 min each", ("live", "Live prices inside")], f'<div class="g-hub-art">{art}</div>' if art else "")}
<section class="g-sec" aria-labelledby="h-start" data-reveal><h2 id="h-start">⭐ Start here</h2><div class="g-hub-feat">{feat_html}</div></section>
{group_html}
<section class="g-sec" aria-labelledby="h-bestfor"><h2 id="h-bestfor">Best for…</h2>{best_pills()}
<h2>Compare</h2><ul class="links">{"".join(f'<li><a href="{compare_url(a, b)}">{esc(compare_label(a, b))}</a></li>' for a, b in pairs[:6])}<li><a href="/compare/#pick">Compare any two miners →</a></li></ul>
<p><a href="/glossary/">Beginner glossary →</a> · <a href="/sellers/">All shops we check →</a></p></section></article>"""
    layout("/guides/", "Home Bitcoin mining guides: short, visual, plain English | Bitaxe Radar", "Short, visual guides to home Bitcoin mining: is it worth it, solo vs pool, heater miners, solar, Bitaxe setup, power supplies and more.",
           body, crumbs=[("Home", "/"), ("Guides", "/guides/")])


def build_glossary():
    path = "/glossary/"
    pills = "".join(
        f'<button type="button" class="gpill{" on" if not cid else ""}" data-gcat="{esc(cid)}" aria-pressed="{"true" if not cid else "false"}">{esc(lab)}</button>'
        for cid, lab in GLOSS.CATEGORIES)
    items = "".join(
        f'<article class="gterm" id="{esc(t["id"])}" data-term="{esc(t["term"])}" data-cat="{esc(t["cat"])}">'
        f'<h2>{esc(t["term"])}</h2><p>{esc(t["text"])}</p></article>'
        for t in GLOSS.TERMS)
    n = len(GLOSS.TERMS)
    body = f"""<article>
<header class="hero"><h1>Beginner glossary</h1>
<p class="lede">Home Bitcoin mining words in plain English. Search or pick a topic. No hype, just the meaning.</p>
<p class="meta">{n} terms · start with hashrate, solo vs pool, and 120V vs 240V</p></header>
<form class="gsearch" role="search" onsubmit="return false">
<label for="g-q">Search terms</label>
<input id="g-q" type="search" name="q" placeholder="e.g. hashrate, outlet, pool" autocomplete="off">
</form>
<div class="gpills" role="group" aria-label="Glossary topics">{pills}</div>
<p class="meta" id="g-count" role="status" aria-live="polite">{n} of {n} terms</p>
<div class="glist-terms" id="g-list">{items}</div>
<p class="hint" id="g-empty" hidden>No terms match that search. Try a shorter word, or pick All.</p>
<p>Next: <a href="/guides/">Guides</a> · <a href="/miners/">All miners</a> · <a href="/find-my-miner/">Find my miner</a></p>
</article>"""
    title = "Beginner glossary: home Bitcoin mining terms in plain English | Bitaxe Radar"
    desc = "Plain-English glossary of home Bitcoin mining terms: hashrate, ASIC, solo vs pool, J/TH, noise, 120V vs 240V, shipping, and more."
    layout(path, title, desc, body, crumbs=[("Home", "/"), ("Guides", "/guides/"), ("Glossary", path)],
           scripts='<script src="/glossary.js" defer></script>\n',
           jsonld=[{"@context": "https://schema.org", "@type": "DefinedTermSet", "name": "Bitaxe Radar beginner glossary",
                    "url": BASE + path, "hasDefinedTerm": [{"@type": "DefinedTerm", "name": t["term"], "description": t["text"]} for t in GLOSS.TERMS]}])



def load_eval_history():
    """Rebuild data/eval_history.json from saved result files, then load it.
    A failure falls back to the committed file so a history-script bug cannot
    block the rest of the site build."""
    path = ROOT / "data" / "eval_history.json"
    try:
        sys.path.insert(0, str(ROOT / "evals"))
        import build_history  # noqa: E402
        return build_history.rebuild()
    except Exception as e:
        print(f"eval history rebuild failed: {e}")
        if path.exists():
            return json.loads(path.read_text())
        return {"suites": [], "milestones": [], "runs": [], "notes": []}


def build_evals():
    """Public portfolio page: eval scores over time, latest pass/fail, how grading works."""
    sys.path.insert(0, str(ROOT / "evals"))
    import render_dashboard as dash  # noqa: E402
    history = load_eval_history()
    path = "/evals/"
    body = dash.page_body(history)
    layout(path, dash.TITLE, dash.DESC, body,
           crumbs=[("Home", "/"), ("Eval scores", path)],
           jsonld=[{"@context": "https://schema.org", "@type": "WebPage",
                    "name": "Checking the AI's work", "url": BASE + path,
                    "description": dash.DESC}],
           scripts='<script src="/evals.js" defer></script>\n')


def enrich_ask_data():
    """Add verified shop and setup facts to data.js so Ask can answer origin, outlet, PSU, and noise questions."""
    path = SITE / "data.js"
    raw = path.read_text()
    payload = json.loads(raw[len("window.RADAR = "):].rstrip().rstrip(";"))
    latest = payload["latest"]
    axeos = {b[0] for b in AXEOS_BOARDS}
    for sid, s in latest.get("sellers", {}).items():
        facts = SELLER_FACTS.get(sid, {})
        s["ships"] = facts.get("ships")
        s["shipping_note"] = UX.shipping_note(sid)
        s["warranty"] = facts.get("warranty")
        s["returns"] = facts.get("returns")
        region = SELLERS.get(sid, {}).get("region")
        if region:
            s["region"] = region
    for mid, m in latest.get("models", {}).items():
        m["outlet"] = UX.outlet_kind(m)
        m["outlet_label"] = UX.outlet_label(m)
        if mid in NOISE:
            m["noise_db"] = NOISE[mid][0]
            m["noise"] = NOISE[mid][1]
        else:
            m["noise"] = "Noise not published"
        m["psu"] = UX.psu_note(mid, PSU_SPECS, m)
        m["setup"] = UX.setup_note(mid, axeos)
        if NET and NET_OK and m.get("hashrate_ths") and m.get("watts"):
            pe = E.pool_estimate(m["hashrate_ths"], NET)
            watts = mine_watts(mid)
            m["earn_usd_day"] = pe["usd_day_shown"]
            m["earn_usd_month"] = pe["usd_month_shown"]
            m["power_usd_day"] = round(watts / 1000 * 24 * E.POWER_RATE, 3)
            m["power_usd_month"] = E.power_shown(watts)
            m["power_rate"] = E.POWER_RATE
    for o in latest.get("offers", []):
        o["psu_included"] = psu_included_status(o)
    if NET and NET_OK:
        latest["power_rate"] = E.POWER_RATE
        latest["earn_updated"] = NET.get("fetched_at")
    path.write_text("window.RADAR = " + json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print("enriched site/data.js with shop and setup facts")


def shop_fact_rows(sid):
    """Verified shop facts only. Missing warranty or returns stay 'Not stated'."""
    facts = SELLER_FACTS.get(sid, {})
    nf = "Not stated"
    rows = [
        ("Ships from", facts.get("ships") or nf),
        ("Shipping", UX.shipping_note(sid)),
        ("Warranty", facts.get("warranty") or nf),
        ("Returns", facts.get("returns") or nf),
    ]
    return rows


def shop_sort_header(key, label, style, numeric=False):
    """One sortable column header: a real button, aria-sort, and a style-specific indicator."""
    cls = ' class="num"' if numeric else ""
    if style == "C":
        ind = '<span class="shop-sort-ind" aria-hidden="true"></span>'
    else:
        ind = '<span class="shop-sort-ind" aria-hidden="true">↕</span>'
    return (f'<th{cls} aria-sort="none">'
            f'<button type="button" class="shop-sort" data-shop-sort="{esc(key)}">{esc(label)}{ind}</button></th>')


def shop_offers_table(rows):
    style = SHOP_SORT_STYLE
    head = (shop_sort_header("miner", "Miner", style)
            + shop_sort_header("price", "Price", style, numeric=True)
            + shop_sort_header("stock", "Stock", style)
            + '<th><span class="sr">Buy</span></th>')
    script = (
        "<script>(function(){function bind(){"
        "var table=document.getElementById('shop-offers');if(!table)return;"
        "var body=table.tBodies[0];if(!body)return;"
        "var state={key:null,dir:1};"
        "function val(row,key){"
        "if(key==='miner')return row.getAttribute('data-miner')||'';"
        "if(key==='stock'){var s=parseFloat(row.getAttribute('data-stock'));return isNaN(s)?9:s;}"
        "var p=row.getAttribute('data-price');return p===''||p==null?null:parseFloat(p);}"
        "function cmp(a,b){"
        "var av=val(a,state.key),bv=val(b,state.key);"
        "if(state.key==='price'){"
        "if(av==null&&bv==null)return 0;if(av==null)return 1;if(bv==null)return -1;"
        "return (av-bv)*state.dir;}"
        "if(state.key==='miner'){var d=String(av).localeCompare(String(bv));return d*state.dir;}"
        "var ds=(av-bv)*state.dir;if(ds)return ds;"
        "var ap=val(a,'price'),bp=val(b,'price');"
        "if(ap==null&&bp==null)return 0;if(ap==null)return 1;if(bp==null)return -1;return ap-bp;}"
        "function paint(){"
        "[].forEach.call(table.tHead.rows[0].cells,function(th){"
        "var btn=th.querySelector('[data-shop-sort]');if(!btn)return;"
        "var key=btn.getAttribute('data-shop-sort');"
        "var on=state.key===key;"
        "th.setAttribute('aria-sort',!on?'none':(state.dir>0?'ascending':'descending'));"
        "btn.classList.toggle('is-active',on);"
        "var ind=btn.querySelector('.shop-sort-ind');if(!ind)return;"
        "if(!on){ind.textContent=table.getAttribute('data-sort-style')==='C'?'':'↕';return;}"
        "if(table.getAttribute('data-sort-style')==='C'){"
        "ind.textContent=key==='miner'?(state.dir>0?'A to Z':'Z to A'):key==='price'?(state.dir>0?'Low to high':'High to low'):(state.dir>0?'In stock first':'Out of stock first');"
        "}else{ind.textContent=state.dir>0?'▲':'▼';}});}"
        "function sortBy(key){"
        "if(state.key===key)state.dir=-state.dir;else{state.key=key;state.dir=1;}"
        "var rows=[].slice.call(body.rows);rows.sort(cmp);rows.forEach(function(r){body.appendChild(r);});paint();}"
        "[].forEach.call(table.querySelectorAll('[data-shop-sort]'),function(btn){"
        "btn.addEventListener('click',function(){sortBy(btn.getAttribute('data-shop-sort'));});});"
        "paint();}"
        "if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',bind);else bind();"
        "})();</script>"
    )
    return (f'<div class="tablewrap"><table class="offers shop-offers" id="shop-offers" data-sort-style="{style}">'
            f'<thead><tr>{head}</tr></thead><tbody>{"".join(rows)}</tbody></table></div>{script}')


def build_shop_pages():
    """ /shops/ directory and one /shops/<slug>/ page per tracked shop. """
    cards = []
    for sid, s in SELLERS.items():
        slug = SHOPS.slug_for(sid)
        if not slug:
            continue
        path = f"/shops/{slug}/"
        cp = SELLER_COPY.get(sid, {})
        facts = SELLER_FACTS.get(sid, {})
        offs = sorted([o for o in OFFERS if o["seller"] == sid], key=lambda o: (not in_stock(o), usd(o) if usd(o) is not None else 1e9))
        n_in = sum(1 for o in offs if in_stock(o))
        ships = facts.get("ships") or "Ships-from place not stated"
        cards.append(
            f'<li><a class="shop" href="{path}"><b>{esc(s["name"])}</b>'
            f'<span>{esc(ships)} · {plural(len({o["model"] for o in offs}), "miner")} · {n_in} in stock</span></a></li>'
        )
        fact_html = "".join(f"<tr><th scope=\"row\">{esc(k)}</th><td>{esc(v)}</td></tr>" for k, v in shop_fact_rows(sid))
        src = facts.get("src")
        src_txt = (f'<p class="hint">Policy source: <a href="{esc(src)}" rel="nofollow noopener" target="_blank">{esc(s["name"])} policy page</a>.</p>'
                   if src else '<p class="hint">If a warranty or return window says Not stated, we could not find it on the shop\'s own pages.</p>')
        notes = "".join(f"<li>{esc(n)}</li>" for n in cp.get("notes") or [])
        about = cp.get("about") or f"{s['name']} is one of the shops Bitaxe Radar checks every 6 hours."
        aff = aff_param(sid)
        aff_txt = (f'<p class="hint">Links to {esc(s["name"])} are affiliate links: if you buy after clicking, we may earn a commission at no extra cost to you. It never changes how we rank prices.</p>'
                   if aff else "")
        rows = []
        for o in offs:
            cur = money(o["price"], o["currency"])
            approx = f'<div class="cfg">≈ {money(usd(o))}</div>' if o["currency"] != "USD" and usd(o) is not None else ""
            price_key = "" if usd(o) is None else f"{usd(o):.4f}"
            rows.append(
                f'<tr data-miner="{esc(SHORT[o["model"]].lower())}" data-price="{esc(price_key)}" '
                f'data-stock="{STOCK_SORT_RANK.get(o["stock_status"], 9)}">'
                f'<td><a href="/models/{o["model"]}/">{esc(SHORT[o["model"]])}</a></td>'
                f'<td class="num">{cur}{approx}<div class="ship-note">{esc(o.get("shipping_fee") or UX.shipping_note(sid))}</div></td>'
                f'<td>{badge(o["stock_status"])}</td>'
                f'<td class="buy-cell">{offer_link(o, "Buy")}</td></tr>'
            )
        if rows:
            tbl = shop_offers_table(rows)
        else:
            tbl = "<p>No tracked miners are listed at this shop right now.</p>"
        seller_more = (f'<p><a href="/sellers/{sid}/">Price log and rank versus other shops →</a></p>'
                       if sid in BUILT_SELLERS else "")
        title = f"{s['name']} — Shipping, Returns & Live Miner Prices | Bitaxe Radar"
        desc = (f"{s['name']}: where it ships from, warranty and returns when the shop stated them, "
                f"and live prices for {len(offs)} tracked miners.")
        body = f"""<article>
<header class="hero"><h1>{esc(s['name'])}</h1>
<p class="lede">{esc(about)}</p>
<p class="meta">{plural(len(offs), "tracked miner")} · {n_in} in stock · checked {tag_time(latest["generated_at"])}</p></header>
<section aria-labelledby="h-f"><h2 id="h-f">Shipping, warranty, and returns</h2>
<div class="tablewrap"><table class="facts shop-facts"><tbody>{fact_html}</tbody></table></div>
{src_txt}
<p>Official site: {store_link(sid)}</p>
{aff_txt}</section>
<section aria-labelledby="h-n"><h2 id="h-n">Good to know</h2>
<ul>{notes or "<li>Check the shop's own pages for shipping time and plug type before you pay.</li>"}</ul>
<p class="hint">Check the shop's own shipping, warranty and return pages before you pay. We never invent a shipping price.</p></section>
<section aria-labelledby="h-p"><h2 id="h-p">Miners listed at {esc(s['name'])}</h2>
{aff_note_for(offs)}{tbl}
<p class="hint">Prices are before shipping and tax. Each miner name opens its Bitaxe Radar page.</p>
{seller_more}</section>
<p><a href="/shops/">All shops →</a></p>
</article>"""
        layout(path, title, desc, body, crumbs=[("Home", "/"), ("Shops", "/shops/"), (s["name"], path)])

    body = f"""<article><header class="hero"><h1>Shops</h1>
<p class="lede">Shipping notes, warranty and returns when the shop stated them, and today's miner prices. We only list facts already checked from each shop's own pages.</p></header>
<ul class="shops">{"".join(cards)}</ul>
<p><a href="/sellers/">Compare live shop prices →</a> · <a href="/how-we-track/">How we pick shops</a></p></article>"""
    layout("/shops/", "Home Bitcoin miner shops: shipping, returns and live prices | Bitaxe Radar",
           f"Info pages for the {len(cards)} shops Bitaxe Radar tracks: ships-from notes, warranty and returns when stated, and live miner prices.",
           body, crumbs=[("Home", "/"), ("Shops", "/shops/")])


def pretty_news_date(day):
    return NEWS.pretty_date(day)


def build_news_pages():
    posts = NEWS.load_news()
    for post in posts:
        path = f"/news/{post['slug']}/"
        paras = "".join(f"<p>{esc(p)}</p>" for p in post.get("body") or [])
        tie = post.get("tie_in") or None
        tie_html = ""
        if tie and tie.get("href") and tie.get("label"):
            tie_html = (f'<aside class="news-tie" aria-label="Related on Bitaxe Radar">'
                        f'<p>{esc(tie.get("text") or "")}</p>'
                        f'<p><a class="btn ghost sm" href="{esc(tie["href"])}">{esc(tie["label"])} →</a></p></aside>')
        src_title = post.get("source_title") or post.get("title") or "original article"
        src_name = post.get("source_name") or "the original publisher"
        src_url = post.get("source_url") or ""
        source = (f'<p class="news-source">Source: <a href="{esc(src_url)}" rel="nofollow noopener" target="_blank">'
                  f'{esc(src_title)}</a> ({esc(src_name)})</p>'
                  if src_url else "")
        title = f"{post.get('title') or post['headline']} | Bitaxe Radar"
        desc = post.get("summary") or post["headline"]
        topic = NEWS.topic_for(post)
        body = f"""<article class="news-article">
{NEWS.article_cover(post)}
<header class="hero"><p class="news-kicker"><span class="news-topic">{esc(topic)}</span> <time datetime="{esc(post.get("date") or "")}">{esc(pretty_news_date(post.get("date")))}</time></p>
<h1>{esc(post.get("title") or post["headline"])}</h1>
<p class="lede">{esc(post.get("summary") or "")}</p></header>
{paras}
{source}
{tie_html}
<p><a href="/news/">All mining news →</a></p>
</article>"""
        layout(path, title, desc, body,
               crumbs=[("Home", "/"), ("News", "/news/"), (post["headline"], path)],
               lastmod=post.get("date"), og_type="article",
               jsonld=[{"@context": "https://schema.org", "@type": "NewsArticle",
                        "headline": post.get("title") or post["headline"],
                        "datePublished": post.get("date"),
                        "description": post.get("summary") or "",
                        "url": BASE + path,
                        "isBasedOn": src_url or None,
                        "publisher": {"@type": "Organization", "name": "Bitaxe Radar", "url": BASE + "/"}}])

    body = NEWS.index_body(posts)
    layout("/news/", "Bitcoin mining news for home miners | Bitaxe Radar",
           "Short, plain-English recaps of Bitcoin mining and home-mining news, with links to the original sources.",
           body, crumbs=[("Home", "/"), ("News", "/news/")],
           lastmod=posts[0]["date"] if posts else None,
           scripts=NEWS.NEWS_VIEW_JS)


def main():
    BEST.update(best_defs())      # before any page that shows the best-for chips
    for mid in TRACKED:
        build_model_page(mid)
    for a, b in BUILT_PAIRS:      # only where the data supports a comparison
        build_compare_page(a, b)
    for sid in SELLERS:
        if sid in BUILT_SELLERS:
            build_seller_page(sid)
    build_where_to_buy()
    build_in_stock()
    build_deals()
    build_deal_archive()
    build_price_per_th()
    build_redirect("/bitaxe-black-friday/", "/deals/", "Best deals")
    build_redirect("/home-miners/", "/miners/", "All miners")
    build_redirect("/about/", "/how-we-track/", "About & how we track")
    # Pages that come and go with the data (a model or shop with no listings today) redirect instead of 404ing.
    for mid in MODELS:
        if mid not in TRACKED:
            build_redirect(f"/models/{mid}/", "/miners/", "All miners")
    for a, b in COMPARE_PAIRS:
        if (a, b) not in BUILT_PAIRS:
            build_redirect(compare_url(a, b), "/compare/", "Compare miners")
    for sid in SELLERS:
        if sid not in BUILT_SELLERS:
            build_redirect(f"/sellers/{sid}/", "/sellers/", "Shops we check")
    build_miners()
    build_glossary()
    build_quiz()
    build_alerts()
    build_ask()
    build_newsletter()
    build_shop_pages()
    build_news_pages()
    for c in CATS:
        build_category(c[0])
    for k in BEST:
        build_best(k)
    build_llms()
    build_indexes()
    build_guide_heaters()
    build_guide_pool()
    build_guide_worth()
    build_guide_solar()
    build_guide_heat_home()
    build_guide_pools()
    build_guide_normal()
    build_guide_firmware()
    build_guide_setup()
    build_guide_chips()
    build_guide_psu()
    build_guide_monitoring()
    build_guide_noise()
    build_solo_odds()
    build_heat_calc()
    build_mining_calc()
    build_solo_wins()
    build_method()
    build_evals()
    build_advertise()
    build_404()
    build_faq()
    build_home()
    write_sitemap()
    enrich_ask_data()
    print(f"built {len(PAGES)} indexable pages in sitemap.xml; {len(TRACKED)} model pages ({len(NOINDEX_MODELS & set(TRACKED))} noindex)")


main()
