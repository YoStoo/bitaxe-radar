#!/usr/bin/env python3
"""Print outbound shop-click totals from the Worker. Stdlib only.

  CLICKS_TOKEN=... python3 scripts/clicks.py
  CLICKS_TOKEN=... python3 scripts/clicks.py --days 30

The token is a Worker secret (`wrangler secret put CLICKS_TOKEN`). Never commit it.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request

DEFAULT_URL = "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/clicks"


def fetch(url, token, days):
    req = urllib.request.Request(
        f"{url}?days={days}",
        headers={"Authorization": "Bearer " + token, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        body = e.read().decode(errors="replace")
        sys.exit(f"Worker returned {e.code}: {body}")
    except urllib.error.URLError as e:
        sys.exit(f"Could not reach the Worker: {e.reason}")


def table(title, rows, key):
    print(title)
    if not rows:
        print("  (none)")
        print()
        return
    width = max(len(str(r[key])) for r in rows)
    for r in rows:
        extra = ""
        if "affiliate_clicks" in r:
            extra = f"  ({r['affiliate_clicks']} affiliate)"
        print(f"  {str(r[key]):<{width}}  {r['clicks']}{extra}")
    print()


def main():
    p = argparse.ArgumentParser(description="Print Bitaxe Radar shop-click totals.")
    p.add_argument("--days", type=int, choices=(7, 30), default=7)
    p.add_argument("--url", default=os.environ.get("CLICKS_URL", DEFAULT_URL))
    a = p.parse_args()
    token = os.environ.get("CLICKS_TOKEN", "").strip()
    if not token:
        sys.exit("Set CLICKS_TOKEN to the Worker secret (do not put it in the repo).")
    data = fetch(a.url, token, a.days)
    print(f"Shop clicks, last {data['days']} days ({data['from']} to {data['to']} UTC)")
    print(f"Total: {data['total']}")
    print()
    table("By shop", data.get("by_shop") or [], "shop")
    table("By miner", data.get("by_miner") or [], "model")
    table("By page", data.get("by_page") or [], "page")
    table("By day", data.get("by_day") or [], "day")


if __name__ == "__main__":
    main()
