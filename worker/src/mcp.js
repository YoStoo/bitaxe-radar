// Read-only Model Context Protocol (MCP) server for Bitaxe Radar.
// Plain-English version: docs/MCP.md.
//
// An MCP client (Cursor, Claude Desktop, another agent) speaks JSON-RPC 2.0.
// It asks which tools we have (tools/list), then asks us to run one (tools/call).
// We run the SAME functions the Ask chat uses (src/tools.js, src/history.js, src/rag.js).
// Nothing here writes data, and nothing here calls the Claude API.
//
// Two transports share this file:
//   Streamable HTTP  — POST /mcp on the Cloudflare Worker (handleMcp)
//   stdio            — worker/scripts/mcp_stdio.mjs calls handleMcpMessage
//
// Spec: https://modelcontextprotocol.io/specification/2025-11-25

import { TOOLS, validateToolInput, runTool } from "./tools.js";
import { HISTORY_TOOL, validateHistoryInput, runHistoryTool, priceHistory } from "./history.js";
import { SEARCH_GUIDES_TOOL, runGuidesTool } from "./rag.js";
import { loadLatest } from "./ask.js";

export const MCP_PROTOCOL_VERSION = "2025-11-25";
// Streamable HTTP started at 2025-03-26. We speak that, the June revision, and the current one.
export const SUPPORTED_PROTOCOL_VERSIONS = ["2025-11-25", "2025-06-18", "2025-03-26"];
const SUPPORTED = new Set(SUPPORTED_PROTOCOL_VERSIONS);

export const MCP_SERVER_NAME = "bitaxe-radar";
export const MCP_SERVER_VERSION = "1.0.0";
export const MCP_MAX_BODY_BYTES = 32 * 1024;
// Per-isolate backstop when the Cloudflare MCP_RATE_LIMITER binding isn't there (local node, tests).
export const MCP_MEMORY_LIMIT = 60;
export const MCP_MEMORY_WINDOW_MS = 60_000;

const PARSE_ERROR = -32700;
const INVALID_REQUEST = -32600;
const METHOD_NOT_FOUND = -32601;
const INVALID_PARAMS = -32602;
const INTERNAL_ERROR = -32603;
const SERVER_ERROR = -32000; // JSON-RPC reserved range: our own "no" (rate limit, origin)

const INSTRUCTIONS = "Bitaxe Radar tools are read-only. Use search_miners, get_miner, and compare_miners " +
  "for today's prices and specs (approximate USD). Use get_price_history for how a price changed over days. " +
  "Use search_guides for how-to and \"is this normal\" questions, and do not quote prices from guide passages. " +
  "There is no tool that changes data.";

// Ask's search_guides description mentions guides_cited, which only the chat's respond tool understands.
// MCP clients just read the passages, so the public description says that instead. The schema is unchanged.
function mcpDescription(tool) {
  if (tool.name !== "search_guides") return tool.description;
  return tool.description.replace("each with a guide id to put in guides_cited", "each with a guide id and the passage text");
}

const TITLES = {
  search_miners: "Search miners",
  get_miner: "Get one miner",
  compare_miners: "Compare miners",
  get_price_history: "Price history",
  search_guides: "Search guides",
};

const SOURCE_TOOLS = [...TOOLS, HISTORY_TOOL, SEARCH_GUIDES_TOOL];

export function mcpTools() {
  return SOURCE_TOOLS.map((tool) => ({
    name: tool.name,
    title: TITLES[tool.name] || tool.name,
    description: mcpDescription(tool),
    inputSchema: JSON.parse(JSON.stringify(tool.input_schema)),
    annotations: {
      readOnlyHint: true,
      destructiveHint: false,
      idempotentHint: true,
      openWorldHint: true,
    },
  }));
}

const TOOL_NAMES = new Set(SOURCE_TOOLS.map((t) => t.name));

// ---------- JSON-RPC ----------
const rpcError = (id, code, message) => ({ jsonrpc: "2.0", id: id ?? null, error: { code, message } });
const rpcResult = (id, result) => ({ jsonrpc: "2.0", id, result });

