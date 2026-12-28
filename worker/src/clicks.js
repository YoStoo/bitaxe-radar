// Outbound shop-click counts. Privacy: no cookies, no IPs, no user agents, no personal data.
// We store daily totals only: shop id, miner id (when known), page path, affiliate flag, UTC date.
//
//   POST /click   fire-and-forget from the site (sendBeacon). Body: {shop, model?, page, affiliate}
//   GET  /clicks  owner read path. Authorization: Bearer <CLICKS_TOKEN>
//
// Storage: D1 (CLICKS_DB). Free-tier D1 allows far more writes than KV (KV free is 1,000 writes/day).
// Secret: CLICKS_TOKEN (never commit it). Binding: CLICKS_DB.

export const KNOWN_SHOPS = [
  "bitcoinmerch", "solosatoshi", "bitaxede", "powermining", "altair",
  "heatbit", "braiins", "dtv", "futurebit", "nmminer", "dcentral", "projecthash",
];
const SHOP_SET = new Set(KNOWN_SHOPS);
const MODEL_RE = /^[a-z0-9][a-z0-9-]{0,62}$/;
const PAGE_RE = /^\/[A-Za-z0-9._~\/-]{0,180}$/;
const MAX_BODY = 500;
// One line on purpose: D1's exec() splits input on newlines, so a multi-line statement fails.
const SCHEMA = "CREATE TABLE IF NOT EXISTS clicks (day TEXT NOT NULL, shop TEXT NOT NULL, model TEXT NOT NULL, page TEXT NOT NULL, affiliate INTEGER NOT NULL, n INTEGER NOT NULL, PRIMARY KEY (day, shop, model, page, affiliate))";

let schemaReady = false;

export function utcDay(now = new Date()) {
  return now.toISOString().slice(0, 10);
}

