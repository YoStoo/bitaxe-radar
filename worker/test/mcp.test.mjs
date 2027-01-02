// Run: node test/mcp.test.mjs
// MCP protocol tests. No network and no Claude key: data.js and prices.db are fakes, same as the other Worker tests.
import assert from "node:assert/strict";
import { execFileSync, spawn } from "node:child_process";
import { fileURLToPath } from "node:url";
import worker from "../src/index.js";
import { TOOLS } from "../src/tools.js";
import { HISTORY_TOOL } from "../src/history.js";
import { SEARCH_GUIDES_TOOL } from "../src/rag.js";
import {
  handleMcp, MCP_MAX_BODY_BYTES, MCP_PROTOCOL_VERSION, MCP_SERVER_NAME, SUPPORTED_PROTOCOL_VERSIONS, _resetMcpLimits,
} from "../src/mcp.js";
import { _resetPricesDb } from "../src/history.js";
import { openDbNode, sqlToBytes } from "./sqlite-node.mjs";

const realFetch = globalThis.fetch;
const COLLECTOR = fileURLToPath(new URL("../../collector", import.meta.url));
const STDIO = fileURLToPath(new URL("../scripts/mcp_stdio.mjs", import.meta.url));

const LATEST = {
  generated_at: "2026-11-10T12:00:00Z",
  fx: { EUR_USD: 1.1 },
  models: {
    "bitaxe-gamma": { name: "Bitaxe Gamma (601/602)", chip: "BM1370", hashrate_ths: 1.2, watts: 18 },
    "bitaxe-gamma-duo": { name: "Bitaxe Gamma Duo (650)", chip: "BM1370", hashrate_ths: 2.4, watts: 36 },
    "nerdqaxe-pp": { name: "NerdQaxe++ (4.8 TH/s)", chip: "BM1370", hashrate_ths: 4.8, watts: 72 },
    "avalon-q": { name: "Canaan Avalon Q (90 TH/s)", maker: "Canaan", hashrate_ths: 90, watts: 1674 },
  },
  sellers: { shopa: { name: "Shop A", currency: "USD" }, shopb: { name: "Shop B", currency: "EUR" } },
  offers: [
    // No checked_at: the price database stores history from HISTORY below, not these live rows.
    // url is in the catalog on purpose, and the tool result must not echo it.
    { id: "shopa:bitaxe-gamma", model: "bitaxe-gamma", seller: "shopa", price: 99, currency: "USD", price_usd_approx: 99, in_stock: true, stale: false, url: "https://shop.example/secret" },
    { id: "shopb:bitaxe-gamma", model: "bitaxe-gamma", seller: "shopb", price: 67, currency: "USD", price_usd_approx: 67, in_stock: true, stale: false },
    { id: "shopa:bitaxe-gamma-duo", model: "bitaxe-gamma-duo", seller: "shopa", price: 199, currency: "USD", price_usd_approx: 199, in_stock: true, stale: false },
    { id: "shopa:nerdqaxe-pp", model: "nerdqaxe-pp", seller: "shopa", price: 340, currency: "USD", price_usd_approx: 340, in_stock: true, stale: false },
    { id: "shopb:avalon-q", model: "avalon-q", seller: "shopb", price: 1398, currency: "USD", price_usd_approx: 1398, in_stock: true, stale: false },
  ],
};
// Same shape as history.test.mjs: Gamma $120 on Oct 11 -> $67 on Oct 21 -> $99 on Nov 10.
const HISTORY = {
  "shopa:bitaxe-gamma": [
    { t: "2026-10-11T10:00:00Z", price: 120, currency: "USD", in_stock: true },
    { t: "2026-10-21T10:00:00Z", price: 67, currency: "USD", in_stock: true },
    { t: "2026-11-10T12:00:00Z", price: 99, currency: "USD", in_stock: true },
  ],
};
const py = `
import sys, json; sys.path.insert(0, ${JSON.stringify(COLLECTOR)})
import price_db as P
latest, history = json.loads(sys.argv[1]), json.loads(sys.argv[2])
con = P.connect(P.Path("/nonexistent.sql"))
P.upsert_catalog(con, latest); P.add_history(con, history, latest["fx"]); P.add_latest(con, latest)
sys.stdout.write(P.dump_text(con))`;
const dump = execFileSync("python3", ["-c", py, JSON.stringify(LATEST), JSON.stringify(HISTORY)]).toString();
const bytes = await sqlToBytes(dump);
const db = await openDbNode(bytes);
const DATA_JS = "window.RADAR = " + JSON.stringify({ latest: LATEST, history: {} }) + ";";

