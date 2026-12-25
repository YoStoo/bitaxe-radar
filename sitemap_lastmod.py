"""Sitemap lastmod from a content fingerprint, not the 6-hourly price-refresh timestamp.

Each indexable page stores a hash of its HTML with clock times and calendar-day stamps removed.
When that hash is unchanged, lastmod stays the previous date. When prices, stock, or copy change,
lastmod becomes the build day. State lives in data/sitemap_state.json so the collect job can commit it.
"""
import hashlib
import json
import re
from pathlib import Path

STATE_NAME = "sitemap_state.json"

_VOLATILE = (
    (re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z"), "TS"),
    (re.compile(r"\b(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}, \d{4} \d{1,2}:\d{2} [AP]M ET\b"), "WHEN"),
    (re.compile(r"\((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}\)"), "(DAY)"),
    (re.compile(r"\bUpdated (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) \d{1,2}\b"), "Updated DAY"),
    (re.compile(r'datetime="[^"]+"'), 'datetime="TS"'),
    (re.compile(r"checked [^<]{0,40}"), "checked WHEN"),
)


def fingerprint(html):
    text = html
    for rx, repl in _VOLATILE:
        text = rx.sub(repl, text)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_state(root):
    path = Path(root) / "data" / STATE_NAME
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text())
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def save_state(root, state, keep_paths):
    path = Path(root) / "data" / STATE_NAME
    trimmed = {p: state[p] for p in sorted(state) if p in keep_paths}
    path.write_text(json.dumps(trimmed, indent=2, sort_keys=True) + "\n")


def resolve(state, path, html, day, explicit=None):
    """Return YYYY-MM-DD lastmod and update state in place."""
    fp = fingerprint(html)
    prev = state.get(path) if isinstance(state.get(path), dict) else None
    if prev and prev.get("hash") == fp and prev.get("lastmod"):
        lastmod = str(prev["lastmod"])[:10]
    elif prev:
        lastmod = day
    elif explicit:
        lastmod = str(explicit)[:10]
    else:
        lastmod = day
    state[path] = {"hash": fp, "lastmod": lastmod}
    return lastmod