function safeToken(value, max = 128) {
  return String(value).replace(/[\u0000-\u001f\u007f]/g, "").slice(0, max);
}
function validId(id) {
  if (id === null) return true;
  if (typeof id === "string") return id.length <= 256;
  return typeof id === "number" && Number.isFinite(id);
}

// One JSON value from the POST body, or a parse-error object.
export function parseMcpBody(text) {
  try { return { message: JSON.parse(text) }; }
  catch { return { error: rpcError(null, PARSE_ERROR, "Parse error") }; }
}

// Notifications (no id) get no JSON body. Client responses (result/error, no method) are ignored.
// Returns { request } or { ignore: true } or { fail: { status, body } }.
export function classifyMessage(message) {
  if (Array.isArray(message)) return { fail: { status: 400, body: rpcError(null, INVALID_REQUEST, "JSON-RPC batching is not supported.") } };
  if (!message || typeof message !== "object") return { fail: { status: 400, body: rpcError(null, INVALID_REQUEST, "Invalid Request") } };
  const hasId = Object.hasOwn(message, "id");
  if (message.jsonrpc !== "2.0") {
    return { fail: { status: 400, body: rpcError(hasId && validId(message.id) ? message.id : null, INVALID_REQUEST, "Invalid Request") } };
  }
  const hasMethod = typeof message.method === "string" && message.method.length > 0;
  if (!hasMethod && (Object.hasOwn(message, "result") || Object.hasOwn(message, "error"))) return { ignore: true };
  if (!hasMethod) return { fail: { status: 400, body: rpcError(hasId && validId(message.id) ? message.id : null, INVALID_REQUEST, "Invalid Request") } };
  if (!hasId) return { ignore: true }; // notification: no reply, even if we don't know the method
  if (!validId(message.id)) return { fail: { status: 400, body: rpcError(null, INVALID_REQUEST, "Invalid Request") } };
  return { request: message };
}

function paramsObject(params) {
  if (params == null) return {};
  if (typeof params !== "object" || Array.isArray(params)) return null;
  return params;
}

function onInitialize(id, params) {
  const p = paramsObject(params);
  if (!p) return rpcError(id, INVALID_PARAMS, "Invalid params: expected an object.");
  if (typeof p.protocolVersion !== "string" || !p.protocolVersion.trim()) {
    return rpcError(id, INVALID_PARAMS, "Invalid params: protocolVersion must be a string.");
  }
  if (p.capabilities != null && (typeof p.capabilities !== "object" || Array.isArray(p.capabilities))) {
    return rpcError(id, INVALID_PARAMS, "Invalid params: capabilities must be an object.");
  }
  if (p.clientInfo != null && (typeof p.clientInfo !== "object" || Array.isArray(p.clientInfo))) {
    return rpcError(id, INVALID_PARAMS, "Invalid params: clientInfo must be an object.");
  }
  const requested = p.protocolVersion.trim();
  // Same version if we speak it; otherwise our newest. The client disconnects if it can't speak that.
  const protocolVersion = SUPPORTED.has(requested) ? requested : MCP_PROTOCOL_VERSION;
  return rpcResult(id, {
    protocolVersion,
    capabilities: { tools: { listChanged: false } },
    serverInfo: { name: MCP_SERVER_NAME, title: "Bitaxe Radar", version: MCP_SERVER_VERSION },
    instructions: INSTRUCTIONS,
  });
}

function onPing(id, params) {
  if (paramsObject(params) == null) return rpcError(id, INVALID_PARAMS, "Invalid params: expected an object.");
  return rpcResult(id, {});
}

function onToolsList(id, params) {
  const p = paramsObject(params);
  if (p == null) return rpcError(id, INVALID_PARAMS, "Invalid params: expected an object.");
  if (p.cursor != null && p.cursor !== "") {
    if (typeof p.cursor !== "string") return rpcError(id, INVALID_PARAMS, "Invalid cursor.");
    // One page. Any real cursor is past the end, which the spec treats as an error (not an empty tool list).
    return rpcError(id, INVALID_PARAMS, "Invalid cursor.");
  }
  return rpcResult(id, { tools: mcpTools() });
}

