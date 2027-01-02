// Local Bitaxe Radar MCP server. No API key. Read-only.
//
//   node scripts/mcp_stdio.mjs                 JSON-RPC on stdin/stdout (Claude Desktop, Cursor)
//   node scripts/mcp_stdio.mjs --http 8787     Streamable HTTP on 127.0.0.1 only
//   npm run mcp -- --http 8787                 same, from worker/
//
// Logs go to stderr. stdout is protocol messages only (stdio mode).
// Data: site/data.js and data/prices.sql (or site/prices.db) when those files exist.
// MCP_DATA=live ignores the local files and reads SITE_URL (default https://bitaxeradar.com).

import { createInterface } from "node:readline";
import { existsSync, readFileSync, realpathSync } from "node:fs";
import { createServer } from "node:http";
import { resolve, dirname } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { handleMcp, handleMcpMessage, parseMcpBody, MCP_MAX_BODY_BYTES } from "../src/mcp.js";
import { parseRadarLatest, loadLatest } from "../src/ask.js";
import { wrapSqlJs } from "../src/sqlwrap.js";

const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), "../..");
const HELP = `Bitaxe Radar MCP (read-only)

  node scripts/mcp_stdio.mjs              JSON-RPC on stdin/stdout
  node scripts/mcp_stdio.mjs --http 8787  Streamable HTTP on 127.0.0.1

Uses site/data.js and data/prices.sql (or site/prices.db) when those files exist.
Set MCP_DATA=live to read the live site instead.
`;

const preferLive = process.env.MCP_DATA === "live";
const env = {
  SITE_URL: process.env.SITE_URL || "https://bitaxeradar.com",
  PRICES_DB_URL: process.env.PRICES_DB_URL,
  MCP_MEMORY_LIMIT: process.env.MCP_MEMORY_LIMIT,
  MCP_ALLOW_ALL_ORIGINS: process.env.MCP_ALLOW_ALL_ORIGINS,
};

let localLatest, localLatestError, localLatestRead = false;
function ensureLocalLatest() {
  if (preferLive || localLatestRead) return;
  localLatestRead = true;
  const path = resolve(ROOT, "site/data.js");
  if (!existsSync(path)) return;
  try { localLatest = parseRadarLatest(readFileSync(path, "utf8")); }
  catch (e) { localLatestError = e; }
}

async function loadLatestForMcp(liveEnv) {
  ensureLocalLatest();
  if (localLatestError) throw localLatestError;
  if (localLatest) return localLatest;
  return loadLatest(liveEnv);
}

let sqlPromise, dbPromise;
async function sqlJs() {
  if (!sqlPromise) sqlPromise = import("sql.js").then((m) => m.default());
  return sqlPromise;
}
function getDb() {
  if (preferLive) return null;
  if (!dbPromise) dbPromise = openLocalDb();
  return dbPromise;
}
async function openLocalDb() {
  const dbFile = resolve(ROOT, "site/prices.db");
  const sqlFile = resolve(ROOT, "data/prices.sql");
  if (!existsSync(dbFile) && !existsSync(sqlFile)) return null;
  const SQL = await sqlJs();
  if (existsSync(dbFile)) return wrapSqlJs(new SQL.Database(readFileSync(dbFile)));
  const db = new SQL.Database();
  db.exec(readFileSync(sqlFile, "utf8"));
  return wrapSqlJs(db);
}
async function openDb(bytes, sqlText) {
  const SQL = await sqlJs();
  if (sqlText != null) { const db = new SQL.Database(); db.exec(sqlText); return wrapSqlJs(db); }
  return wrapSqlJs(new SQL.Database(bytes));
}

const deps = { loadLatest: loadLatestForMcp, getDb, openDb };

function write(obj) {
  process.stdout.write(JSON.stringify(obj) + "\n");
}

async function handleLine(line) {
  const trimmed = line.trim();
  if (!trimmed) return;
  const parsed = parseMcpBody(trimmed);
  if (parsed.error) { write(parsed.error); return; }
  const outcome = await handleMcpMessage(parsed.message, env, deps);
  if (outcome.body) write(outcome.body);
}

