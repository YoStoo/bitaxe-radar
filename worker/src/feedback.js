// Visitor feedback. Privacy: no cookies, no IPs, no user agents, no personal data.
// We store helpful (yes/no), page path, optional comment (max 500), and created_at.
//
//   POST /feedback   {helpful, page, comment?}
//   GET  /feedback   owner read path. Authorization: Bearer <CLICKS_TOKEN>
//
// Storage: same D1 database as clicks (CLICKS_DB).

const PAGE_RE = /^\/[A-Za-z0-9._~\/-]{0,180}$/;
const MAX_BODY = 800;
const MAX_COMMENT = 500;
const SCHEMA = "CREATE TABLE IF NOT EXISTS feedback (id INTEGER PRIMARY KEY AUTOINCREMENT, helpful INTEGER NOT NULL, page TEXT NOT NULL, comment TEXT NOT NULL, created_at TEXT NOT NULL)";

let schemaReady = false;

export function parseFeedback(input) {
  if (!input || typeof input !== "object") return { error: "Send JSON." };
  if (typeof input.helpful !== "boolean" && input.helpful !== 0 && input.helpful !== 1 && input.helpful !== "0" && input.helpful !== "1") {
    return { error: "helpful must be true or false." };
  }
  const helpful = input.helpful === true || input.helpful === 1 || input.helpful === "1" ? 1 : 0;
  let page = String(input.page || "").trim();
  const cut = page.search(/[?#]/);
  if (cut !== -1) page = page.slice(0, cut);
  if (!page.startsWith("/")) page = "/" + page;
  if (!PAGE_RE.test(page) || page.includes("//")) return { error: "Bad page path." };
  let comment = input.comment == null ? "" : String(input.comment);
  if (comment.length > MAX_COMMENT) return { error: "Comment is too long." };
  return { helpful, page, comment };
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

async function readBody(request) {
  const raw = await request.text();
  if (!raw || raw.length > MAX_BODY) return null;
  try { return JSON.parse(raw); } catch { return null; }
}

async function ensureSchema(db) {
  if (schemaReady) return;
  await db.exec(SCHEMA);
  schemaReady = true;
}

export function resetFeedbackSchemaFlag() { schemaReady = false; }

export async function recordFeedback(db, row, now = new Date()) {
  await ensureSchema(db);
  const created = now.toISOString();
  await db.prepare(
    "INSERT INTO feedback (helpful, page, comment, created_at) VALUES (?, ?, ?, ?)"
  ).bind(row.helpful, row.page, row.comment, created).run();
  return created;
}

export async function feedbackReport(db, limit = 50) {
  await ensureSchema(db);
  const counts = await db.prepare(
    "SELECT SUM(CASE WHEN helpful = 1 THEN 1 ELSE 0 END) AS helpful, SUM(CASE WHEN helpful = 0 THEN 1 ELSE 0 END) AS not_helpful, COUNT(*) AS total FROM feedback"
  ).first();
  const { results } = await db.prepare(
    "SELECT helpful, page, comment, created_at FROM feedback ORDER BY id DESC LIMIT ?"
  ).bind(limit).all();
  return {
    helpful: Number(counts && counts.helpful) || 0,
    not_helpful: Number(counts && counts.not_helpful) || 0,
    total: Number(counts && counts.total) || 0,
    recent: (results || []).map((r) => ({
      helpful: !!r.helpful,
      page: r.page,
      comment: r.comment,
      created_at: r.created_at,
    })),
  };
}

export async function handleFeedbackPost(request, env, json, corsHeaders) {
  if (!env.CLICKS_DB) return json({ ok: false, error: "Feedback is not set up." }, 503, request);
  if (env.CLICK_RATE_LIMITER) {
    const { success } = await env.CLICK_RATE_LIMITER.limit({ key: "feedback:" + (request.headers.get("CF-Connecting-IP") || "unknown") });
    if (!success) return json({ ok: false, error: "Too many submissions." }, 429, request);
  }
  const input = await readBody(request);
  const v = parseFeedback(input);
  if (v.error) return json({ ok: false, error: v.error }, 400, request);
  try {
    await recordFeedback(env.CLICKS_DB, v);
  } catch (e) {
    console.error("feedback write failed", e && e.message || e);
    return json({ ok: false, error: "Could not record feedback." }, 502, request);
  }
  return new Response(null, { status: 204, headers: { "Cache-Control": "no-store", ...(corsHeaders ? corsHeaders(request) : {}) } });
}

export async function handleFeedbackGet(request, env, json) {
  if (!env.CLICKS_TOKEN) return json({ ok: false, error: "Feedback reports are not set up." }, 503, request);
  if (!tokensEqual(bearer(request), env.CLICKS_TOKEN)) return json({ ok: false, error: "Unauthorized." }, 401, request);
  if (!env.CLICKS_DB) return json({ ok: false, error: "Feedback is not set up." }, 503, request);
  try {
    return json(await feedbackReport(env.CLICKS_DB), 200, request);
  } catch (e) {
    console.error("feedback report failed", e && e.message || e);
    return json({ ok: false, error: "Could not read feedback." }, 502, request);
  }
}