function errorResult(message) {
  return { content: [{ type: "text", text: JSON.stringify({ error: message }) }], isError: true };
}
function fromObject(out, isError) {
  const result = { content: [{ type: "text", text: JSON.stringify(out) }], isError: !!isError };
  if (!isError && out && typeof out === "object") result.structuredContent = out;
  return result;
}
function fromRun(ran) {
  let out;
  try { out = JSON.parse(ran.result.content); }
  catch { return errorResult("Tool failed."); }
  return fromObject(out, !!ran.result.is_error);
}

async function latestOrError(env, deps) {
  try {
    const latest = await (deps.loadLatest || loadLatest)(env || {});
    if (!latest || typeof latest !== "object" || !latest.models) throw new Error("bad latest");
    return { latest };
  } catch (e) {
    console.error("mcp data.js failed", e && e.message);
    return { error: "Live miner data is unavailable right now." };
  }
}

// Validators and runners come from the Ask tools. MCP only wraps the result in the MCP shape.
// Check the arguments before downloading data.js, so a bad call doesn't touch the network.
async function callTool(name, args, env, deps) {
  const block = { id: "mcp", name, input: args };
  if (name === "search_guides") {
    try {
      return fromRun(await runGuidesTool({ env, ragIndex: deps.ragIndex, minCosine: deps.minCosine }, block));
    } catch (e) {
      console.error("mcp guides failed", e && e.message);
      return errorResult("Guide search is unavailable right now.");
    }
  }
  if (name === "get_price_history") {
    const v = validateHistoryInput(args);
    if (v.error) return errorResult(v.error);
    const loaded = await latestOrError(env, deps);
    if (loaded.error) return errorResult(loaded.error);
    if (deps.getDb) {
      let db = null;
      try { db = await deps.getDb(); }
      catch (e) {
        console.error("mcp history open failed", e && e.message);
        return errorResult("Price history is unavailable right now.");
      }
      if (db) {
        try {
          const out = priceHistory(db, loaded.latest, v.args);
          return fromObject(out, !!out.error);
        } catch (e) {
          console.error("mcp history failed", e && e.message);
          return errorResult("Price history is unavailable right now.");
        }
      }
    }
    try {
      return fromRun(await runHistoryTool({ env, latest: loaded.latest, openDb: deps.openDb }, block));
    } catch (e) {
      console.error("mcp history failed", e && e.message);
      return errorResult("Price history is unavailable right now.");
    }
  }
  const v = validateToolInput(name, args);
  if (v.error) return errorResult(v.error);
  const loaded = await latestOrError(env, deps);
  if (loaded.error) return errorResult(loaded.error);
  try { return fromRun(runTool(loaded.latest, block)); }
  catch (e) {
    console.error("mcp tool failed", name, e && e.message);
    return errorResult("Tool failed.");
  }
}

// priceHistory returns { error } for an unknown miner instead of throwing. Flag that as a tool error.
function flagToolError(name, result) {
  if (name !== "get_price_history" || result.isError) return result;
  let out = null;
  try { out = JSON.parse(result.content[0].text); } catch { return result; }
  if (out && out.error) return fromObject(out, true);
  return result;
}

async function onToolsCall(id, params, env, deps) {
  const p = paramsObject(params);
  if (!p) return rpcError(id, INVALID_PARAMS, "Invalid params: expected an object.");
  if (typeof p.name !== "string" || !p.name.trim()) return rpcError(id, INVALID_PARAMS, "Invalid params: name must be a string.");
  if (p.arguments != null && (typeof p.arguments !== "object" || Array.isArray(p.arguments))) {
    return rpcError(id, INVALID_PARAMS, "Invalid params: arguments must be an object.");
  }
  const name = p.name;
  if (!TOOL_NAMES.has(name)) return rpcError(id, INVALID_PARAMS, `Unknown tool: ${safeToken(name)}`);
  // Bad arguments (wrong type, out of range) are tool errors, not protocol errors, so the model can fix them.
  const result = flagToolError(name, await callTool(name, p.arguments || {}, env, deps));
  console.error("mcp", JSON.stringify({ tool: name, ok: !result.isError }));
  return rpcResult(id, result);
}