const fetches = [];
globalThis.fetch = async (url) => {
  const u = new URL(url);
  fetches.push(u.pathname);
  if (u.pathname === "/data.js") return new Response(DATA_JS);
  if (u.pathname === "/prices.db") return new Response(bytes);
  throw new Error("unexpected fetch " + url);
};

const ACCEPT = "application/json, text/event-stream";
const baseEnv = { SITE_URL: "https://bitaxeradar.com", MCP_MEMORY_LIMIT: "0" };
const initParams = { protocolVersion: MCP_PROTOCOL_VERSION, capabilities: {}, clientInfo: { name: "test", version: "0" } };

function rpc(method, params, id = 1) {
  const msg = { jsonrpc: "2.0", method };
  if (id !== undefined) msg.id = id;
  if (params !== undefined) msg.params = params;
  return msg;
}
async function post(message, env = baseEnv, extra = {}) {
  const headers = { "Content-Type": "application/json", Accept: ACCEPT, ...(extra.headers || {}) };
  if (extra.noAccept) delete headers.Accept;
  const method = extra.method || "POST";
  const init = { method, headers };
  if (method !== "GET" && method !== "HEAD" && method !== "OPTIONS") {
    init.body = extra.rawBody != null ? extra.rawBody : JSON.stringify(message);
  }
  const req = new Request(extra.url || "https://radar.example/mcp", init);
  const res = extra.viaWorker ? await worker.fetch(req, env) : await handleMcp(req, env, extra.deps || { openDb: openDbNode });
  const text = await res.text();
  return { status: res.status, text, body: text ? JSON.parse(text) : null, headers: res.headers };
}
function toolText(body) {
  const result = body.result;
  assert.equal(result.content.length, 1);
  assert.equal(result.content[0].type, "text");
  return JSON.parse(result.content[0].text);
}

// ---------- initialize, ping, notifications ----------
{
  const res = await post(rpc("initialize", initParams));
  assert.equal(res.status, 200);
  assert.equal(res.body.jsonrpc, "2.0");
  assert.equal(res.body.id, 1);
  assert.equal(res.body.result.protocolVersion, MCP_PROTOCOL_VERSION);
  assert.equal(res.body.result.capabilities.tools.listChanged, false);
  assert.equal(res.body.result.serverInfo.name, MCP_SERVER_NAME);
  assert.equal(res.body.result.serverInfo.title, "Bitaxe Radar");
  assert.match(res.body.result.instructions, /read-only/i);
  assert.equal(res.headers.get("MCP-Protocol-Version"), MCP_PROTOCOL_VERSION);
  assert.equal(res.headers.get("Cache-Control"), "no-store");
  assert.equal(res.headers.get("Access-Control-Allow-Origin"), "*");
  assert.equal(res.headers.get("Access-Control-Allow-Credentials"), null);

  const old = await post(rpc("initialize", { ...initParams, protocolVersion: "2025-03-26" }));
  assert.equal(old.body.result.protocolVersion, "2025-03-26");
  const future = await post(rpc("initialize", { ...initParams, protocolVersion: "2099-01-01" }));
  assert.equal(future.body.result.protocolVersion, MCP_PROTOCOL_VERSION, "unknown client version: server offers its newest");
  assert.ok(SUPPORTED_PROTOCOL_VERSIONS.includes("2025-06-18"));

  const missing = await post(rpc("initialize", { capabilities: {} }));
  assert.equal(missing.status, 200);
  assert.equal(missing.body.error.code, -32602);
  const badClient = await post(rpc("initialize", { protocolVersion: MCP_PROTOCOL_VERSION, clientInfo: "nope" }));
  assert.equal(badClient.body.error.code, -32602);

  const noted = await post({ jsonrpc: "2.0", method: "notifications/initialized" });
  assert.equal(noted.status, 202);
  assert.equal(noted.text, "");
  const ping = await post(rpc("ping", undefined, "abc"));
  assert.equal(ping.status, 200);
  assert.equal(ping.body.id, "abc");
  assert.deepEqual(ping.body.result, {});
  const legacy = await post(rpc("initialized", undefined, 7));
  assert.equal(legacy.status, 200);
  assert.deepEqual(legacy.body.result, {});
}

