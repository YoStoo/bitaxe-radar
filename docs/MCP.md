# MCP, explained simply

**One line:** MCP is a standard plug so another AI app can call Bitaxe Radar's read-only tools (today's prices, price history, and the guides) without us pasting that data into a prompt.

Status: **in the Worker code.** It answers at `https://bitaxe-radar-alerts.bitaxeradar.workers.dev/mcp` after that Worker is deployed. Until then, run it on your own machine (steps below). Nothing here calls the Claude API, so trying it locally is free.

---

## What MCP is

**MCP** means **Model Context Protocol**. It is a small set of rules for how an AI app asks a service "what can you do?" and then "please run this."

A normal API is a list of URLs you already know. You call `GET /miners?sort=price` because a human wrote that path into the program.

MCP flips that. The app asks the server for a menu of **tools**. Each tool has a name, a plain-English description, and a form (a JSON Schema) for the inputs. The model picks a tool and fills in the form. Our code checks the form, runs the tool, and sends the result back. The model never gets a password, and these tools cannot change anything.

Bitaxe Radar already had the tools. The Ask chat uses them inside a Claude loop (`docs/TOOL_CALLING.md`, `docs/SQL.md`, `docs/RAG.md`). MCP exposes the same five read-only tools to any client that speaks the protocol: Cursor, Claude Desktop, or another agent. The Worker does not call Claude for an MCP request. The client's own model decides which tool to run.

---

## Words you need

| Word | Plain meaning |
|---|---|
| **MCP** | Model Context Protocol. The shared language between an AI app and a tool server. |
| **Client** | The AI app (Cursor, Claude Desktop, a script). It sends requests. |
| **Server** | Our code. It lists tools and runs them. Here that is the Cloudflare Worker, or a local script. |
| **JSON-RPC** | The envelope around every message: `{"jsonrpc":"2.0","id":1,"method":"...","params":{...}}`. Say "JSON-R-P-C". |
| **Tool** | One thing the server can do, such as `search_miners`. The model asks for it by name. |
| **inputSchema** | The form for that tool's inputs, written as JSON Schema. Extra fields are rejected. |
| **initialize** | The first request. The two sides agree on a protocol version and the client learns the server's name. |
| **Notification** | A message with no `id`. The server does not reply. `notifications/initialized` means "I'm ready." |
| **tools/list** | "What tools do you have?" The answer is the menu. |
| **tools/call** | "Run this tool with these arguments." |
| **Streamable HTTP** | MCP over one URL. The client POSTs a JSON-RPC message to `/mcp` and gets one JSON response. |
| **stdio** | MCP over the terminal: JSON lines in, JSON lines out. How a desktop app launches a local server. |
| **Read-only** | These tools only look things up. They do not sign anyone up, send email, or edit prices. |

---

## How a call moves

```
MCP client                Worker POST /mcp              data we already had
(Cursor, Claude,          JSON-RPC tools/call
 another agent)
     |                          |                              |
     |  search_miners           |                              |
     |  get_miner               +--> same code as Ask -------> live data.js
     |  compare_miners          |                              |
     |  get_price_history       +--> SQL with ? placeholders -> prices.db
     |  search_guides           +--> guide chunks (RAG) -----> rag_chunks.json
     |                          |                              |
     |<----- JSON result -------+                              |
```

```mermaid
flowchart LR
  client[MCP client]
  client -->|POST /mcp JSON-RPC| worker[Cloudflare Worker]
  worker -->|search_miners get_miner compare_miners| data[live data.js]
  worker -->|get_price_history| sql[prices.db SQL]
  worker -->|search_guides| rag[guide chunks]
```

The business rules stay in `worker/src/tools.js`, `worker/src/history.js`, and `worker/src/rag.js`. The MCP file (`worker/src/mcp.js`) only speaks the protocol: check the JSON-RPC envelope, check the arguments with the same validators, and wrap the result.

There is no `respond` tool here. That tool exists only so the Ask chat can finish with a fixed JSON shape. An MCP client writes its own answer from the tool result.

---

## The 5 tools

| Tool | Use it for | Example arguments |
|---|---|---|
| `search_miners` | Rank miners by price, $ per TH, efficiency, or hashrate. Optional budget, brand, and stock filters. At most 10 rows. | `{"sort_by":"price","brand":"Bitaxe","limit":3}` |
| `get_miner` | One miner: specs and every shop listing. | `{"miner":"Bitaxe Gamma"}` |
| `compare_miners` | Two to four miners side by side. | `{"miners":["Bitaxe Gamma","NerdQaxe++"]}` |
| `get_price_history` | How one miner's cheapest in-stock price moved. `days` is 1–365, default 30. | `{"miner":"bitaxe-gamma","days":30}` |
| `search_guides` | How-to and "is this normal" questions. Top matching guide passages. Not for prices. | `{"query":"normal ASIC temperature"}` |

Prices are approximate USD. Tool results do not include shop URLs. A name that is not one miner comes back as an error the model can read (`did_you_mean` when we have close matches). A made-up tool name is a JSON-RPC error, not a guess.

Guide search on the deployed Worker can use Workers AI embeddings plus keywords (hybrid), the same as Ask. The local script has no Workers AI binding, so it uses keyword search only. Both paths are the same `search_guides` function.

---

## Limits

- **Read-only.** No signup, no email, no writes.
- **About 60 requests a minute per IP** when the Worker's `MCP_RATE_LIMITER` binding is on (`worker/wrangler.toml`). The local script keeps the same 60-a-minute cap in memory. A client that goes over gets HTTP 429.
- **32 KB max body.** Tool arguments are small. Anything bigger is rejected.
- **Local origin check.** The local HTTP server listens on `127.0.0.1` only. If a browser sends an `Origin` that is not localhost, the server answers 403. That blocks a public web page from quietly calling your laptop. Curl and desktop apps usually send no `Origin`, so they are allowed. The public Worker serves public data, so any normal `http` or `https` origin may call it.
- **SQL stays parameterized.** The miner name is a `?` value, not part of the SQL text. The history tests include a classic injection string and check the table is still there.