// No-op methods some clients send as requests (with an id) instead of notifications.
const NOOP_METHODS = new Set(["notifications/initialized", "initialized", "notifications/cancelled"]);

export async function handleMcpMessage(message, env = {}, deps = {}) {
  const classified = classifyMessage(message);
  if (classified.fail) return classified.fail;
  if (classified.ignore) return { status: 202, body: null };
  const { id, method, params } = classified.request;
  let body;
  if (method === "initialize") body = onInitialize(id, params);
  else if (method === "ping") body = onPing(id, params);
  else if (method === "tools/list") body = onToolsList(id, params);
  else if (method === "tools/call") body = await onToolsCall(id, params, env, deps);
  else if (NOOP_METHODS.has(method)) body = rpcResult(id, {});
  else body = rpcError(id, METHOD_NOT_FOUND, `Method not found: ${safeToken(method)}`);
  return { status: 200, body };
}

// ---------- Streamable HTTP ----------
const LOCAL_HOSTS = new Set(["localhost", "127.0.0.1", "::1"]);
export function isLocalHost(host) {
  return LOCAL_HOSTS.has(String(host || "").toLowerCase().replace(/^\[|\]$/g, ""));
}

// DNS rebinding matters on a local server: a public web page must not be able to call 127.0.0.1.
// The deployed Worker only serves public read-only data, so any http(s) origin may call it.
export function originDecision(request, env = {}) {
  const origin = request.headers.get("Origin");
  if (!origin) return { ok: true, allow: "*" };
  if (env.MCP_ALLOW_ALL_ORIGINS === "1" && origin !== "null") {
    try { return { ok: true, allow: new URL(origin).origin === origin ? origin : "*" }; }
    catch { return { ok: false }; }
  }
  let parsed;
  try { parsed = new URL(origin); } catch { return { ok: false }; }
  if (parsed.origin !== origin || parsed.username || parsed.password) return { ok: false };
  if (parsed.protocol !== "http:" && parsed.protocol !== "https:") return { ok: false };
  let serverHost = "";
  try { serverHost = new URL(request.url).hostname; } catch { return { ok: false }; }
  if (isLocalHost(serverHost) && !isLocalHost(parsed.hostname)) return { ok: false };
  return { ok: true, allow: origin };
}

function corsHeaders(decision) {
  const headers = {
    "Access-Control-Allow-Methods": "POST, GET, DELETE, OPTIONS",
    "Access-Control-Allow-Headers": "Content-Type, Accept, Mcp-Session-Id, MCP-Protocol-Version, Last-Event-ID, Authorization",
    "Access-Control-Expose-Headers": "Mcp-Session-Id, MCP-Protocol-Version",
    "Access-Control-Max-Age": "86400",
    Vary: "Origin",
  };
  if (decision.ok) headers["Access-Control-Allow-Origin"] = decision.allow;
  return headers;
}

function mcpHttpResponse(status, body, request, env, extra = {}) {
  const headers = { ...corsHeaders(originDecision(request, env)), "Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", ...extra };
  if (body && typeof body === "object") {
    const sent = (request.headers.get("MCP-Protocol-Version") || "").trim();
    const negotiated = body.result && body.result.protocolVersion;
    const version = SUPPORTED.has(sent) ? sent : (typeof negotiated === "string" && SUPPORTED.has(negotiated) ? negotiated : "");
    if (version) headers["MCP-Protocol-Version"] = version;
  }
  if (body == null) return new Response(null, { status, headers });
  headers["Content-Type"] = "application/json; charset=utf-8";
  return new Response(JSON.stringify(body), { status, headers });
}