// ---------- tools/list ----------
{
  const before = fetches.length;
  const res = await post(rpc("tools/list"));
  assert.equal(fetches.length, before, "listing tools does not download data");
  const names = res.body.result.tools.map((t) => t.name).sort();
  assert.deepEqual(names, ["compare_miners", "get_miner", "get_price_history", "search_guides", "search_miners"]);
  assert.equal(res.body.result.nextCursor, undefined);
  const byName = Object.fromEntries(res.body.result.tools.map((t) => [t.name, t]));
  const sources = [...TOOLS, HISTORY_TOOL, SEARCH_GUIDES_TOOL];
  for (const source of sources) {
    const tool = byName[source.name];
    assert.equal(tool.title.length > 0, true);
    assert.deepEqual(tool.inputSchema, source.input_schema);
    assert.equal(tool.inputSchema.additionalProperties, false);
    assert.equal(tool.annotations.readOnlyHint, true);
    assert.equal(tool.annotations.destructiveHint, false);
    assert.equal(tool.annotations.idempotentHint, true);
    assert.equal(tool.annotations.openWorldHint, true);
  }
  assert.doesNotMatch(byName.search_guides.description, /guides_cited/);
  const enumBefore = TOOLS[0].input_schema.properties.sort_by.enum.slice();
  byName.search_miners.inputSchema.properties.sort_by.enum.push("hacked");
  assert.deepEqual(TOOLS[0].input_schema.properties.sort_by.enum, enumBefore, "listed schema is a copy");
  const cursor = await post(rpc("tools/list", { cursor: "nope" }));
  assert.equal(cursor.body.error.code, -32602);
  assert.match(cursor.body.error.message, /cursor/i);
}

// ---------- tools/call happy paths ----------
{
  const search = await post(rpc("tools/call", { name: "search_miners", arguments: { sort_by: "price", limit: 1 } }));
  assert.equal(search.status, 200);
  assert.equal(search.body.result.isError, false);
  const ranked = toolText(search.body);
  assert.equal(ranked.results[0].id, "bitaxe-gamma");
  assert.equal(ranked.results[0].cheapest_usd, 67);
  assert.equal(search.body.result.structuredContent.results[0].id, "bitaxe-gamma");
  assert.doesNotMatch(search.body.result.content[0].text, /https?:/);

  const one = await post(rpc("tools/call", { name: "get_miner", arguments: { miner: "Bitaxe Gamma" } }));
  assert.equal(one.body.result.isError, false);
  const miner = toolText(one.body);
  assert.equal(miner.id, "bitaxe-gamma");
  assert.equal(miner.cheapest_usd, 67);
  assert.ok(miner.listings.length >= 1);
  assert.doesNotMatch(one.body.result.content[0].text, /https?:/);

  const cmp = await post(rpc("tools/call", { name: "compare_miners", arguments: { miners: ["Bitaxe Gamma", "Canaan Avalon Q"] } }));
  assert.equal(cmp.body.result.isError, false);
  const side = toolText(cmp.body);
  assert.deepEqual(side.miners.map((m) => m.id), ["bitaxe-gamma", "avalon-q"]);

  _resetPricesDb();
  const hist = await post(rpc("tools/call", { name: "get_price_history", arguments: { miner: "Bitaxe Gamma", days: 30 } }));
  assert.equal(hist.body.result.isError, false);
  const history = toolText(hist.body);
  assert.equal(history.id, "bitaxe-gamma");
  assert.equal(history.trend, "cheaper");
  assert.equal(history.change_usd, -21);
  assert.equal(hist.body.result.structuredContent.change_usd, -21);

  const priceFetches = fetches.filter((p) => p === "/prices.db").length;
  const local = await post(rpc("tools/call", { name: "get_price_history", arguments: { miner: "bitaxe-gamma", days: 30 } }), baseEnv, {
    deps: { getDb: async () => db, openDb: openDbNode },
  });
  assert.equal(toolText(local.body).change_usd, -21);
  assert.equal(fetches.filter((p) => p === "/prices.db").length, priceFetches, "a local database does not download prices.db");

  const guidesBefore = fetches.length;
  const guides = await post(rpc("tools/call", { name: "search_guides", arguments: { query: "update AxeOS firmware" } }));
  assert.equal(fetches.length, guidesBefore, "guide search does not download prices");
  assert.equal(guides.body.result.isError, false);
  const passages = toolText(guides.body);
  assert.equal(passages.passages[0].guide_id, "bitaxe-firmware");
  assert.ok(passages.passages[0].text.length > 40);

  const none = await post(rpc("tools/call", { name: "search_guides", arguments: { query: "capital of France" } }));
  assert.equal(none.body.result.isError, false);
  assert.deepEqual(toolText(none.body).passages, []);
}

