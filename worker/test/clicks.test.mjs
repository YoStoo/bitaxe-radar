// Run: node test/clicks.test.mjs   (Node >= 20, no deps; in-memory D1 stand-in)
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { parseClick, KNOWN_SHOPS, resetClickSchemaFlag, utcDay } from "../src/clicks.js";

function fakeD1() {
  const rows = new Map();
  const key = (day, shop, model, page, affiliate) => [day, shop, model, page, affiliate].join("\t");
  const api = {
    rows,
    async exec() { return {}; },
    prepare(sql) {
      const stmt = {
        _args: [],
        bind(...args) { stmt._args = args; return stmt; },
        async run() {
          if (sql.includes("INSERT INTO clicks")) {
            const [day, shop, model, page, affiliate] = stmt._args;
            const k = key(day, shop, model, page, affiliate);
            const cur = rows.get(k) || { day, shop, model, page, affiliate, n: 0 };
            cur.n += 1;
            rows.set(k, cur);
          }
          return { success: true };
        },
        async all() {
          const from = stmt._args[0];
          const list = [...rows.values()].filter((r) => r.day >= from);
          const sum = (arr, pred) => arr.filter(pred).reduce((n, r) => n + r.n, 0);
          if (sql.includes("GROUP BY shop")) {
            const shops = [...new Set(list.map((r) => r.shop))];
            const results = shops.map((shop) => ({
              shop,
              clicks: sum(list, (r) => r.shop === shop),
              affiliate_clicks: sum(list, (r) => r.shop === shop && r.affiliate === 1),
            })).sort((a, b) => b.clicks - a.clicks || a.shop.localeCompare(b.shop));
            return { results };
          }
          if (sql.includes("GROUP BY model")) {
            const models = [...new Set(list.filter((r) => r.model).map((r) => r.model))];
            const results = models.map((model) => ({ model, clicks: sum(list, (r) => r.model === model) }))
              .sort((a, b) => b.clicks - a.clicks || a.model.localeCompare(b.model));
            return { results };
          }
          if (sql.includes("GROUP BY page")) {
            const pages = [...new Set(list.map((r) => r.page))];
            const results = pages.map((page) => ({ page, clicks: sum(list, (r) => r.page === page) }))
              .sort((a, b) => b.clicks - a.clicks || a.page.localeCompare(b.page));
            return { results };
          }
          if (sql.includes("GROUP BY day")) {
            const days = [...new Set(list.map((r) => r.day))].sort();
            return { results: days.map((day) => ({ day, clicks: sum(list, (r) => r.day === day) })) };
          }
          return { results: [] };
        },
        async first() {
          const from = stmt._args[0];
          const clicks = [...rows.values()].filter((r) => r.day >= from).reduce((n, r) => n + r.n, 0);
          return { clicks };
        },
      };
      return stmt;
    },
  };
  return api;
}

resetClickSchemaFlag();
const db = fakeD1();
let rateOk = true;
const env = {
  CLICKS_DB: db,
  CLICKS_TOKEN: "owner-token-test",
  CLICK_RATE_LIMITER: { limit: async () => ({ success: rateOk }) },
};

const post = (obj, extra = {}) => worker.fetch(new Request("https://w.example/click", {
  method: "POST",
  headers: { "Content-Type": "text/plain", Origin: "https://bitaxeradar.com", ...extra },
  body: typeof obj === "string" ? obj : JSON.stringify(obj),
}), env);

assert.deepEqual(parseClick({ shop: "solosatoshi", model: "bitaxe-gamma", page: "/models/bitaxe-gamma/", affiliate: true }),
  { shop: "solosatoshi", model: "bitaxe-gamma", page: "/models/bitaxe-gamma/", affiliate: 1 });
assert.equal(parseClick({ shop: "not-a-shop", page: "/" }).error, "Unknown shop.");
assert.equal(parseClick({ shop: "solosatoshi", model: "<script>", page: "/" }).error, "Bad miner id.");
assert.equal(parseClick({ shop: "solosatoshi", page: "https://evil.example/" }).error, "Bad page path.");
assert.equal(parseClick({ shop: "SOLOsatoshi", page: "/deals/?utm=1" }).page, "/deals/");
assert.ok(KNOWN_SHOPS.includes("powermining"));

let r = await post({ shop: "solosatoshi", model: "bitaxe-gamma", page: "/models/bitaxe-gamma/", affiliate: true });
assert.equal(r.status, 204);
assert.equal(r.headers.get("Access-Control-Allow-Origin"), "https://bitaxeradar.com");
r = await post({ shop: "solosatoshi", model: "bitaxe-gamma", page: "/models/bitaxe-gamma/", affiliate: 1 });
assert.equal(r.status, 204);
r = await post({ shop: "bitcoinmerch", page: "/", affiliate: false });
assert.equal(r.status, 204);
assert.equal([...db.rows.values()].reduce((n, row) => n + row.n, 0), 3);
assert.equal([...db.rows.values()].find((row) => row.shop === "solosatoshi").n, 2);
assert.ok([...db.rows.values()].every((row) => row.day === utcDay()));
assert.ok([...db.rows.values()].every((row) => !("ip" in row) && !("ua" in row)));

assert.equal((await post({ shop: "solosatoshi", page: "/" }, { Origin: "https://evil.example" })).status, 403);
assert.equal((await worker.fetch(new Request("https://w.example/click", {
  method: "POST", headers: { "Content-Type": "text/plain" }, body: JSON.stringify({ shop: "solosatoshi", page: "/" }),
}), env)).status, 403);
assert.equal((await post({ shop: "nope", page: "/" })).status, 400);
assert.equal((await post("not-json")).status, 400);

rateOk = false;
assert.equal((await post({ shop: "solosatoshi", page: "/" })).status, 429);
rateOk = true;

r = await worker.fetch(new Request("https://w.example/clicks?days=7"), env);
assert.equal(r.status, 401);
r = await worker.fetch(new Request("https://w.example/clicks?days=7", { headers: { Authorization: "Bearer wrong-token-test" } }), env);
assert.equal(r.status, 401);
r = await worker.fetch(new Request("https://w.example/clicks?days=7", { headers: { Authorization: "Bearer owner-token-test" } }), env);
assert.equal(r.status, 200);
const report = await r.json();
assert.equal(report.total, 3);
assert.equal(report.days, 7);
assert.equal(report.by_shop[0].shop, "solosatoshi");
assert.equal(report.by_shop[0].clicks, 2);
assert.equal(report.by_shop[0].affiliate_clicks, 2);
assert.equal(report.by_miner[0].model, "bitaxe-gamma");
assert.ok(report.by_page.some((p) => p.page === "/models/bitaxe-gamma/" && p.clicks === 2));
assert.ok(!JSON.stringify(report).includes("owner-token"));

r = await worker.fetch(new Request("https://w.example/click", { method: "OPTIONS", headers: { Origin: "https://www.bitaxeradar.com" } }), env);
assert.equal(r.status, 204);

const noDb = { CLICKS_TOKEN: "owner-token-test" };
r = await worker.fetch(new Request("https://w.example/click", {
  method: "POST", headers: { Origin: "https://bitaxeradar.com", "Content-Type": "text/plain" },
  body: JSON.stringify({ shop: "solosatoshi", page: "/" }),
}), noDb);
assert.equal(r.status, 503);

console.log("click tests: all passed");