function acceptOk(request) {
  const accept = request.headers.get("Accept");
  if (!accept) return true; // curl with no Accept header still works; clients that send one must list both types
  const value = accept.toLowerCase();
  if (value.includes("*/*")) return true;
  return value.includes("application/json") && value.includes("text/event-stream");
}

const hits = new Map();
export function memoryAllow(key, limit = MCP_MEMORY_LIMIT, now = Date.now()) {
  if (hits.size > 5000) hits.clear();
  const prev = (hits.get(key) || []).filter((t) => now - t < MCP_MEMORY_WINDOW_MS);
  if (prev.length >= limit) { hits.set(key, prev); return false; }
  prev.push(now);
  hits.set(key, prev);
  return true;
}
export function _resetMcpLimits() { hits.clear(); }

function memoryLimit(env) {
  if (env.MCP_MEMORY_LIMIT == null || env.MCP_MEMORY_LIMIT === "") return MCP_MEMORY_LIMIT;
  const n = Number(env.MCP_MEMORY_LIMIT);
  return Number.isFinite(n) ? n : MCP_MEMORY_LIMIT;
}

function clientIp(request) {
  return request.headers.get("CF-Connecting-IP") || "unknown";
}

// Stateless: we do not issue MCP-Session-Id. Each POST stands alone, which fits a Worker.
export async function handleMcp(request, env = {}, deps = {}) {
  const decision = originDecision(request, env);
  const fail = (status, message, code = SERVER_ERROR, extra) =>
    mcpHttpResponse(status, rpcError(null, code, message), request, env, extra);
  try {
    if (!decision.ok) return fail(403, "Origin not allowed.");
    if (request.method === "OPTIONS") return mcpHttpResponse(204, null, request, env);
    if (request.method === "GET") {
      return fail(405, "This URL is an MCP endpoint, not a web page. Send JSON-RPC with POST.", INVALID_REQUEST, { Allow: "POST" });
    }
    if (request.method === "DELETE") {
      return fail(405, "This server does not keep sessions, so there is nothing to delete.", INVALID_REQUEST, { Allow: "POST" });
    }
    if (request.method !== "POST") return fail(405, "Method not allowed. Use POST.", INVALID_REQUEST, { Allow: "POST" });

    const claimed = Number(request.headers.get("Content-Length") || 0);
    if (Number.isFinite(claimed) && claimed > MCP_MAX_BODY_BYTES) return fail(413, "Request body is too large.", INVALID_REQUEST);

    const ipKey = "mcp:" + clientIp(request);
    if (env.MCP_RATE_LIMITER) {
      const { success } = await env.MCP_RATE_LIMITER.limit({ key: ipKey });
      if (!success) return fail(429, "Too many requests. Wait a minute and try again.");
    }
    const memLimit = memoryLimit(env);
    if (memLimit > 0 && !memoryAllow(ipKey, memLimit)) return fail(429, "Too many requests. Wait a minute and try again.");

    const ct = (request.headers.get("Content-Type") || "").toLowerCase();
    if (!ct.includes("application/json")) return fail(415, "Content-Type must be application/json.", INVALID_REQUEST);
    if (!acceptOk(request)) return fail(406, "Accept must include application/json and text/event-stream.", INVALID_REQUEST);

    const text = await request.text();
    if (new TextEncoder().encode(text).length > MCP_MAX_BODY_BYTES) return fail(413, "Request body is too large.", INVALID_REQUEST);

    const headerVersion = (request.headers.get("MCP-Protocol-Version") || "").trim();
    if (headerVersion && !SUPPORTED.has(headerVersion)) return fail(400, "Unsupported protocol version.", INVALID_REQUEST);

    const parsed = parseMcpBody(text);
    if (parsed.error) return mcpHttpResponse(400, parsed.error, request, env);
    const outcome = await handleMcpMessage(parsed.message, env, deps);
    return mcpHttpResponse(outcome.status, outcome.body, request, env);
  } catch (e) {
    console.error("mcp failed", e && e.message);
    return mcpHttpResponse(500, rpcError(null, INTERNAL_ERROR, "Internal error"), request, env);
  }
}