export function parseClick(input) {
  if (!input || typeof input !== "object") return { error: "Send JSON." };
  const shop = String(input.shop || "").trim().toLowerCase();
  if (!SHOP_SET.has(shop)) return { error: "Unknown shop." };
  let model = input.model == null ? "" : String(input.model).trim().toLowerCase();
  if (model && !MODEL_RE.test(model)) return { error: "Bad miner id." };
  let page = String(input.page || "").trim();
  const cut = page.search(/[?#]/);
  if (cut !== -1) page = page.slice(0, cut);
  if (!page.startsWith("/")) page = "/" + page;
  if (page.length > 1 && page.endsWith("/")) { /* keep trailing slash: site paths use it */ }
  if (!PAGE_RE.test(page) || page.includes("//")) return { error: "Bad page path." };
  const affiliate = input.affiliate === true || input.affiliate === 1 || input.affiliate === "1" ? 1 : 0;
  return { shop, model, page, affiliate };
}

function tokensEqual(a, b) {
  if (typeof a !== "string" || typeof b !== "string" || !a || a.length !== b.length) return false;
  let x = 0;
  for (let i = 0; i < a.length; i++) x |= a.charCodeAt(i) ^ b.charCodeAt(i);
  return x === 0;
}

function bearer(request) {
  const h = request.headers.get("Authorization") || "";
  const m = /^Bearer\s+(\S+)$/i.exec(h);
  return m ? m[1] : "";
}

async function readClickBody(request) {
  const raw = await request.text();
  if (!raw || raw.length > MAX_BODY) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

async function ensureSchema(db) {
  if (schemaReady) return;
  await db.exec(SCHEMA);
  schemaReady = true;
}

export function resetClickSchemaFlag() { schemaReady = false; }

export async function recordClick(db, click, day = utcDay()) {
  await ensureSchema(db);
  await db.prepare(
    `INSERT INTO clicks (day, shop, model, page, affiliate, n) VALUES (?, ?, ?, ?, ?, 1)
     ON CONFLICT(day, shop, model, page, affiliate) DO UPDATE SET n = n + 1`
  ).bind(day, click.shop, click.model, click.page, click.affiliate).run();
}

function daysAgo(n, now = new Date()) {
  const d = new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth(), now.getUTCDate()));
  d.setUTCDate(d.getUTCDate() - (n - 1));
  return d.toISOString().slice(0, 10);
}

async function grouped(db, sql, fromDay) {
  const { results } = await db.prepare(sql).bind(fromDay).all();
  return results || [];
}

export async function clickReport(db, days, now = new Date()) {
  await ensureSchema(db);
  const from = daysAgo(days, now);
  const to = utcDay(now);
  const byShop = await grouped(db,
    `SELECT shop, SUM(n) AS clicks, SUM(CASE WHEN affiliate = 1 THEN n ELSE 0 END) AS affiliate_clicks
     FROM clicks WHERE day >= ? GROUP BY shop ORDER BY clicks DESC, shop`, from);
  const byMiner = await grouped(db,
    `SELECT model, SUM(n) AS clicks FROM clicks WHERE day >= ? AND model != '' GROUP BY model ORDER BY clicks DESC, model`, from);
  const byPage = await grouped(db,
    `SELECT page, SUM(n) AS clicks FROM clicks WHERE day >= ? GROUP BY page ORDER BY clicks DESC, page`, from);
  const byDay = await grouped(db,
    `SELECT day, SUM(n) AS clicks FROM clicks WHERE day >= ? GROUP BY day ORDER BY day`, from);
  const totalRow = await db.prepare(`SELECT COALESCE(SUM(n), 0) AS clicks FROM clicks WHERE day >= ?`).bind(from).first();
  return {
    days, from, to,
    total: Number(totalRow && totalRow.clicks) || 0,
    by_shop: byShop.map((r) => ({ shop: r.shop, clicks: Number(r.clicks), affiliate_clicks: Number(r.affiliate_clicks) })),
    by_miner: byMiner.map((r) => ({ model: r.model, clicks: Number(r.clicks) })),
    by_page: byPage.map((r) => ({ page: r.page, clicks: Number(r.clicks) })),
    by_day: byDay.map((r) => ({ day: r.day, clicks: Number(r.clicks) })),
  };
}

export async function handleClickPost(request, env, json, corsHeaders) {
  if (!env.CLICKS_DB) return json({ ok: false, error: "Click counts are not set up." }, 503, request);
  if (env.CLICK_RATE_LIMITER) {
    // IP is used only as the rate-limit key. It is never written to D1.
    const { success } = await env.CLICK_RATE_LIMITER.limit({ key: "click:" + (request.headers.get("CF-Connecting-IP") || "unknown") });
    if (!success) return json({ ok: false, error: "Too many clicks." }, 429, request);
  }
  const input = await readClickBody(request);
  const v = parseClick(input);
  if (v.error) return json({ ok: false, error: v.error }, 400, request);
  try {
    await recordClick(env.CLICKS_DB, v);
  } catch (e) {
    console.error("click write failed", e && e.message || e);
    return json({ ok: false, error: "Could not record click." }, 502, request);
  }
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store", ...(corsHeaders ? corsHeaders(request) : {}) } });
}

export async function handleClicksGet(request, env, json) {
  if (!env.CLICKS_TOKEN) return json({ ok: false, error: "Click reports are not set up." }, 503, request);
  if (!tokensEqual(bearer(request), env.CLICKS_TOKEN)) return json({ ok: false, error: "Unauthorized." }, 401, request);
  if (!env.CLICKS_DB) return json({ ok: false, error: "Click counts are not set up." }, 503, request);
  const url = new URL(request.url);
  let days = Number(url.searchParams.get("days") || "7");
  if (days !== 7 && days !== 30) days = 7;
  try {
    return json(await clickReport(env.CLICKS_DB, days), 200, request);
  } catch (e) {
    console.error("click report failed", e && e.message || e);
    return json({ ok: false, error: "Could not read clicks." }, 502, request);
  }
}