// ---------- unknown tool, invalid arguments, JSON-RPC errors ----------
{
  const before = fetches.length;
  const badSort = await post(rpc("tools/call", { name: "search_miners", arguments: { sort_by: "nope" } }));
  assert.equal(badSort.status, 200);
  assert.equal(badSort.body.result.isError, true);
  assert.equal(badSort.body.result.structuredContent, undefined);
  assert.match(toolText(badSort.body).error, /sort_by/);
  const badLimit = await post(rpc("tools/call", { name: "search_miners", arguments: { sort_by: "price", limit: 50 } }));
  assert.match(toolText(badLimit.body).error, /limit/);
  const noMiner = await post(rpc("tools/call", { name: "get_miner", arguments: {} }));
  assert.match(toolText(noMiner.body).error, /miner/);
  const oneName = await post(rpc("tools/call", { name: "compare_miners", arguments: { miners: ["Bitaxe Gamma"] } }));
  assert.match(toolText(oneName.body).error, /2 to 4/);
  const badDays = await post(rpc("tools/call", { name: "get_price_history", arguments: { miner: "gamma", days: 0 } }));
  assert.match(toolText(badDays.body).error, /days/);
  const emptyQuery = await post(rpc("tools/call", { name: "search_guides", arguments: { query: "  " } }));
  assert.match(toolText(emptyQuery.body).error, /query/);
  const extra = await post(rpc("tools/call", { name: "search_miners", arguments: { sort_by: "price", drop: "table" } }));
  assert.match(toolText(extra.body).error, /Unknown input/);
  assert.equal(fetches.length, before, "rejected arguments do not download data");

  const unknown = await post(rpc("tools/call", { name: "respond", arguments: {} }));
  assert.equal(unknown.status, 200);
  assert.equal(unknown.body.error.code, -32602);
  assert.match(unknown.body.error.message, /Unknown tool: respond/);
  const missingName = await post(rpc("tools/call", {}));
  assert.equal(missingName.body.error.code, -32602);
  const arrayArgs = await post(rpc("tools/call", { name: "get_miner", arguments: ["gamma"] }));
  assert.equal(arrayArgs.body.error.code, -32602);
  assert.match(arrayArgs.body.error.message, /arguments/);
  const meta = await post(rpc("tools/call", { name: "get_miner", arguments: { miner: "avalon-q" }, _meta: { progress: 1 } }));
  assert.equal(meta.body.result.isError, false);
  assert.equal(toolText(meta.body).id, "avalon-q");

  _resetPricesDb();
  const injected = await post(rpc("tools/call", { name: "get_price_history", arguments: { miner: "x'; DROP TABLE price_snapshots; --", days: 30 } }));
  assert.equal(injected.body.result.isError, true);
  const still = await post(rpc("tools/call", { name: "get_price_history", arguments: { miner: "bitaxe-gamma", days: 30 } }));
  assert.equal(toolText(still.body).change_usd, -21, "a hostile miner name does not change the SQL");

  const parse = await post(null, baseEnv, { rawBody: "{" });
  assert.equal(parse.status, 400);
  assert.equal(parse.body.error.code, -32700);
  assert.equal(parse.body.id, null);
  const batch = await post([{ jsonrpc: "2.0", id: 1, method: "ping" }]);
  assert.equal(batch.status, 400);
  assert.equal(batch.body.error.code, -32600);
  assert.match(batch.body.error.message, /batch/i);
  const notObj = await post(1);
  assert.equal(notObj.status, 400);
  assert.equal(notObj.body.error.code, -32600);
  const noVersion = await post({ id: 1, method: "ping" });
  assert.equal(noVersion.status, 400);
  assert.equal(noVersion.body.error.code, -32600);
  const missingMethod = await post(rpc("resources/list"));
  assert.equal(missingMethod.status, 200);
  assert.equal(missingMethod.body.error.code, -32601);
  assert.match(missingMethod.body.error.message, /resources\/list/);
  const big = await post(null, baseEnv, { rawBody: "x".repeat(MCP_MAX_BODY_BYTES + 1) });
  assert.equal(big.status, 413);
  const textBody = await post(null, baseEnv, { rawBody: "{}", headers: { "Content-Type": "text/plain" } });
  assert.equal(textBody.status, 415);
  const htmlAccept = await post(rpc("ping"), baseEnv, { headers: { Accept: "text/html" } });
  assert.equal(htmlAccept.status, 406);
  const noAccept = await post(rpc("ping"), baseEnv, { noAccept: true });
  assert.equal(noAccept.status, 200);
  const badHeader = await post(rpc("ping"), baseEnv, { headers: { "MCP-Protocol-Version": "1999-01-01" } });
  assert.equal(badHeader.status, 400);
  assert.match(badHeader.body.error.message, /protocol version/i);
  const goodHeader = await post(rpc("tools/list"), baseEnv, { headers: { "MCP-Protocol-Version": "2025-06-18" } });
  assert.equal(goodHeader.status, 200);
  assert.equal(goodHeader.headers.get("MCP-Protocol-Version"), "2025-06-18");
}

