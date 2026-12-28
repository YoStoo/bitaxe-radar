#!/usr/bin/env python3
"""Daily demand ranking for the homepage Most Popular Miners carousel.

  python3 scripts/fetch_popularity.py            # refresh once per US-Eastern day
  python3 scripts/fetch_popularity.py --force    # refresh immediately

Writes data/popularity.json. Standard library only. A shop HTTP error, a missing
CLICKS_TOKEN, or a clicks outage never fails the process: that signal is skipped
and the others still score. If every external fetch fails, the last good file is
kept.

Demand score (deterministic):
  best_selling  sum over shops of max(0, 21 - mapped_rank) for each tracked model
  clicks        2 points per outbound Buy click in the last 30 days
  stocking      10 * shops currently in stock + 3 * shops carrying the model
  score         best_selling + clicks + stocking
"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "collector"))
import collect as C  # noqa: E402

OUT_PATH = ROOT / "data" / "popularity.json"
LATEST_PATH = ROOT / "data" / "latest.json"
UA = C.UA
TIMEOUT = 20
ET_ZONE = ZoneInfo("America/New_York")
CLICKS_URL = "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/clicks"
NOINDEX_MODELS = {"bitaxe-supra", "bitaxe-ultra"}

# Live checks (Dec 2026): Shopify /products.json ignores sort_by=best-selling
# (Bitcoin Merch returns title order). Collection HTML with ?sort_by=best-selling
# does change order on Bitcoin Merch and FutureBit. Power Mining's collection
# page ignores sort_by (price-ascending matches default). Heatbit has no
# /collections/all. WooCommerce Store API ?orderby=popularity returns a real
# popularity order on Solo Satoshi, Altair, DTV, NMMiner, and D-Central.
SHOPIFY_HTML_SHOPS = {
    "bitcoinmerch": {"base": C.SELLERS["bitcoinmerch"]["url"], "map": C.BITCOINMERCH, "headers": None},
    "futurebit": {"base": C.SELLERS["futurebit"]["url"], "map": C.FUTUREBIT, "headers": None},
}
WOO_SHOPS = {
    "solosatoshi": {"base": C.SELLERS["solosatoshi"]["url"], "map": C.SOLOSATOSHI},
    "altair": {"base": C.SELLERS["altair"]["url"], "map": C.ALTAIR},
    "dtv": {"base": C.SELLERS["dtv"]["url"], "map": C.DTV},
    "nmminer": {"base": C.SELLERS["nmminer"]["url"], "map": C.NMMINER},
    "dcentral": {"base": C.SELLERS["dcentral"]["url"], "map": C.DCENTRAL},
}
SKIPPED_SHOPS = {
    "powermining": "collection page ignores sort_by=best-selling",
    "heatbit": "no public store-wide best-selling collection",
    "bitaxede": "not Shopify or WooCommerce",
    "braiins": "not Shopify or WooCommerce",
    "projecthash": "Google Merchant XML feed, not a Shopify or WooCommerce popularity list",
}

FORMULA = {
    "best_selling": "For each shop, tracked models keep their order in the best-selling/popularity list. Mapped rank r awards max(0, 21-r) points. Points sum across shops.",
    "clicks": "2 points per outbound Buy-button click in the last 30 days (0 when CLICKS_TOKEN is missing or the Worker is unreachable).",
    "stocking": "10 points per tracked shop with the model in stock, plus 3 points per shop carrying it.",
    "score": "best_selling + clicks + stocking",
}


def today_et(now=None):
    now = now or datetime.now(timezone.utc)
    return now.astimezone(ET_ZONE).date().isoformat()


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def load_json(path, default):
    try:
        return json.loads(Path(path).read_text())
    except (OSError, ValueError):
        return default


def save_json(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def already_fresh(store, day=None):
    day = day or today_et()
    return bool(store) and store.get("date_et") == day and isinstance(store.get("models"), dict) and store["models"]


def norm_key(value):
    return urllib.parse.unquote(str(value or "")).strip().strip("/").lower()


def shopify_handle_map(mapping):
    out = {}
    for mid, key in mapping.items():
        handle = key[0] if isinstance(key, tuple) else key
        out[norm_key(handle)] = mid
    return out


def woo_slug_map(mapping):
    out = {}
    for mid, key in mapping.items():
        slug = key[0] if isinstance(key, tuple) else key
        out[norm_key(slug)] = mid
    return out


def rank_points(mapped_rank):
    return max(0, 21 - int(mapped_rank))


def ranks_from_keys(ordered_keys, keymap):
    """Map an ordered product key list to {model: {catalog_rank, mapped_rank, points}}."""
    ranks, seen, mapped_rank = {}, set(), 0
    for catalog_rank, key in enumerate(ordered_keys, 1):
        mid = keymap.get(norm_key(key))
        if not mid or mid in seen:
            continue
        seen.add(mid)
        mapped_rank += 1
        ranks[mid] = {
            "catalog_rank": catalog_rank,
            "mapped_rank": mapped_rank,
            "points": rank_points(mapped_rank),
        }
    return ranks


def curl_get(url, headers=None, accept="*/*"):
    """Fallback when Python TLS is rate-limited (Shopify has returned 429 to urllib while curl still got 200)."""
    if not shutil.which("curl"):
        raise RuntimeError("curl not available")
    cmd = ["curl", "-sS", "-L", "--max-time", str(TIMEOUT), "-A", UA, "-H", f"Accept: {accept}",
           "-w", "\n%{http_code}", url]
    for key, value in (headers or {}).items():
        cmd[1:1] = ["-H", f"{key}: {value}"]
    proc = subprocess.run(cmd, capture_output=True, timeout=TIMEOUT + 5)
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace") or f"curl exit {proc.returncode}")
    raw = proc.stdout
    if b"\n" not in raw:
        raise RuntimeError("curl returned no status")
    body, _, status_s = raw.rpartition(b"\n")
    status = int(status_s.decode() or "0")
    if status == 202 or status >= 400:
        raise urllib.error.HTTPError(url, status, f"HTTP {status}", None, None)
    return body


def http_get(url, headers=None, opener=None, accept="*/*"):
    opener = opener or urllib.request.urlopen
    hdrs = {"User-Agent": UA, "Accept": accept}
    if headers:
        hdrs.update(headers)
    req = urllib.request.Request(url, headers=hdrs)
    last = None
    for attempt in range(3):
        try:
            with opener(req, timeout=TIMEOUT) as r:
                status = getattr(r, "status", 200) or 200
                body = r.read()
                if status == 202 or status >= 400:
                    raise urllib.error.HTTPError(url, status, f"HTTP {status}", getattr(r, "headers", None), None)
                return body
        except urllib.error.HTTPError as e:
            last = e
            if e.code in (403, 429) and opener is urllib.request.urlopen:
                try:
                    return curl_get(url, headers=headers, accept=accept)
                except Exception:
                    pass
            if e.code in (429, 503) and attempt < 2:
                time.sleep(8 * (attempt + 1))
                continue
            raise
        except (urllib.error.URLError, TimeoutError, OSError) as e:
            last = e
            if attempt < 2:
                time.sleep(2 * (attempt + 1))
                continue
            raise
    raise last


def _add_handle(handles, seen, raw):
    handle = urllib.parse.unquote(str(raw or "")).split("/products/")[-1].strip("/").split("?")[0]
    key = handle.lower()
    if not handle or key in seen or handle.endswith((".js", ".json", ".png", ".jpg", ".webp")):
        return
    seen.add(key)
    handles.append(handle)


def parse_shopify_handles(html):
    """Product handles in collection-grid order. Nav and footer links are ignored."""
    text = html.decode("utf-8", "replace") if isinstance(html, (bytes, bytearray)) else str(html)
    handles, seen = [], set()
    for raw in re.findall(r'data-handle="([^"]+)"', text, flags=re.I):
        _add_handle(handles, seen, raw)
    if handles:
        return handles
    card_hrefs = re.findall(
        r'(?:product-item__title|product-item__image-wrapper|js-card-product-link|card__heading)[^>]{0,180}href="([^"]*?/products/[^"?#]+)"'
        r'|href="([^"]*?/products/[^"?#]+)"[^>]{0,180}(?:product-item__title|product-item__image-wrapper|js-card-product-link)',
        text, flags=re.I)
    for a, b in card_hrefs:
        _add_handle(handles, seen, a or b)
    if handles:
        return handles
    for raw in re.findall(r'href="([^"]*?/products/[^"?#]+)', text, flags=re.I):
        _add_handle(handles, seen, raw)
    return handles


def parse_woo_slugs(html):
    text = html.decode("utf-8", "replace") if isinstance(html, (bytes, bytearray)) else str(html)
    slugs, seen = [], set()
    for raw in re.findall(r'href="([^"]*?/product/[^"?#]+)', text, flags=re.I):
        slug = urllib.parse.unquote(raw.split("/product/")[-1]).strip("/")
        key = slug.lower()
        if not slug or key in seen:
            continue
        seen.add(key)
        slugs.append(slug)
    return slugs


def fetch_shopify_best_selling(base, headers=None, opener=None, max_pages=6):
    handles = []
    seen = set()
    for page in range(1, max_pages + 1):
        url = f"{base}/collections/all?sort_by=best-selling"
        if page > 1:
            url += f"&page={page}"
        html = http_get(url, headers=headers, opener=opener, accept="text/html,*/*")
        batch = parse_shopify_handles(html)
        new = [h for h in batch if norm_key(h) not in seen]
        if not new:
            break
        for h in new:
            seen.add(norm_key(h))
            handles.append(h)
        if len(batch) < 8:
            break
        time.sleep(0.4)
    if not handles:
        raise ValueError("no product handles on best-selling collection page")
    return handles


def fetch_woo_popularity(base, opener=None, max_pages=12, want_slugs=None):
    slugs = []
    want = {norm_key(s) for s in (want_slugs or [])}
    try:
        for page in range(1, max_pages + 1):
            url = (f"{base}/wp-json/wc/store/v1/products?orderby=popularity"
                   f"&order=desc&per_page=100&page={page}")
            raw = http_get(url, opener=opener, accept="application/json")
            if not raw.lstrip()[:1] in (b"[", b"{"):
                raise ValueError("Store API did not return JSON")
            data = json.loads(raw.decode("utf-8", "replace"))
            if not isinstance(data, list) or not data:
                break
            for product in data:
                slug = product.get("slug")
                if slug:
                    slugs.append(slug)
            if want and want.issubset({norm_key(s) for s in slugs}):
                break
            if len(data) < 100:
                break
            time.sleep(0.3)
        if slugs:
            return slugs, "woo-store-api-popularity"
    except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError):
        slugs = []
    slugs, seen = [], set()
    for page in range(1, max_pages + 1):
        url = f"{base}/shop/?orderby=popularity" if page == 1 else f"{base}/shop/page/{page}/?orderby=popularity"
        try:
            html = http_get(url, opener=opener, accept="text/html,*/*")
        except Exception:
            if slugs:
                break
            raise
        batch = parse_woo_slugs(html)
        new = [s for s in batch if norm_key(s) not in seen]
        if not new:
            break
        for slug in new:
            seen.add(norm_key(slug))
            slugs.append(slug)
        if want and want.issubset(seen):
            break
        time.sleep(0.3)
    if not slugs:
        raise ValueError("no product slugs on popularity listing")
    return slugs, "woo-html-popularity"


def fetch_clicks(token, opener=None, url=CLICKS_URL):
    token = (token or "").strip()
    if not token:
        return {}, {"ok": False, "reason": "CLICKS_TOKEN not set", "days": 30, "total": 0}
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(
        f"{url}?days=30",
        headers={"Authorization": "Bearer " + token, "Accept": "application/json", "User-Agent": UA},
    )
    try:
        with opener(req, timeout=TIMEOUT) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
    except urllib.error.HTTPError as e:
        return {}, {"ok": False, "reason": f"HTTP {e.code}", "days": 30, "total": 0}
    except (urllib.error.URLError, TimeoutError, OSError, ValueError, json.JSONDecodeError) as e:
        return {}, {"ok": False, "reason": type(e).__name__, "days": 30, "total": 0}
    by_miner = {}
    for row in data.get("by_miner") or []:
        mid = row.get("model")
        if mid:
            by_miner[mid] = int(row.get("clicks") or 0)
    return by_miner, {"ok": True, "reason": None, "days": int(data.get("days") or 30),
                      "total": int(data.get("total") or 0), "from": data.get("from"), "to": data.get("to")}


def stocking_from_latest(latest):
    offers = latest.get("offers") or []
    models = latest.get("models") or {}
    out = {}
    for mid in models:
        mine = [o for o in offers if o.get("model") == mid]
        if not mine:
            continue
        sellers = {o["seller"] for o in mine}
        in_stock = {o["seller"] for o in mine if o.get("stock_status") == "in_stock"}
        out[mid] = {
            "shops_in_stock": len(in_stock),
            "sellers": len(sellers),
            "stocking": len(in_stock) * 10 + len(sellers) * 3,
            "live_tracked": mid not in NOINDEX_MODELS,
        }
    return out


def collect_shop_ranks(opener=None, shopify_shops=None, woo_shops=None):
    shopify_shops = SHOPIFY_HTML_SHOPS if shopify_shops is None else shopify_shops
    woo_shops = WOO_SHOPS if woo_shops is None else woo_shops
    shops = {}
    ranks_by_shop = {}
    for sid, cfg in shopify_shops.items():
        try:
            handles = fetch_shopify_best_selling(cfg["base"], headers=cfg.get("headers"), opener=opener)
            ranks = ranks_from_keys(handles, shopify_handle_map(cfg["map"]))
            ranks_by_shop[sid] = ranks
            shops[sid] = {"ok": True, "method": "shopify-html-best-selling",
                          "products": len(handles), "matched": len(ranks), "error": None}
        except Exception as e:
            shops[sid] = {"ok": False, "method": "shopify-html-best-selling",
                          "products": 0, "matched": 0, "error": f"{type(e).__name__}: {e}"}
    for sid, cfg in woo_shops.items():
        keymap = woo_slug_map(cfg["map"])
        try:
            slugs, method = fetch_woo_popularity(cfg["base"], opener=opener, want_slugs=list(keymap))
            ranks = ranks_from_keys(slugs, keymap)
            ranks_by_shop[sid] = ranks
            shops[sid] = {"ok": True, "method": method, "products": len(slugs),
                          "matched": len(ranks), "error": None}
        except Exception as e:
            shops[sid] = {"ok": False, "method": "woo-popularity",
                          "products": 0, "matched": 0, "error": f"{type(e).__name__}: {e}"}
    for sid, reason in SKIPPED_SHOPS.items():
        shops[sid] = {"ok": False, "method": "skipped", "products": 0, "matched": 0, "error": reason}
    return shops, ranks_by_shop


def score_models(stocking, ranks_by_shop, clicks):
    models = {}
    for mid, stock in stocking.items():
        shop_points = 0
        ranks = {}
        for sid, shop_ranks in ranks_by_shop.items():
            rec = shop_ranks.get(mid)
            if rec:
                shop_points += rec["points"]
                ranks[sid] = rec
        click_n = int(clicks.get(mid) or 0)
        click_points = click_n * 2
        score = shop_points + click_points + stock["stocking"]
        models[mid] = {
            "score": score,
            "best_selling": shop_points,
            "clicks": click_points,
            "click_count": click_n,
            "stocking": stock["stocking"],
            "shops_in_stock": stock["shops_in_stock"],
            "sellers": stock["sellers"],
            "ranks": ranks,
        }
    return models


def build_store(latest, shops, ranks_by_shop, clicks, click_status, day=None, now=None):
    stocking = stocking_from_latest(latest)
    models = score_models(stocking, ranks_by_shop, clicks)
    ranked = sorted(models, key=lambda m: (-models[m]["score"], m))
    return {
        "updated_at": now or now_utc(),
        "date_et": day or today_et(),
        "formula": FORMULA,
        "shops": shops,
        "clicks": click_status,
        "ranked": ranked,
        "models": models,
    }


def run(argv=None, *, opener=None, out_path=OUT_PATH, latest_path=LATEST_PATH,
        now=None, token=None, shopify_shops=None, woo_shops=None):
    p = argparse.ArgumentParser(description="Refresh daily miner demand scores.")
    p.add_argument("--force", action="store_true")
    a = p.parse_args(argv)
    day = today_et(now)
    existing = load_json(out_path, {})
    if not a.force and already_fresh(existing, day):
        print(f"fetch_popularity: already updated for {day}; nothing to do")
        return 0

    latest = load_json(latest_path, {})
    if not latest.get("models"):
        print("fetch_popularity: data/latest.json missing; keeping last popularity.json")
        return 0

    shops, ranks_by_shop = collect_shop_ranks(opener=opener, shopify_shops=shopify_shops, woo_shops=woo_shops)
    for sid, rec in shops.items():
        if rec.get("method") == "skipped":
            print(f"fetch_popularity: {sid} skipped ({rec.get('error')})")
        elif rec.get("ok"):
            print(f"fetch_popularity: {sid} ok ({rec['matched']} mapped models)")
        else:
            print(f"fetch_popularity: {sid} skipped ({rec.get('error')})")

    token = os.environ.get("CLICKS_TOKEN", "") if token is None else token
    clicks, click_status = fetch_clicks(token, opener=opener)
    if click_status.get("ok"):
        print(f"fetch_popularity: clicks ok ({click_status.get('total', 0)} in {click_status.get('days')} days)")
    else:
        print(f"fetch_popularity: clicks skipped ({click_status.get('reason')})")

    shop_ok = any(rec.get("ok") for rec in shops.values())
    clicks_ok = bool(click_status.get("ok"))
    if not shop_ok and not clicks_ok and existing.get("models"):
        print("fetch_popularity: all external fetches failed; keeping last popularity.json")
        return 0

    store = build_store(latest, shops, ranks_by_shop, clicks, click_status, day=day,
                        now=(now or datetime.now(timezone.utc)).strftime("%Y-%m-%dT%H:%M:%SZ") if now else None)
    save_json(out_path, store)
    top = store["ranked"][:5]
    print("fetch_popularity: wrote", out_path, "top:", ", ".join(top) or "(none)")
    return 0


def main():
    try:
        return run()
    except Exception as e:
        print(f"fetch_popularity: unexpected error ({type(e).__name__}: {e}); keeping last popularity.json")
        return 0


if __name__ == "__main__":
    sys.exit(main())