---

## Test it on your machine

From the repo root, the unit tests (no network, no API key):

```bash
cd worker && npm test
```

That includes `worker/test/mcp.test.mjs` (initialize, tools/list, every tool, bad arguments, JSON-RPC errors) plus the existing Worker tests.

### Option A: local HTTP (easiest to poke with curl)

```bash
cd worker
node scripts/mcp_stdio.mjs --http 8787
```

Leave that running. In another terminal:

```bash
curl -sS http://127.0.0.1:8787/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{"protocolVersion":"2025-11-25","capabilities":{},"clientInfo":{"name":"curl","version":"0"}}}'
```

Then list the tools (same headers, new body):

```bash
curl -sS http://127.0.0.1:8787/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":2,"method":"tools/list"}'
```

Then look up one miner:

```bash
curl -sS http://127.0.0.1:8787/mcp \
  -H 'Content-Type: application/json' \
  -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":3,"method":"tools/call","params":{"name":"get_miner","arguments":{"miner":"Bitaxe Gamma"}}}'
```

You should get `"isError": false` and a JSON text block with `"id": "bitaxe-gamma"`. A second message, `notifications/initialized`, is optional for curl. It has no `id`, and the server answers `202` with an empty body.

`Accept` must list both `application/json` and `text/event-stream` when you send that header. That is what MCP clients send. Curl with no `Accept` header also works.

The script reads `site/data.js` and `data/prices.sql` (or `site/prices.db` if you have built the site). `python3 build_site.py` refreshes those files. Set `MCP_DATA=live` to ignore the local files and read `https://bitaxeradar.com` instead (needs the network).

Port `8787` is also what `npx wrangler dev` uses. Run one of them, not both. Wrangler is the same Worker code:

```bash
cd worker && npx wrangler dev
```

Then the curl commands above hit the Worker entry point, including the `/mcp` route in `worker/src/index.js`.

### Option B: stdio (what desktop apps launch)

```bash
cd worker && node scripts/mcp_stdio.mjs
```

That process speaks newline-delimited JSON on stdin and stdout. Logs, if any, go to stderr. You normally don't type this by hand. You put the command in the client's config (next section).

---

## Connect Cursor

In the project, create `.cursor/mcp.json` (or edit the global Cursor MCP settings) while the local server is running:

```json
{
  "mcpServers": {
    "bitaxe-radar": {
      "url": "http://127.0.0.1:8787/mcp"
    }
  }
}
```

Restart the MCP server in Cursor's settings, or reload the window. Cursor should show the five tools. Ask something like "what's the cheapest Bitaxe in stock?" and it should call `search_miners`.

To let Cursor start the process itself (no separate terminal), use stdio instead of a URL:

```json
{
  "mcpServers": {
    "bitaxe-radar": {
      "command": "node",
      "args": ["/path/to/bitaxe-radar/worker/scripts/mcp_stdio.mjs"]
    }
  }
}
```

Use the real absolute path to this repo. After a maintainer deploys the Worker, you can point `url` at `https://bitaxe-radar-alerts.bitaxeradar.workers.dev/mcp` and skip the local process.

---

## Connect Claude Desktop

Claude Desktop can launch the local script. Edit its config file:

- macOS: `~/Library/Application Support/Claude/claude_desktop_config.json`
- Windows: `%APPDATA%\Claude\claude_desktop_config.json`
- Linux: `~/.config/Claude/claude_desktop_config.json`

```json
{
  "mcpServers": {
    "bitaxe-radar": {
      "command": "node",
      "args": ["/path/to/bitaxe-radar/worker/scripts/mcp_stdio.mjs"]
    }
  }
}
```

Quit Claude Desktop fully and open it again. The Bitaxe Radar tools should appear in the connector list.

If your Claude Desktop build has "Add custom connector" (a remote MCP URL), paste the HTTP URL instead: `http://127.0.0.1:8787/mcp` while the local server is running, or the workers.dev URL after deploy. The server does not use sessions. Each POST stands alone, which is what a Cloudflare Worker wants.

---

## What a client sends first

1. `initialize` with `protocolVersion`, `capabilities`, and `clientInfo`. If we speak the client's version (`2025-11-25`, `2025-06-18`, or `2025-03-26`) we answer with that same version. Otherwise we answer with our newest, `2025-11-25`.
2. `notifications/initialized` (no reply body).
3. `tools/list`.
4. `tools/call` whenever the model wants data.

`ping` returns `{}`. We do not offer an SSE stream: `GET /mcp` is HTTP 405. `DELETE` is 405 because there is no session to end. A JSON array (JSON-RPC batching) is rejected. Tool mistakes such as `limit: 50` come back as `"isError": true` with a message, so the model can try again. A bad envelope (not JSON, unknown method, unknown tool name) is a JSON-RPC error (`-32700` parse, `-32600` invalid request, `-32601` method not found, `-32602` bad params or unknown tool).

---

## Tests

```bash
cd worker && npm test          # Worker tests, including MCP
python3 -m unittest discover -s tests -p "test_*.py"   # unchanged Python suite
```

`worker/test/mcp.test.mjs` covers initialize (including an old and an unknown protocol version), `tools/list`, a successful `tools/call` for all five tools, unknown tool, invalid arguments, parse errors, batches, method not found, the 32 KB cap, origin checks, the rate limit, the Worker route, and the local stdio and HTTP entry points.