// ---------- HTTP method, CORS, origin, rate limit, route wiring ----------
{
  const get = await post(null, baseEnv, { method: "GET", headers: { Accept: "text/event-stream" } });
  assert.equal(get.status, 405);
  assert.equal(get.headers.get("Allow"), "POST");
  assert.match(get.body.error.message, /POST/);
  const del = await post(null, baseEnv, { method: "DELETE" });
  assert.equal(del.status, 405);
  const opt = await post(null, baseEnv, { method: "OPTIONS", url: "https://radar.example/mcp", headers: { Origin: "https://example.com" } });
  assert.equal(opt.status, 204);
  assert.equal(opt.text, "");
  assert.equal(opt.headers.get("Access-Control-Allow-Origin"), "https://example.com");
  assert.match(opt.headers.get("Access-Control-Allow-Headers"), /MCP-Protocol-Version/);
  assert.match(opt.headers.get("Access-Control-Allow-Methods"), /POST/);

  const evilLocal = await post(rpc("ping"), baseEnv, { url: "http://127.0.0.1:8787/mcp", headers: { Origin: "https://evil.example" } });
  assert.equal(evilLocal.status, 403);
  const inspector = await post(rpc("ping"), baseEnv, { url: "http://127.0.0.1:8787/mcp", headers: { Origin: "http://localhost:6274" } });
  assert.equal(inspector.status, 200);
  assert.equal(inspector.headers.get("Access-Control-Allow-Origin"), "http://localhost:6274");
  const publicOrigin = await post(rpc("ping"), baseEnv, { headers: { Origin: "https://claude.ai" } });
  assert.equal(publicOrigin.status, 200);
  assert.equal(publicOrigin.headers.get("Access-Control-Allow-Origin"), "https://claude.ai");
  const nullOrigin = await post(rpc("ping"), baseEnv, { headers: { Origin: "null" } });
  assert.equal(nullOrigin.status, 403);

  _resetMcpLimits();
  const limitedEnv = { ...baseEnv, MCP_MEMORY_LIMIT: 1 };
  assert.equal((await post(rpc("ping"), limitedEnv)).status, 200);
  const blocked = await post(rpc("ping"), limitedEnv);
  assert.equal(blocked.status, 429);
  assert.match(blocked.body.error.message, /Too many requests/);
  _resetMcpLimits();

  let limitedKey = "";
  const bindingEnv = {
    ...baseEnv,
    MCP_RATE_LIMITER: { limit: async ({ key }) => { limitedKey = key; return { success: false }; } },
  };
  const bound = await post(rpc("ping"), bindingEnv, { headers: { "CF-Connecting-IP": "203.0.113.9" } });
  assert.equal(bound.status, 429);
  assert.equal(limitedKey, "mcp:203.0.113.9");

  const wired = await post(rpc("initialize", initParams, 3), { MCP_MEMORY_LIMIT: "0" }, { viaWorker: true });
  assert.equal(wired.status, 200);
  assert.equal(wired.body.id, 3);
  assert.equal(wired.body.result.serverInfo.name, MCP_SERVER_NAME);
  const wiredSearch = await post(rpc("tools/call", { name: "search_miners", arguments: { sort_by: "hashrate", limit: 1 } }), { MCP_MEMORY_LIMIT: "0", SITE_URL: "https://bitaxeradar.com" }, { viaWorker: true });
  assert.equal(wiredSearch.status, 200);
  assert.equal(toolText(wiredSearch.body).results[0].id, "avalon-q");
  const preflight = await worker.fetch(new Request("https://radar.example/mcp", { method: "OPTIONS", headers: { Origin: "https://bitaxeradar.com" } }), {});
  assert.equal(preflight.status, 204);
  assert.equal(preflight.headers.get("Access-Control-Allow-Origin"), "https://bitaxeradar.com");
  const signup = await worker.fetch(new Request("https://w.example/subscribe", { method: "OPTIONS", headers: { Origin: "https://evil.example" } }), {});
  assert.equal(signup.headers.get("Access-Control-Allow-Origin"), null, "signup CORS stays limited to the site");
}