function serveStdio() {
  const rl = createInterface({ input: process.stdin, crlfDelay: Infinity });
  let chain = Promise.resolve();
  rl.on("line", (line) => {
    chain = chain.then(() => handleLine(line)).catch((e) => {
      console.error("mcp failed", e && e.message);
      write({ jsonrpc: "2.0", id: null, error: { code: -32603, message: "Internal error" } });
    });
  });
  rl.on("close", () => { chain.then(() => process.exit(0)); });
}

function serveHttp(port) {
  // Bound to loopback on purpose (MCP spec: local servers should not listen on every interface).
  let boundPort = port;
  const server = createServer(async (req, res) => {
    try {
      const path = new URL(req.url || "/", "http://127.0.0.1").pathname;
      if (path !== "/mcp") {
        res.writeHead(404, { "Content-Type": "text/plain; charset=utf-8", "Cache-Control": "no-store" });
        res.end("This local server only serves MCP at /mcp\n");
        return;
      }
      const chunks = [];
      let received = 0;
      for await (const chunk of req) {
        received += chunk.length;
        if (received > MCP_MAX_BODY_BYTES) {
          res.writeHead(413, { "Content-Type": "application/json; charset=utf-8" });
          res.end(JSON.stringify({ jsonrpc: "2.0", id: null, error: { code: -32600, message: "Request body is too large." } }));
          req.destroy();
          return;
        }
        chunks.push(chunk);
      }
      // Force 127.0.0.1 as the server host so a spoofed Host header can't skip the local origin check.
      const url = `http://127.0.0.1:${boundPort}${req.url || "/mcp"}`;
      const headers = new Headers();
      const skip = new Set(["host", "content-length", "connection", "transfer-encoding"]);
      for (const [key, value] of Object.entries(req.headers)) {
        if (value == null || skip.has(key.toLowerCase())) continue;
        headers.set(key, Array.isArray(value) ? value.join(", ") : value);
      }
      const method = req.method || "GET";
      const init = { method, headers };
      if (method !== "GET" && method !== "HEAD") init.body = Buffer.concat(chunks).toString("utf8");
      const response = await handleMcp(new Request(url, init), env, deps);
      const out = Buffer.from(await response.arrayBuffer());
      const outHeaders = {};
      response.headers.forEach((value, key) => { outHeaders[key] = value; });
      res.writeHead(response.status, outHeaders);
      res.end(out);
    } catch (e) {
      console.error("mcp failed", e && e.message);
      if (!res.headersSent) res.writeHead(500, { "Content-Type": "application/json; charset=utf-8" });
      res.end(JSON.stringify({ jsonrpc: "2.0", id: null, error: { code: -32603, message: "Internal error" } }));
    }
  });
  server.on("clientError", (_err, socket) => socket.destroy());
  server.listen(port, "127.0.0.1", () => {
    boundPort = server.address().port;
    console.error(`Bitaxe Radar MCP listening on http://127.0.0.1:${boundPort}/mcp`);
  });
  const stop = () => server.close(() => process.exit(0));
  process.on("SIGINT", stop);
  process.on("SIGTERM", stop);
}

function main() {
  const args = process.argv.slice(2);
  let httpPort = null;
  for (let i = 0; i < args.length; i++) {
    if (args[i] === "--help" || args[i] === "-h") { console.error(HELP); process.exit(0); }
    if (args[i] === "--http") {
      const next = args[i + 1];
      if (next && !next.startsWith("-")) { httpPort = Number(next); i++; }
      else httpPort = 8787;
      if (!Number.isInteger(httpPort) || httpPort < 0 || httpPort > 65535) {
        console.error("Port must be a whole number from 0 to 65535.");
        process.exit(1);
      }
      continue;
    }
    console.error("Unknown argument: " + args[i] + "\n\n" + HELP);
    process.exit(1);
  }
  if (httpPort == null) serveStdio();
  else serveHttp(httpPort);
}

function isDirectRun() {
  const arg = process.argv[1];
  if (!arg) return false;
  try { return realpathSync(fileURLToPath(import.meta.url)) === realpathSync(arg); }
  catch { return import.meta.url === pathToFileURL(arg).href; }
}
if (isDirectRun()) main();
