#!/usr/bin/env python3
"""Fetch public Bitcoin-mining RSS items and, at most once a day, add one original recap.

  python3 scripts/fetch_news.py            # write data/news.json if a new post is added
  python3 scripts/fetch_news.py --dry-run  # print the candidate, write nothing

Never blocks collect-and-deploy: unreachable feeds, no new story, a missing
ANTHROPIC_API_KEY, or a Claude error all exit 0 and leave existing posts alone.
Standard library only. The Anthropic key is read from the environment and never printed.
"""
from __future__ import annotations

import argparse
import html as html_lib
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from deal_agent.claude import MODEL, Claude, ClaudeError  # noqa: E402

NEWS_PATH = ROOT / "data" / "news.json"
UA = "BitaxeRadar/1.0 (+https://bitaxeradar.com; mining news; read-only; contact@bitaxeradar.com)"
TIMEOUT = 20
ET_ZONE = ZoneInfo("America/New_York")
MAX_HEADLINE = 70
MIN_WORDS = 300
MAX_WORDS = 450

FEEDS = [
    ("Bitcoin Magazine", "https://bitcoinmagazine.com/.rss/full/"),
    ("Braiins Blog", "https://braiins.com/blog/rss.xml"),
    ("Cointelegraph Mining", "https://cointelegraph.com/rss/tag/mining"),
    ("The Block", "https://www.theblock.co/rss.xml"),
    ("Decrypt Mining", "https://decrypt.co/feed/tag/bitcoin-mining"),
]

MINING_RE = re.compile(
    r"\b(bitcoin mining|home min(?:e|ing|er)|solo min(?:e|ing|er)|hashrate|hash rate|"
    r"hashprice|mining difficulty|asic|bitaxe|stratum|mining pool|miner(?:s)?|"
    r"petahash|exahash|difficulty adjustment)\b",
    re.I,
)
SKIP_RE = re.compile(r"\b(zcash|ethereum|etf|nft|stablecoin)\b", re.I)

TIE_INS = {
    "/models/bitaxe-gamma/": "Bitaxe Gamma prices",
    "/models/avalon-nano-3s/": "Avalon Nano 3S prices",
    "/compare/": "Compare miners",
    "/solo-odds/": "Solo odds calculator",
    "/guides/solo-vs-pool-mining/": "Solo vs pool mining",
    "/guides/how-heater-miners-work/": "How heater miners work",
    "/guides/bitcoin-mining-heat-your-home/": "Mining to heat your home",
    "/guides/bitaxe-monitoring-apps/": "Bitaxe monitoring apps",
    "/guides/bitcoin-mining-pools/": "Which mining pool?",
    "/heat-calculator/": "Room heat calculator",
    "/miners/": "All miners",
}


def today_et(now=None):
    now = now or datetime.now(timezone.utc)
    return now.astimezone(ET_ZONE).date().isoformat()


def canonical_url(url):
    """Drop tracking query params so the same article is not published twice."""
    if not url:
        return ""
    parts = urlsplit(url.strip())
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_")]
    path = parts.path.rstrip("/") or "/"
    return urlunsplit((parts.scheme.lower(), parts.netloc.lower(), path, urlencode(query), ""))


def load_store(path=NEWS_PATH):
    if not path.exists():
        return {"updated_at": None, "posts": []}
    try:
        data = json.loads(path.read_text())
    except (OSError, ValueError):
        return {"updated_at": None, "posts": []}
    if not isinstance(data, dict):
        return {"updated_at": None, "posts": []}
    posts = data.get("posts") if isinstance(data.get("posts"), list) else []
    return {"updated_at": data.get("updated_at"), "posts": posts}


def published_urls(store):
    return {canonical_url(p.get("source_url") or "") for p in store.get("posts", []) if p.get("source_url")}


def already_posted_today(store, day=None):
    day = day or today_et()
    return any((p.get("date") or "") == day for p in store.get("posts", []))


def _text(el):
    if el is None:
        return ""
    raw = "".join(el.itertext()) if list(el) else (el.text or "")
    raw = html_lib.unescape(re.sub(r"<[^>]+>", " ", raw))
    return re.sub(r"\s+", " ", raw).strip()