// ---------- local entry points: stdio and loopback HTTP ----------
function waitFor(child, stream, pattern, ms = 20000) {
  return new Promise((resolve, reject) => {
    let buf = "";
    const timer = setTimeout(() => reject(new Error("timeout\n" + buf)), ms);
    const onData = (chunk) => {
      buf += chunk;
      if (pattern.test(buf)) { clearTimeout(timer); stream.off("data", onData); resolve(buf); }
    };
    stream.on("data", onData);
    child.once("exit", (code) => { clearTimeout(timer); reject(new Error("exit " + code + "\n" + buf)); });
  });
}

{
  const child = spawn(process.execPath, [STDIO], { stdio: ["pipe", "pipe", "pipe"] });
  let stderr = "";
  child.stderr.on("data", (chunk) => { stderr += chunk; });
  const note = JSON.stringify({ jsonrpc: "2.0", method: "notifications/initialized" }) + "\n";
  const ping = JSON.stringify(rpc("ping", {}, 9)) + "\n";
  const ready = waitFor(child, child.stdout, /\n/);
  child.stdin.write(note);
  child.stdin.write(ping);
  const out = await ready;
  const line = out.split("\n")[0];
  const msg = JSON.parse(line);
  assert.equal(msg.id, 9, "a notification must not produce a stdout line");
  assert.deepEqual(msg.result, {});
  assert.equal(stderr, "");
  child.kill("SIGTERM");
}

{
  const child = spawn(process.execPath, [STDIO, "--http", "0"], { stdio: ["ignore", "ignore", "pipe"] });
  const logged = await waitFor(child, child.stderr, /listening on http:\/\/127\.0\.0\.1:\d+\/mcp/);
  const port = logged.match(/127\.0\.0\.1:(\d+)/)[1];
  const res = await realFetch(`http://127.0.0.1:${port}/mcp`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: ACCEPT },
    body: JSON.stringify(rpc("initialize", initParams, 4)),
  });
  const body = await res.json();
  assert.equal(res.status, 200);
  assert.equal(body.result.protocolVersion, MCP_PROTOCOL_VERSION);
  const minerRes = await realFetch(`http://127.0.0.1:${port}/mcp`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: ACCEPT },
    body: JSON.stringify({ jsonrpc: "2.0", id: 5, method: "tools/call", params: { name: "get_miner", arguments: { miner: "Bitaxe Gamma" } } }),
  });
  const minerBody = await minerRes.json();
  assert.equal(minerRes.status, 200);
  assert.equal(minerBody.result.isError, false);
  assert.equal(JSON.parse(minerBody.result.content[0].text).id, "bitaxe-gamma");
  const histRes = await realFetch(`http://127.0.0.1:${port}/mcp`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: ACCEPT },
    body: JSON.stringify({ jsonrpc: "2.0", id: 6, method: "tools/call", params: { name: "get_price_history", arguments: { miner: "Bitaxe Gamma", days: 30 } } }),
  });
  const histBody = await histRes.json();
  assert.equal(histRes.status, 200);
  assert.equal(histBody.result.isError, false);
  assert.equal(JSON.parse(histBody.result.content[0].text).id, "bitaxe-gamma");
  const page = await realFetch(`http://127.0.0.1:${port}/`);
  assert.equal(page.status, 404);
  const blocked = await realFetch(`http://127.0.0.1:${port}/mcp`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Accept: ACCEPT, Origin: "https://evil.example" },
    body: JSON.stringify(rpc("ping")),
  });
  assert.equal(blocked.status, 403);
  child.kill("SIGTERM");
}

console.log("mcp tests: all passed");
