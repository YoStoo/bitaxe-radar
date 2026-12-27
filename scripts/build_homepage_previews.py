#!/usr/bin/env python3
"""Build three homepage layout mockups from live repo data.

Reads data/*.json and the already-built site/index.html chrome, then writes:
  site/preview-style-1.html
  site/preview-style-2.html
  site/preview-style-3.html

Run after `python3 build_site.py`. Does not rewrite site/index.html.
"""
from __future__ import annotations

import html as html_lib
import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = ROOT / "site"
DATA = ROOT / "data"

NOINDEX = {"bitaxe-supra", "bitaxe-ultra"}
SOLO = [
    "bitaxe-gamma", "bitaxe-gamma-duo", "bitaxe-gt-801", "nerdaxe-gamma", "nerdaxe-gaia", "nerdqaxe-pp",
    "braiins-bmm-101", "avalon-nano-3s", "hammer-bc04", "bitaxe-supra", "bitaxe-ultra",
    "bitaxe-naja-duo", "bitforge-nano", "heatbit-bitair", "bitaxe-gamma-hex", "nerdoctaxe",
    "hammer-thor-p2", "hammer-bc08", "futurebit-apollo-iii", "bitcube", "nmqaxe-nexus", "nerdqx",
    "bitaxe-702", "nerdaxe-gaia-copper-pro", "bitaxe-touch", "hammer-thor-x1", "hammer-bc01",
    "gekko-terminus-a2x",
]
POOL = [
    "avalon-nano-3s", "hammer-bc04", "heatbit-canvas", "heatbit-trio", "avalon-mini-3", "heatbit-maxi",
    "avalon-q", "bitaxe-gamma-hex", "nerdoctaxe", "hammer-thor-p2", "hammer-bc08", "futurebit-apollo-iii",
    "gekko-kbox-22", "gekko-kbeast-50", "dcentral-stealthminer", "heatbit-bitwater", "nmqaxe-nexus",
]
HEAT = [
    "avalon-nano-3s", "heatbit-canvas", "heatbit-trio", "avalon-mini-3", "heatbit-maxi", "avalon-q",
    "gekko-kbox-22", "gekko-kbeast-50", "dcentral-stealthminer",
]
NOISE_DB = {
    "heatbit-canvas": 0, "hammer-bc04": 36, "avalon-nano-3s": 40, "braiins-bmm-101": 40,
    "heatbit-trio": 45, "avalon-mini-3": 55, "heatbit-maxi": 55, "bitforge-nano": 29,
    "bitaxe-gamma-hex": 30, "hammer-bc08": 38, "hammer-thor-p2": 40, "hammer-thor-x1": 51,
    "hammer-bc01": 49, "heatbit-bitair": 44, "gekko-kbox-22": 47, "dcentral-stealthminer": 60,
    "heatbit-bitwater": 0,
}
SHORT = {
    "bitaxe-supra": "Bitaxe Supra", "bitaxe-ultra": "Bitaxe Ultra", "bitaxe-gamma": "Bitaxe Gamma",
    "bitaxe-gamma-duo": "Bitaxe Gamma Duo", "bitaxe-gt-801": "Bitaxe GT 801", "nerdaxe-gamma": "Nerdaxe Gamma",
    "nerdaxe-gaia": "Nerdaxe Gaia", "nerdqaxe-pp": "NerdQaxe++", "avalon-nano-3s": "Avalon Nano 3S",
    "avalon-mini-3": "Avalon Mini 3", "avalon-q": "Avalon Q", "heatbit-trio": "Heatbit Trio",
    "heatbit-maxi": "Heatbit Maxi", "heatbit-canvas": "Heatbit Canvas", "braiins-bmm-101": "Braiins Mini Miner",
    "hammer-bc04": "Hammer BC04", "bitaxe-gamma-hex": "Bitaxe Gamma Hex", "bitaxe-naja-duo": "Bitaxe Naja Duo",
    "nerdoctaxe": "NerdOCTaxe Gamma", "bitforge-nano": "BitForge Nano", "heatbit-bitair": "Heatbit Bitair",
    "futurebit-apollo-iii": "FutureBit Apollo III", "hammer-thor-p2": "Hammer Thor P2",
    "hammer-bc08": "Hammer BC08", "gekko-kbox-22": "GekkoScience KBox 22",
    "dcentral-stealthminer": "D-Central StealthMiner", "bitcube": "Bitcube",
    "heatbit-bitwater": "Heatbit Bitwater", "nmqaxe-nexus": "NMQAxe++ Nexus", "nerdqx": "NerdQX",
    "bitaxe-702": "Bitaxe 702", "nerdaxe-gaia-copper-pro": "Gaia Copper Pro",
    "gekko-kbeast-50": "GekkoScience KBeast 50", "bitaxe-touch": "Bitaxe Touch",
    "hammer-thor-x1": "Hammer Thor X1", "hammer-bc01": "Hammer BC01",
    "gekko-terminus-a2x": "GekkoScience Terminus A2X",
}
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
    "nerdaxe-gaia-copper-pro": (733, 749, "Nerdaxe Gaia Copper Pro Bitcoin miner with copper heat pipes and a color screen"),
}
POPULAR_DEFAULT = [
    "bitaxe-gamma", "nerdqaxe-pp", "avalon-nano-3s", "avalon-q", "avalon-mini-3",
    "nerdoctaxe", "bitaxe-gt-801", "heatbit-maxi",
]
AFF_MARK = (
    '<span class="aff" title="Affiliate link">'
    '<span aria-hidden="true">*</span><span class="sr">Affiliate link</span></span>'
)
AFF_NOTE = (
    '<p class="aff-note"><span class="aff" aria-hidden="true">*</span> '
    "Affiliate link — we may earn a small commission at no extra cost to you. Never affects rankings.</p>"
)

