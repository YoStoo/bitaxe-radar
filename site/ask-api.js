// Shared Ask helper. window.RADAR_ASK = {url, names?, affiliate?} is set by build_site.py on every page.
// ask(question, history?, signal?, opts?) -> Promise<{ok, answer, models_mentioned, confidence, in_data, data_updated, error, status?}>
// history is optional: [{role:"user"|"assistant", content:"..."}, ...] (last ~6 turns).
// opts.onRetry is called if /ask returns HTTP 429 and we retry once after a short backoff.
// modelName(id) -> friendly label from RADAR_ASK.names, else window.RADAR, else the id.
(function (w) {
  "use strict";
  var MAX = 300;
  var RETRY_MS = 1200;
  var radarWait = null;

  function modelName(id) {
    var names = (w.RADAR_ASK && w.RADAR_ASK.names) || {};
    if (names[id]) return names[id];
    var m = w.RADAR && w.RADAR.latest && w.RADAR.latest.models && w.RADAR.latest.models[id];
    if (m && m.name) return String(m.name).replace(/\s*\(.*\)\s*$/, "").trim();
    return id;
  }

  function pageModel() {
    var m = (w.location && w.location.pathname || "").match(/^\/models\/([^\/]+)\/?$/);
    return m ? decodeURIComponent(m[1]) : "";
  }

  function parseRadar(text) {
    var i = String(text || "").indexOf("=");
    if (i < 0) return null;
    try { return JSON.parse(String(text).slice(i + 1).trim().replace(/;\s*$/, "")); }
    catch (e) { return null; }
  }

  function loadRadar() {
    if (w.RADAR && w.RADAR.latest) return Promise.resolve(w.RADAR);
    if (radarWait) return radarWait;
    radarWait = fetch("/data.js").then(function (r) {
      if (!r.ok) throw new Error("data.js");
      return r.text();
    }).then(function (text) {
      var data = parseRadar(text);
      if (data && data.latest) w.RADAR = data;
      return w.RADAR || null;
    }).catch(function () { return w.RADAR || null; });
    return radarWait;
  }

  function affUrlKey(url) {
    var base = String(url || "").split("#")[0].split("?")[0].replace(/\/+$/, "");
    if (/\/aff\/\d+$/.test(base)) base = base.replace(/\/aff\/\d+$/, "");
    return base;
  }

  function skipAffiliate(url) {
    var skip = (w.RADAR_ASK && w.RADAR_ASK.affiliateSkip) || w.AFFILIATE_SKIP || [];
    var key = affUrlKey(url), i;
    for (i = 0; i < skip.length; i++) {
      if (affUrlKey(skip[i]) === key) return true;
    }
    return false;
  }

  function withAff(url, code) {
    if (!url || !code || skipAffiliate(url)) return url;
    if (code.charAt(code.length - 1) === "/") {
      var base = url, rest = "", frag = "";
      var q = url.indexOf("?");
      if (q >= 0) { base = url.slice(0, q); rest = url.slice(q); }
      else {
        var h = url.indexOf("#");
        if (h >= 0) { base = url.slice(0, h); frag = url.slice(h); }
      }
      code = code.replace(/^\/+|\/+$/g, "") + "/";
      if (base.replace(/\/+$/, "").slice(-(code.length + 1)) !== "/" + code.replace(/\/+$/, "")) {
        base = base.replace(/\/+$/, "") + "/" + code;
      }
      return base + rest + frag;
    }
    return url + (url.indexOf("?") >= 0 ? "&" : "?") + code;
  }

  function fmtUsd(n) {
    if (typeof n !== "number" || !isFinite(n)) return "";
    return Math.abs(n - Math.round(n)) < 0.001 ? "$" + Math.round(n) : "$" + n.toFixed(2);
  }

  function cheapestBuy(id) {
    var latest = w.RADAR && w.RADAR.latest;
    if (!latest || !id) return null;
    var offers = (latest.offers || []).filter(function (o) {
      return o.model === id && o.in_stock && !o.stale && typeof o.price_usd_approx === "number" && o.url;
    }).sort(function (a, b) { return a.price_usd_approx - b.price_usd_approx; });
    var best = offers[0];
    if (!best) return null;
    var affMap = (w.RADAR_ASK && w.RADAR_ASK.affiliate) || {};
    var code = affMap[best.seller] || "";
    var shop = (latest.sellers && latest.sellers[best.seller] && latest.sellers[best.seller].name) || best.seller;
    var affiliate = !!code && !skipAffiliate(best.url);
    return {
      href: withAff(best.url, affiliate ? code : ""),
      shop: shop,
      seller: best.seller,
      model: id,
      price: best.price_usd_approx,
      affiliate: affiliate,
      label: "Cheapest: " + fmtUsd(best.price_usd_approx) + " at " + shop + " →"
    };
  }

  function askOnce(body, signal) {
    var cfg = w.RADAR_ASK;
    var opts = {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body)
    };
    if (signal) opts.signal = signal;
    return fetch(cfg.url, opts).then(function (r) {
      return r.json().then(function (d) {
        if (!d || typeof d !== "object") return { ok: false, status: r.status, error: "Ask isn't reachable right now. Try again later." };
        d.status = r.status;
        return d;
      }, function () {
        return { ok: false, status: r.status, error: "Ask isn't reachable right now. Try again later." };
      });
    }).catch(function (err) {
      if (err && err.name === "AbortError") return { ok: false, aborted: true };
      return { ok: false, error: "Ask isn't reachable right now. Try again later." };
    });
  }

  function dailyCap(d) {
    return !!(d && typeof d.error === "string" && /today's limit/i.test(d.error));
  }

  // signal is optional (AbortSignal). It is not sent to the Worker; it only cancels the browser fetch.
  function ask(question, history, signal, extra) {
    var cfg = w.RADAR_ASK;
    extra = extra || {};
    if (!cfg || !cfg.url) return Promise.resolve({ ok: false, error: "Ask isn't set up on this page." });
    var q = String(question || "").replace(/\s+/g, " ").trim();
    if (!q) return Promise.resolve({ ok: false, error: "Please type a question." });
    if (q.length > MAX) return Promise.resolve({ ok: false, error: "Keep it under " + MAX + " characters." });
    var body = { question: q };
    if (Array.isArray(history) && history.length) body.history = history;
    var mid = extra.pageModel || pageModel();
    if (mid) body.page_model = mid;

    function run(retried) {
      return askOnce(body, signal).then(function (d) {
        if (d && d.status === 429 && !retried && !dailyCap(d) && !(signal && signal.aborted)) {
          if (typeof extra.onRetry === "function") extra.onRetry();
          return new Promise(function (resolve) { setTimeout(resolve, RETRY_MS); }).then(function () {
            if (signal && signal.aborted) return { ok: false, aborted: true };
            return run(true);
          });
        }
        return d;
      });
    }
    return run(false);
  }

  w.RadarAsk = {
    ask: ask, MAX: MAX, modelName: modelName, pageModel: pageModel,
    loadRadar: loadRadar, cheapestBuy: cheapestBuy, withAff: withAff, skipAffiliate: skipAffiliate
  };
})(window);