def parse_feed(xml_bytes, source_name):
    """Return [{title, url, summary, published, source_name}, ...] from RSS or Atom."""
    try:
        root = ET.fromstring(xml_bytes)
    except ET.ParseError:
        return []
    items = []
    for item in root.findall(".//item"):
        title = _text(item.find("title"))
        link_el = item.find("link")
        url = _text(link_el) or (link_el.get("href") if link_el is not None else "")
        summary = _text(item.find("description"))
        published = _text(item.find("pubDate"))
        if title and url:
            items.append(dict(title=title, url=url, summary=summary, published=published, source_name=source_name))
    ns = {"a": "http://www.w3.org/2005/Atom"}
    for entry in root.findall("a:entry", ns) or root.findall(".//{http://www.w3.org/2005/Atom}entry"):
        title = _text(entry.find("a:title", ns) or entry.find("{http://www.w3.org/2005/Atom}title"))
        link_el = entry.find("a:link", ns) or entry.find("{http://www.w3.org/2005/Atom}link")
        url = ""
        if link_el is not None:
            url = link_el.get("href") or _text(link_el)
        summary = _text(entry.find("a:summary", ns) or entry.find("{http://www.w3.org/2005/Atom}summary")
                        or entry.find("{http://www.w3.org/2005/Atom}content"))
        published = _text(entry.find("a:updated", ns) or entry.find("{http://www.w3.org/2005/Atom}updated"))
        if title and url:
            items.append(dict(title=title, url=url, summary=summary, published=published, source_name=source_name))
    return items


