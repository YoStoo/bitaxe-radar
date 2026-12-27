// Run: node test/feedback.test.mjs
import assert from "node:assert/strict";
import worker from "../src/index.js";
import { parseFeedback, resetFeedbackSchemaFlag } from "../src/feedback.js";

function fakeD1() {
  const rows = [];
  return {
    rows,
    async exec() { return {}; },
    prepare(sql) {
      const stmt = {
        _args: [],
        bind(...args) { stmt._args = args; return stmt; },
        async run() {
          if (sql.includes("INSERT INTO feedback")) {
            const [helpful, page, comment, created_at] = stmt._args;
            rows.push({ id: rows.length + 1, helpful, page, comment, created_at });
          }
          return { success: true };
        },
        async all() {
          const limit = stmt._args[0] || 50;
          const results = rows.slice().reverse().slice(0, limit).map((r) => ({
            helpful: r.helpful, page: r.page, comment: r.comment, created_at: r.created_at,
          }));
          return { results };
        },
        async first() {
          return {
            helpful: rows.filter((r) => r.helpful === 1).length,
            not_helpful: rows.filter((r) => r.helpful === 0).length,
            total: rows.length,
          };
        },
      };
      return stmt;
    },
  };
}

resetFeedbackSchemaFlag();
const db = fakeD1();
let rateOk = true;
const env = {
  CLICKS_DB: db,
  CLICKS_TOKEN: "owner-token-test",
  CLICK_RATE_LIMITER: { limit: async () => ({ success: rateOk }) },
};

const post = (obj, extra = {}) => worker.fetch(new Request("https://w.example/feedback", {
  method: "POST",
  headers: { "Content-Type": "text/plain", Origin: "https://bitaxeradar.com", ...extra },
  body: typeof obj === "string" ? obj : JSON.stringify(obj),
}), env);

assert.deepEqual(parseFeedback({ helpful: true, page: "/models/bitaxe-gamma/", comment: "ok" }),
  { helpful: 1, page: "/models/bitaxe-gamma/", comment: "ok" });
assert.equal(parseFeedback({ helpful: "maybe", page: "/" }).error, "helpful must be true or false.");
assert.equal(parseFeedback({ helpful: false, page: "https://evil.example/" }).error, "Bad page path.");
assert.equal(parseFeedback({ helpful: false, page: "/", comment: "x".repeat(501) }).error, "Comment is too long.");

let r = await post({ helpful: false, page: "/models/bitaxe-gamma/", comment: "Need shipping cost" });
assert.equal(r.status, 204);
r = await post({ helpful: true, page: "/miners/", comment: "" });
assert.equal(r.status, 204);
assert.equal(db.rows.length, 2);
assert.equal(db.rows[0].helpful, 0);
assert.equal(db.rows[0].page, "/models/bitaxe-gamma/");
assert.ok(db.rows.every((row) => !("ip" in row) && !("ua" in row)));

assert.equal((await post({ helpful: true, page: "/" }, { Origin: "https://evil.example" })).status, 403);
assert.equal((await post("not-json")).status, 400);
assert.equal((await post({ helpful: true, page: "/", comment: "x".repeat(501) })).status, 400);

rateOk = false;
assert.equal((await post({ helpful: true, page: "/" })).status, 429);
rateOk = true;

r = await worker.fetch(new Request("https://w.example/feedback"), env);
assert.equal(r.status, 401);
r = await worker.fetch(new Request("https://w.example/feedback", { headers: { Authorization: "Bearer wrong-token-test" } }), env);
assert.equal(r.status, 401);
r = await worker.fetch(new Request("https://w.example/feedback", { headers: { Authorization: "Bearer owner-token-test" } }), env);
assert.equal(r.status, 200);
const report = await r.json();
assert.equal(report.total, 2);
assert.equal(report.helpful, 1);
assert.equal(report.not_helpful, 1);
assert.equal(report.recent[0].page, "/miners/");
assert.equal(report.recent[1].comment, "Need shipping cost");
assert.ok(!JSON.stringify(report).includes("owner-token"));

console.log("feedback tests: all passed");