STYLES = {
    1: {
        "file": "preview-style-1.html",
        "title": "Homepage preview: Clean Marketplace | Bitaxe Radar",
        "desc": "Clean marketplace homepage mockup with popular miners, best in-stock deals, and browse-by-category cards.",
        "label": "Style 1 · Clean Marketplace",
        "body": "preview preview-1",
    },
    2: {
        "file": "preview-style-2.html",
        "title": "Homepage preview: Deal-Finder Feed | Bitaxe Radar",
        "desc": "Deal-finder homepage mockup with a ranked best-deals feed, popular miners, and category tiles.",
        "label": "Style 2 · Deal-Finder Feed",
        "body": "preview preview-2",
    },
    3: {
        "file": "preview-style-3.html",
        "title": "Homepage preview: Modern Dark Bento | Bitaxe Radar",
        "desc": "Modern dark bento homepage mockup with a top-deal spotlight, popular miners, and category cards.",
        "label": "Style 3 · Modern Dark Bento",
        "body": "preview preview-3",
    },
}


def esc(s):
    return html_lib.escape("" if s is None else str(s), quote=True)


def money(v):
    return f"${v:,.2f}"


def parse_t(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def usd(o):
    return o.get("price_usd_approx")


def in_stock(o):
    return o.get("stock_status") == "in_stock"


def noise_class(mid):
    db = NOISE_DB.get(mid)
    if db is None:
        return ""
    if db <= 30:
        return "whisper"
    if db <= 45:
        return "quiet"
    return "loud"


def load_json(path):
    return json.loads(path.read_text())


def parse_affiliate():
    src = (SITE / "app.js").read_text()
    aff = dict(re.findall(r'(\w+):\s*"([^"]+)"', re.search(r"var AFFILIATE = \{(.*?)\};", src, re.S).group(1)))
    skip = re.findall(r'"([^"]+)"', re.search(r"var AFFILIATE_SKIP = \[(.*?)\];", src, re.S).group(1))
    skip_keys = {aff_url_key(u) for u in skip}
    return aff, skip_keys


def aff_url_key(url):
    base = (url or "").split("#", 1)[0].split("?", 1)[0].rstrip("/")
    return re.sub(r"/aff/\d+$", "", base)


def with_aff(url, code, skip_keys):
    if not code or aff_url_key(url) in skip_keys:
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


class Catalog:
    def __init__(self):
        self.latest = load_json(DATA / "latest.json")
        self.history = load_json(DATA / "history.json")
        self.popularity = load_json(DATA / "popularity.json")
        self.models = self.latest["models"]
        self.offers = self.latest["offers"]
        self.sellers = self.latest["sellers"]
        self.gen = parse_t(self.latest["generated_at"])
        self.affiliate, self.skip_keys = parse_affiliate()
        tracked = [m for m in self.models if any(o["model"] == m for o in self.offers)]
        self.live = [m for m in tracked if m not in NOINDEX]
        self.img = {k: v for k, v in MODEL_IMG.items() if (SITE / "img" / "models" / f"{k}.webp").exists()}

    def shop_name(self, sid):
        return (self.sellers.get(sid) or {}).get("name", sid)

    def offers_for(self, mid):
        return [o for o in self.offers if o["model"] == mid]

    def in_stock_offers(self, mid):
        return [o for o in self.offers_for(mid) if in_stock(o) and usd(o) is not None]

    def pick_price(self, mid):
        ins = self.in_stock_offers(mid)
        usd_ins = [o for o in ins if o.get("currency") == "USD"]
        pool = usd_ins or ins
        return min(pool, key=usd) if pool else None

    def shops_stocking(self, mid):
        return len({o["seller"] for o in self.in_stock_offers(mid)})

    def typical(self, mid, days=14):
        by_day = {}
        cutoff = self.gen - timedelta(days=days)
        today = self.gen.date()
        for o in self.offers_for(mid):
            rate = (usd(o) / o["price"]) if usd(o) and o.get("price") else None
            if not rate:
                continue
            for pt in self.history.get(o["id"]) or []:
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

    def hist_low(self, mid):
        lo = None
        for o in self.offers_for(mid):
            rate = (usd(o) / o["price"]) if usd(o) and o.get("price") else None
            if not rate:
                continue
            for pt in self.history.get(o["id"]) or []:
                if pt.get("in_stock") and pt.get("price"):
                    v = pt["price"] * rate
                    if lo is None or v < lo:
                        lo = v
        return lo

    def verified_deal(self, mid, offer):
        """Verified % off vs seller list price or 14-day typical. None if neither applies."""
        if not offer or usd(offer) is None:
            return None
        now = usd(offer)
        cands = []
        if offer.get("compare_at") and offer.get("price") and offer["compare_at"] > offer["price"]:
            pct = (1 - offer["price"] / offer["compare_at"]) * 100
            was = offer["compare_at"] * (now / offer["price"])
            cands.append({"pct": pct, "ref": was, "kind": "list"})
        typical = self.typical(mid)
        if typical and typical > 0:
            drop = (typical - now) / typical * 100
            if drop >= 3:
                cands.append({"pct": drop, "ref": typical, "kind": "typical"})
        if not cands:
            return None
        return max(cands, key=lambda c: c["pct"])

    def demand_score(self, mid):
        rec = (self.popularity.get("models") or {}).get(mid)
        if isinstance(rec, dict) and rec.get("score") is not None:
            return rec["score"]
        sellers = len({o["seller"] for o in self.offers_for(mid)})
        return self.shops_stocking(mid) * 10 + sellers * 3

    def popular(self, limit=15):
        default_pos = {m: i for i, m in enumerate(POPULAR_DEFAULT)}
        cands = [m for m in self.live if self.pick_price(m) and self.shops_stocking(m) > 0]
        cands.sort(key=lambda m: (-self.demand_score(m), default_pos.get(m, 10_000), SHORT.get(m, m).lower()))
        return cands[:limit]

    def best_deals(self, limit=5):
        discounted = []
        standouts = []
        for mid in self.live:
            offer = self.pick_price(mid)
            if not offer:
                continue
            now = usd(offer)
            th = self.models[mid]["hashrate_ths"]
            deal = self.verified_deal(mid, offer)
            low = self.hist_low(mid)
            at_low = low is not None and now <= low + 0.02
            rec = {
                "mid": mid,
                "name": SHORT.get(mid, self.models[mid]["name"]),
                "offer": offer,
                "price": now,
                "shop": self.shop_name(offer["seller"]),
                "th": th,
                "watts": self.models[mid]["watts"],
                "per_th": now / th if th else None,
                "deal": deal,
                "at_low": at_low,
            }
            if deal:
                discounted.append(rec)
            else:
                standouts.append(rec)
        discounted.sort(key=lambda r: (-r["deal"]["pct"], r["price"], r["name"]))
        picks = discounted[:limit]
        if len(picks) < limit:
            used = {r["mid"] for r in picks}
            # Best remaining value: lowest $/TH, then lowest price. Badge stays honest.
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

    def category_stats(self):
        def collect(pred):
            rows = []
            for mid in self.live:
                if not pred(mid):
                    continue
                offer = self.pick_price(mid)
                if not offer:
                    continue
                rows.append((mid, usd(offer)))
            start = min((p for _, p in rows), default=None)
            in_stock_ids = {m for m, _ in rows}
            return {"count": len(rows), "from": start, "in_stock_ids": in_stock_ids, "mids": [m for m, _ in rows]}

        def with_photo(stats, preferred):
            photo = preferred if preferred in stats["in_stock_ids"] and preferred in self.img else None
            if not photo:
                for mid in stats["mids"]:
                    if mid in self.img:
                        photo = mid
                        break
            stats = dict(stats)
            stats["photo"] = photo
            stats.pop("in_stock_ids", None)
            return stats

        return [
            {
                "key": "solo",
                "title": "Solo Miners",
                "blurb": "Lottery-style boards and compact solo boxes",
                "href": "/miners/?type=solo",
                "photo_fallback": "bitaxe-gamma",
                "specs": "Open-source boards · USB or 120V",
                **with_photo(collect(lambda m: m in SOLO), "bitaxe-gamma"),
            },
            {
                "key": "pool",
                "title": "Pool Miners",
                "blurb": "Steadier sats from boxed home miners",
                "href": "/miners/?type=pool",
                "photo_fallback": "avalon-q",
                "specs": "App setup · higher hashrate",
                **with_photo(collect(lambda m: m in POOL), "avalon-q"),
            },
            {
                "key": "heat",
                "title": "Home Heaters",
                "blurb": "Mine while the unit warms a room",
                "href": "/miners/?type=heat",
                "photo_fallback": "avalon-mini-3",
                "specs": "Heater mode · room-scale watts",
                **with_photo(collect(lambda m: m in HEAT), "avalon-mini-3"),
            },
            {
                "key": "quiet",
                "title": "Quiet / Bedroom",
                "blurb": "Whisper and quiet miners, 45 dB or under",
                "href": "/miners/?noise=bedroom",
                "photo_fallback": "avalon-nano-3s",
                "specs": "Stated 45 dB or quieter",
                **with_photo(collect(lambda m: noise_class(m) in ("whisper", "quiet")), "avalon-nano-3s"),
            },
        ]

    def img_tag(self, mid, *, lazy=True, cls=""):
        meta = self.img.get(mid)
        if not meta:
            return ""
        w, h, alt = meta
        attrs = 'loading="lazy" decoding="async"' if lazy else 'fetchpriority="high" decoding="async"'
        klass = f' class="{cls}"' if cls else ""
        return f'<img src="/img/models/{mid}.webp" width="{w}" height="{h}" alt="{esc(alt)}" {attrs}{klass}>'

    def offer_link(self, offer, text="Buy"):
        sid = offer["seller"]
        href = with_aff(offer["url"], self.affiliate.get(sid), self.skip_keys)
        aff = bool(self.affiliate.get(sid)) and aff_url_key(offer["url"]) not in self.skip_keys
        rel = "sponsored nofollow noopener" if aff else "nofollow noopener"
        mark = f" {AFF_MARK}" if aff else ""
        mid = offer.get("model")
        extra = f' data-model="{esc(mid)}"' if mid else ""
        return (
            f'<a class="btn sm deal-buy" href="{esc(href)}" target="_blank" rel="{rel}"'
            f' data-shop="{esc(sid)}"{extra} data-aff="{"1" if aff else "0"}">{esc(text)}{mark}</a>'
        )

    def needs_aff_note(self, deals):
        for rec in deals:
            o = rec["offer"]
            if self.affiliate.get(o["seller"]) and aff_url_key(o["url"]) not in self.skip_keys:
                return True
        return False


def chrome_parts(home_html):
    news = re.search(r'<div class="news-bar".*?</div></div>', home_html, re.S)
    header = re.search(r'<header class="top">.*?</header>', home_html, re.S)
    footer = re.search(r'<footer class="foot">.*?</footer>', home_html, re.S)
    signup = re.search(r'<section id="alerts".*?</section>', home_html, re.S)
    scripts = home_html.split("</footer>", 1)[1]
    scripts = re.sub(r"</body>\s*</html>\s*$", "", scripts, flags=re.I)
    scripts = re.sub(r'<script defer src="https://static\.cloudflareinsights\.com/beacon\.min\.js"[^>]*></script>\s*', "", scripts)
    strip = re.search(r'<section class="home-strip">.*?</section>', home_html, re.S)
    if not all([news, header, footer, signup, strip]):
        raise SystemExit("built site/index.html is missing expected homepage chrome")
    return {
        "news": news.group(0),
        "header": header.group(0),
        "footer": footer.group(0),
        "signup": signup.group(0),
        "scripts": scripts.strip(),
        "strip": strip.group(0),
    }


def preview_switcher(active):
    links = []
    for n, meta in STYLES.items():
        cur = ' aria-current="page"' if n == active else ""
        links.append(f'<a href="/{meta["file"]}"{cur}>{esc(meta["label"])}</a>')
    return (
        '<nav class="preview-switch wrap" aria-label="Homepage layout previews">'
        "<span>Layout preview</span>" + "".join(links) + "</nav>"
    )


def popular_section(cat: Catalog):
    picks = cat.popular()
    cards = []
    for i, mid in enumerate(picks, 1):
        offer = cat.pick_price(mid)
        deal = cat.verified_deal(mid, offer)
        pill = f'<span class="pct-pill">-{deal["pct"]:.0f}%</span>' if deal else ""
        price = money(usd(offer))
        eu = offer.get("currency") != "USD"
        shown = f'{"≈ " if eu else ""}{price}'
        cards.append(
            f'<article class="card pop-card">'
            f'<div class="pop-art{" photo" if mid in cat.img else ""}">{cat.img_tag(mid, lazy=i > 5)}'
            f'<span class="pop-rank">#{i}</span></div>'
            f'<div class="pop-body"><h3><a href="/models/{mid}/">{esc(SHORT.get(mid, mid))}</a></h3>'
            f'<div class="from-line"><span class="from-lbl">From:</span> '
            f'<b class="from-price">{shown}</b>{pill}</div></div></article>'
        )
    return f"""<section id="popular" class="popular" aria-labelledby="h-popular">
    <div class="pop-head">
      <div class="pop-title"><h2 id="h-popular">Most Popular Miners</h2><a class="see-all" href="/miners/">SEE ALL ▸</a></div>
      <div class="pop-nav" role="group" aria-label="Popular miners carousel">
        <button type="button" class="pop-btn" data-pop-prev aria-label="Previous popular miners">←</button>
        <button type="button" class="pop-btn" data-pop-next aria-label="Next popular miners">→</button>
      </div>
    </div>
    <div class="pop-viewport"><div class="pop-track" id="pop-track">{"".join(cards)}</div></div>
  </section>"""


def badge_html(rec, *, green=False):
    if rec.get("deal"):
        cls = "deal-off" if green else "pct-pill"
        return f'<span class="{cls}">-{rec["deal"]["pct"]:.0f}%</span>'
    label = rec.get("value_badge") or "In stock"
    return f'<span class="value-badge">{esc(label)}</span>'


def deals_marketplace(cat: Catalog, deals):
    cards = []
    for rec in deals:
        mid = rec["mid"]
        cards.append(
            f'<article class="card deal-card">'
            f'<div class="pop-art{" photo" if mid in cat.img else ""}">{cat.img_tag(mid)}'
            f'{badge_html(rec, green=True)}</div>'
            f'<div class="pop-body"><h3><a href="/models/{mid}/">{esc(rec["name"])}</a></h3>'
            f'<div class="from-line"><span class="from-lbl">From:</span> '
            f'<b class="from-price">{money(rec["price"])}</b></div>'
            f'<p class="deal-shop">{esc(rec["shop"])}</p></div></article>'
        )
    note = AFF_NOTE if cat.needs_aff_note(deals) else ""
    return f"""<section id="best-deals" class="best-deals market-deals" aria-labelledby="h-deals">
    <div class="pop-head">
      <div class="pop-title"><h2 id="h-deals">Best Deals</h2><a class="see-all" href="/deals/">SEE ALL ▸</a></div>
    </div>
    <div class="deal-row">{"".join(cards)}</div>
    {note}
  </section>"""


def deals_feed(cat: Catalog, deals):
    rows = []
    for i, rec in enumerate(deals, 1):
        mid = rec["mid"]
        was = ""
        if rec.get("deal"):
            was = f'<s class="deal-was">{money(rec["deal"]["ref"])}</s>'
        specs = f'{rec["th"]:g} TH/s · {rec["watts"]:g} W'
        rows.append(
            f'<article class="deal-feed-row">'
            f'<span class="deal-rank">{i}</span>'
            f'<a class="deal-thumb" href="/models/{mid}/">{cat.img_tag(mid)}</a>'
            f'<div class="deal-copy"><h3><a href="/models/{mid}/">{esc(rec["name"])}</a></h3>'
            f'<p class="deal-specs">{esc(specs)}</p>'
            f'<p class="deal-shop">{esc(rec["shop"])}</p></div>'
            f'<div class="deal-pricebox">{was}<b class="deal-now">{money(rec["price"])}</b>{badge_html(rec, green=True)}</div>'
            f'{cat.offer_link(rec["offer"], "Buy")}'
            f"</article>"
        )
    note = AFF_NOTE if cat.needs_aff_note(deals) else ""
    return f"""<section id="best-deals" class="best-deals feed-deals" aria-labelledby="h-deals">
    <div class="pop-head">
      <div class="pop-title"><h2 id="h-deals">Best Deals</h2><a class="see-all" href="/deals/">SEE ALL ▸</a></div>
    </div>
    <div class="deal-feed">{"".join(rows)}</div>
    {note}
  </section>"""


def deals_bento(cat: Catalog, deals):
    if not deals:
        return ""
    top = deals[0]
    rest = deals[1:5]
    mid = top["mid"]
    was = f'<s class="deal-was">{money(top["deal"]["ref"])}</s>' if top.get("deal") else ""
    spot = (
        f'<article class="bento-spot">'
        f'<div class="bento-spot-art">{cat.img_tag(mid, lazy=False)}{badge_html(top, green=True)}</div>'
        f'<div class="bento-spot-copy"><p class="bento-kicker">Top deal right now</p>'
        f'<h3><a href="/models/{mid}/">{esc(top["name"])}</a></h3>'
        f'<p class="deal-specs">{top["th"]:g} TH/s · {top["watts"]:g} W · {esc(top["shop"])}</p>'
        f'<div class="deal-pricebox">{was}<b class="deal-now">{money(top["price"])}</b></div>'
        f'<a class="btn" href="/models/{mid}/">See prices</a></div></article>'
    )
    tiles = []
    for rec in rest:
        m = rec["mid"]
        tiles.append(
            f'<article class="bento-deal">'
            f'<div class="bento-deal-art">{cat.img_tag(m)}{badge_html(rec, green=True)}</div>'
            f'<div class="bento-deal-copy"><h3><a href="/models/{m}/">{esc(rec["name"])}</a></h3>'
            f'<p class="deal-shop">{esc(rec["shop"])}</p>'
            f'<b class="from-price">{money(rec["price"])}</b></div></article>'
        )
    note = AFF_NOTE if cat.needs_aff_note(deals) else ""
    return f"""<section id="best-deals" class="best-deals bento-deals" aria-labelledby="h-deals">
    <div class="pop-head">
      <div class="pop-title"><h2 id="h-deals">Best Deals</h2><a class="see-all" href="/deals/">SEE ALL ▸</a></div>
    </div>
    <div class="bento-deal-grid">{spot}<div class="bento-deal-side">{"".join(tiles)}</div></div>
    {note}
  </section>"""


CAT_ICONS = {
    "solo": '<svg viewBox="0 0 24 24" aria-hidden="true"><rect x="4" y="7" width="16" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="8" cy="12" r="1.4" fill="currentColor"/><path d="M12 10.5h6M12 13.5h4" stroke="currentColor" stroke-width="1.6" stroke-linecap="round"/></svg>',
    "pool": '<svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="7" cy="12" r="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="17" cy="8" r="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/><circle cx="17" cy="16" r="2.2" fill="none" stroke="currentColor" stroke-width="1.8"/><path d="M9 12h6M15.2 9.4 9.8 11.2M15.2 14.6 9.8 12.8" stroke="currentColor" stroke-width="1.6"/></svg>',
    "heat": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M8 14c0 3 1.8 5 4 5s4-2 4-5c0-3-4-4.2-4-8 3 2.2 6 4.6 6 8a6 6 0 1 1-12 0c0-2.2 1.2-3.8 2-5 .4 1.8 0 3.2 0 5z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/></svg>',
    "quiet": '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M4 10v4h3l4 3V7L7 10H4z" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linejoin="round"/><path d="M16 9.5c.8.8.8 4.2 0 5" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/><path d="M18.5 8c1.6 1.6 1.6 6.4 0 8" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"/></svg>',
}


def cats_marketplace(cat: Catalog, cats):
    cards = []
    for c in cats:
        photo = c["photo"] or c["photo_fallback"]
        start = f'From {money(c["from"])}' if c["from"] is not None else "See prices"
        cards.append(
            f'<a class="cat-card" href="{esc(c["href"])}">'
            f'<span class="cat-photo">{cat.img_tag(photo)}</span>'
            f'<b>{esc(c["title"])}</b>'
            f'<small>{c["count"]} in stock</small>'
            f'<span class="from-pill">{esc(start)}</span></a>'
        )
    return f"""<section id="browse-category" class="browse-category market-cats" aria-labelledby="h-cats">
    <div class="pop-head"><div class="pop-title"><h2 id="h-cats">Browse by Category</h2></div></div>
    <div class="cat-grid">{"".join(cards)}</div>
  </section>"""


def cats_feed(cat: Catalog, cats):
    tiles = []
    for c in cats:
        start = f'From {money(c["from"])}' if c["from"] is not None else "See prices"
        tiles.append(
            f'<a class="cat-tile cat-{c["key"]}" href="{esc(c["href"])}">'
            f'<span class="cat-ico">{CAT_ICONS[c["key"]]}</span>'
            f'<span class="cat-tile-copy"><b>{esc(c["title"])}</b>'
            f'<small>{esc(c["specs"])}</small>'
            f'<span class="cat-meta">{c["count"]} in stock · {esc(start)}</span></span></a>'
        )
    return f"""<section id="browse-category" class="browse-category feed-cats" aria-labelledby="h-cats">
    <div class="pop-head"><div class="pop-title"><h2 id="h-cats">Browse by Category</h2></div></div>
    <div class="cat-tiles">{"".join(tiles)}</div>
  </section>"""


def cats_bento(cat: Catalog, cats):
    cards = []
    for c in cats:
        photo = c["photo"] or c["photo_fallback"]
        start = f'From {money(c["from"])}' if c["from"] is not None else "See prices"
        cards.append(
            f'<a class="bento-cat cat-{c["key"]}" href="{esc(c["href"])}">'
            f'<span class="bento-cat-art">{cat.img_tag(photo)}</span>'
            f'<span class="bento-cat-copy"><b>{esc(c["title"])}</b>'
            f'<small>{esc(c["blurb"])}</small>'
            f'<span class="cat-meta">{c["count"]} in stock · {esc(start)}</span></span></a>'
        )
    return f"""<section id="browse-category" class="browse-category bento-cats" aria-labelledby="h-cats">
    <div class="pop-head"><div class="pop-title"><h2 id="h-cats">Browse by Category</h2></div></div>
    <div class="bento-cat-grid">{"".join(cards)}</div>
  </section>"""


def page_html(style, chrome, cat: Catalog):
    meta = STYLES[style]
    deals = cat.best_deals()
    cats = cat.category_stats()
    if style == 1:
        body_main = popular_section(cat) + deals_marketplace(cat, deals) + cats_marketplace(cat, cats)
    elif style == 2:
        body_main = popular_section(cat) + deals_feed(cat, deals) + cats_feed(cat, cats)
    else:
        body_main = popular_section(cat) + deals_bento(cat, deals) + cats_bento(cat, cats)
    n_shops = len({o["seller"] for o in cat.offers})
    return f"""<!doctype html>
<html lang="en" data-theme="dark">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<script>(function(){{try{{var t=localStorage.getItem("radar-theme");document.documentElement.setAttribute("data-theme",t==="light"?"light":"dark");}}catch(e){{document.documentElement.setAttribute("data-theme","dark");}}}})();</script>
<meta name="theme-color" content="#0b1222">
<meta name="robots" content="noindex,nofollow">
<title>{esc(meta["title"])}</title>
<meta name="description" content="{esc(meta["desc"])}">
<link rel="stylesheet" href="/style.css">
<link rel="stylesheet" href="/preview.css">
<link rel="icon" href="/favicon.svg" type="image/svg+xml"><link rel="icon" href="/favicon.ico" sizes="48x48">
</head>
<body class="{meta["body"]}">
<a class="skip" href="#main">Skip to content</a>
{chrome["news"]}
{chrome["header"]}
{preview_switcher(style)}
<main class="wrap" id="main">
  {chrome["strip"]}
  {body_main}
  {chrome["signup"]}
</main>
{chrome["footer"]}
{chrome["scripts"]}
</body>
</html>
"""


def main():
    home_path = SITE / "index.html"
    if not home_path.exists():
        raise SystemExit("run python3 build_site.py first")
    chrome = chrome_parts(home_path.read_text())
    cat = Catalog()
    for style in STYLES:
        out = SITE / STYLES[style]["file"]
        out.write_text(page_html(style, chrome, cat))
        print(f"wrote {out.relative_to(ROOT)}")
    deals = cat.best_deals()
    print("best deals:")
    for rec in deals:
        if rec.get("deal"):
            print(f"  {rec['name']}: {rec['deal']['pct']:.1f}% off {money(rec['deal']['ref'])} -> {money(rec['price'])} at {rec['shop']}")
        else:
            print(f"  {rec['name']}: {rec.get('value_badge')} {money(rec['price'])} at {rec['shop']}")
    for c in cat.category_stats():
        print(f"  {c['title']}: {c['count']} in stock, from {money(c['from']) if c['from'] is not None else 'n/a'}")


if __name__ == "__main__":
    main()