def fetch_url(url, opener=None):
    opener = opener or urllib.request.urlopen
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/rss+xml, application/xml, text/xml, */*"})
    with opener(req, timeout=TIMEOUT) as r:
        return r.read()


def fetch_feeds(feeds=None, opener=None):
    """Fetch every feed. A failed feed is skipped; others still return."""
    feeds = FEEDS if feeds is None else feeds
    items, errors = [], []
    for name, url in feeds:
        try:
            raw = fetch_url(url, opener=opener)
            if not raw.lstrip().startswith(b"<"):
                errors.append(f"{name}: not XML")
                continue
            items.extend(parse_feed(raw, name))
        except (urllib.error.URLError, urllib.error.HTTPError, TimeoutError, OSError, ValueError) as e:
            errors.append(f"{name}: {type(e).__name__}")
    return items, errors


def is_relevant(item):
    blob = f"{item.get('title', '')} {item.get('summary', '')}"
    if SKIP_RE.search(item.get("title") or "") and not MINING_RE.search(item.get("title") or ""):
        return False
    return bool(MINING_RE.search(blob))


def parse_published(item):
    raw = item.get("published") or ""
    if not raw:
        return datetime.min.replace(tzinfo=timezone.utc)
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except (TypeError, ValueError, OverflowError):
        try:
            return datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            return datetime.min.replace(tzinfo=timezone.utc)


def pick_candidate(items, store):
    seen = published_urls(store)
    fresh = []
    for item in items:
        if not is_relevant(item):
            continue
        if canonical_url(item["url"]) in seen:
            continue
        fresh.append(item)
    fresh.sort(key=parse_published, reverse=True)
    return fresh[0] if fresh else None


def word_count(text):
    return len(re.findall(r"[A-Za-z0-9']+", text or ""))


def slugify(title, day):
    s = re.sub(r"[^a-z0-9]+", "-", (title or "").lower()).strip("-")
    s = re.sub(r"-{2,}", "-", s)[:60].strip("-")
    return s or f"mining-news-{day}"


def unique_slug(slug, store):
    existing = {p.get("slug") for p in store.get("posts", [])}
    if slug not in existing:
        return slug
    n = 2
    while f"{slug}-{n}" in existing:
        n += 1
    return f"{slug}-{n}"


def extract_json(text):
    text = (text or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        return json.loads(text)
    except ValueError:
        m = re.search(r"\{.*\}", text, re.S)
        if not m:
            return None
        try:
            return json.loads(m.group(0))
        except ValueError:
            return None


def claude_text(reply):
    parts = []
    for block in reply.get("content") or []:
        if isinstance(block, dict) and block.get("type") == "text":
            parts.append(block.get("text") or "")
    return "\n".join(parts).strip()


def write_prompt(item):
    ties = "\n".join(f"- {href}: {label}" for href, label in TIE_INS.items())
    return f"""You write short Bitaxe Radar news recaps for beginners who run or shop for home Bitcoin miners.

Source article (do not copy sentences from it):
Title: {item['title']}
URL: {item['url']}
Publisher: {item['source_name']}
Feed summary: {item.get('summary') or '(none)'}

Return ONLY a JSON object with these keys:
- headline: banner headline, 6 to 12 words, at most {MAX_HEADLINE} characters
- title: article title, plain English
- summary: one sentence for the news list
- body: array of 5 to 7 paragraphs, totaling {MIN_WORDS} to {MAX_WORDS} words, original wording, beginner-friendly
- tie_in: null, or an object with href, label, and text

Rules:
- Summarize the source. Cite the publisher by name. Do not invent numbers, quotes, or events.
- If a figure is not in the title or feed summary, omit it rather than guessing.
- tie_in is allowed ONLY when a Bitaxe Radar page is a natural next step. Otherwise use null. Never force a sales pitch.
- Allowed tie_in href values:
{ties}
- No markdown. No HTML. JSON only.
"""


def validate_draft(draft, item):
    errs = []
    if not isinstance(draft, dict):
        return ["draft is not an object"]
    headline = (draft.get("headline") or "").strip()
    title = (draft.get("title") or "").strip()
    summary = (draft.get("summary") or "").strip()
    body = draft.get("body")
    if not headline or len(headline) > MAX_HEADLINE:
        errs.append("headline missing or longer than 70 characters")
    words_h = word_count(headline)
    if words_h < 4 or words_h > 14:
        errs.append("headline should be a short phrase")
    if not title:
        errs.append("title missing")
    if not summary:
        errs.append("summary missing")
    if not isinstance(body, list) or not all(isinstance(p, str) and p.strip() for p in body):
        errs.append("body must be a list of paragraphs")
        return errs
    n = word_count(" ".join(body))
    if n < MIN_WORDS or n > MAX_WORDS:
        errs.append(f"body is {n} words; need {MIN_WORDS}-{MAX_WORDS}")
    blob = " ".join(body).lower()
    if item["url"] in blob:
        pass
    tie = draft.get("tie_in")
    if tie not in (None, "", {}):
        if not isinstance(tie, dict) or tie.get("href") not in TIE_INS:
            errs.append("tie_in href is not an allowed Bitaxe Radar page")
        elif not (tie.get("label") and tie.get("text")):
            errs.append("tie_in needs label and text")
    return errs


def draft_to_post(draft, item, store, day):
    tie = draft.get("tie_in") or None
    if tie in ("", {}):
        tie = None
    slug = unique_slug(slugify(draft.get("title") or item["title"], day), store)
    return {
        "slug": slug,
        "date": day,
        "headline": draft["headline"].strip(),
        "title": draft["title"].strip(),
        "summary": draft["summary"].strip(),
        "source_name": item["source_name"],
        "source_title": item["title"],
        "source_url": item["url"].split("?")[0] if "utm_" in item["url"] else item["url"],
        "body": [p.strip() for p in draft["body"]],
        "tie_in": None if not tie else {"href": tie["href"], "label": tie["label"].strip(), "text": tie["text"].strip()},
    }


def ask_claude(item, client):
    body = {
        "model": MODEL,
        "max_tokens": 1800,
        "temperature": 0.3,
        "messages": [{"role": "user", "content": write_prompt(item)}],
    }
    reply = client.call(body)
    return extract_json(claude_text(reply))


def save_store(store, path=NEWS_PATH):
    path.write_text(json.dumps(store, indent=2, ensure_ascii=False) + "\n")


def run(argv=None, *, client=None, opener=None, news_path=NEWS_PATH, now=None, feeds=None):
    p = argparse.ArgumentParser(description="Add at most one mining-news recap per day.")
    p.add_argument("--dry-run", action="store_true")
    a = p.parse_args(argv)
    day = today_et(now)
    store = load_store(news_path)

    if already_posted_today(store, day):
        print(f"fetch_news: already published a post for {day}; nothing to do")
        return 0

    items, errors = fetch_feeds(feeds=feeds, opener=opener)
    for err in errors:
        print(f"fetch_news: feed skipped ({err})")
    if not items:
        print("fetch_news: no RSS items; keeping existing posts")
        return 0

    candidate = pick_candidate(items, store)
    if not candidate:
        print("fetch_news: no new relevant mining story; keeping existing posts")
        return 0

    client = client if client is not None else Claude()
    if not getattr(client, "api_key", ""):
        print("fetch_news: ANTHROPIC_API_KEY not set; keeping existing posts")
        return 0

    try:
        draft = ask_claude(candidate, client)
    except ClaudeError as e:
        print(f"fetch_news: Claude unavailable ({e}); keeping existing posts")
        return 0
    except Exception as e:
        print(f"fetch_news: Claude call failed ({type(e).__name__}); keeping existing posts")
        return 0

    problems = validate_draft(draft, candidate)
    if problems:
        print("fetch_news: draft failed checks: " + "; ".join(problems))
        return 0

    post = draft_to_post(draft, candidate, store, day)
    if a.dry_run:
        print(json.dumps(post, indent=2, ensure_ascii=False))
        return 0

    store["posts"] = [post] + [x for x in store.get("posts", []) if x.get("slug") != post["slug"]]
    store["updated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    save_store(store, news_path)
    print(f"fetch_news: published {post['slug']} from {post['source_url']}")
    return 0


def main():
    try:
        return run()
    except Exception as e:
        print(f"fetch_news: unexpected error ({type(e).__name__}: {e}); keeping existing posts")
        return 0


if __name__ == "__main__":
    sys.exit(main())
