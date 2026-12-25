# Shop click counts, explained simply

**One line:** When someone clicks a shop link on Bitaxe Radar, the browser sends a tiny ping to our Cloudflare Worker. We add one to a daily total. That tells us whether "no sales" means nobody clicked, or people clicked and did not buy.

Merging this to `main` updates the website on the next GitHub Pages deploy. It does **not** deploy the Worker. Click counts stay at zero until the Worker steps below are done.

## What is stored

Each click adds to a daily row with:

- shop id (for example `solosatoshi`)
- miner id when the button is for one miner (empty for a shop home-page link)
- the page path it was clicked from (for example `/models/bitaxe-gamma/`)
- whether the link was an affiliate link
- the UTC date

Nothing else. No cookies, no IP addresses, no user agents, no names or emails.

Cloudflare's rate limiter uses the visitor IP as a short-lived key so one machine cannot flood the counter. That IP is not written to the click database.

## What the visitor sees

Shop links stay normal links. If JavaScript is off, or the ping fails, the shop page still opens. The click is just not counted.

The ping uses `navigator.sendBeacon` (or `fetch` with `keepalive` as a fallback), so the browser does not wait for our Worker before leaving the site.

## How to read the counts

The Worker exposes a token-protected report:

```bash
# last 7 days (default). Use --days 30 for a month.
CLICKS_TOKEN=... python3 scripts/clicks.py
CLICKS_TOKEN=... python3 scripts/clicks.py --days 30
```

The script prints totals by shop, by miner, by page, and by day.

Same data as JSON:

```bash
curl -sS -H "Authorization: Bearer $CLICKS_TOKEN" \
  "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/clicks?days=7"
```

`days` may be `7` or `30`. Any other value is treated as 7.

Keep `CLICKS_TOKEN` out of the repo, out of chat, and out of the website. It lives only as a Worker secret.

## Deploy steps (Worker)

The production Worker is `bitaxe-radar-alerts` at `https://bitaxe-radar-alerts.bitaxeradar.workers.dev`. Do these once, from `worker/`, after this change is on the branch you want live:

1. Create the free D1 database and copy the `database_id` it prints:

   ```bash
   cd worker
   npx wrangler d1 create bitaxe-radar-clicks
   ```

2. Paste that id into `worker/wrangler.toml` in place of `00000000-0000-0000-0000-000000000000` (the `CLICKS_DB` binding).

3. Set the owner token (save the value somewhere safe):

   ```bash
   openssl rand -hex 32
   npx wrangler secret put CLICKS_TOKEN
   ```

4. Deploy the Worker:

   ```bash
   npx wrangler deploy
   ```

5. Confirm the route is up (this should be 401 without the token):

   ```bash
   curl -sS -o /dev/null -w "%{http_code}\n" \
     https://bitaxe-radar-alerts.bitaxeradar.workers.dev/clicks
   ```

6. After the site is rebuilt and GitHub Pages has the new HTML and `clicks.js`, click a shop button, then run `scripts/clicks.py`.

The Worker creates the `clicks` table on the first accepted ping. No separate migration is required.

Until steps 1–4 are done, shop links still work. The ping gets an error and the count stays empty.

## Abuse guards

- `POST /click` only accepts requests whose `Origin` is `https://bitaxeradar.com`, `https://www.bitaxeradar.com`, or `https://yostoo.github.io`.
- Shop ids must be on the known shop list.
- A per-visitor rate limit (30 clicks a minute) sits in front of the write.
- The read path needs `Authorization: Bearer` plus `CLICKS_TOKEN`.

These guards stop casual spam. They are not a lock against someone who fakes the Origin header.

## Why D1

Cloudflare KV on the free plan allows about 1,000 writes a day. A click counter can pass that. D1's free tier allows far more writes, and SQL makes the 7-day and 30-day totals easy.
