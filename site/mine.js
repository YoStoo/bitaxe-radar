/* Should I mine? Profit calculator. Mirrors the formulas in tests/test_mining_calc.py.
   Live inputs: mempool.space prices + 3-day hashrate. Falls back to window.RADAR_MINE baked at build time. */
(function (root) {
  var DPM = 365 / 12;
  var BLOCKS_PER_DAY = 144;
  var BLOCK_SECONDS = 600;

  function hashpriceUsdPerThDay(net) {
    var networkTh = net.network_hashrate_hs / 1e12;
    if (!(networkTh > 0) || !(net.btc_usd > 0)) return null;
    var blockBtc = (net.subsidy_btc || 3.125) + (net.avg_fees_btc || 0);
    return (BLOCKS_PER_DAY * blockBtc * net.btc_usd) / networkTh;
  }

  function estimate(miner, net, kwh, opts) {
    opts = opts || {};
    var btc = opts.btcUsd > 0 ? opts.btcUsd : net.btc_usd;
    if (opts.doubleBtc) btc = btc * 2;
    var live = { network_hashrate_hs: net.network_hashrate_hs, subsidy_btc: net.subsidy_btc || 3.125,
                 avg_fees_btc: net.avg_fees_btc || 0, btc_usd: btc };
    var hp = hashpriceUsdPerThDay(live);
    var revDay = hp == null ? null : miner.ths * hp;
    var powerDay = miner.watts / 1000 * 24 * kwh;
    var netDay = revDay == null ? null : revDay - powerDay;
    var price = opts.price > 0 ? opts.price : miner.price;
    var payback = (netDay != null && netDay > 0 && price > 0) ? price / (netDay * DPM) : null;
    var soloYears = null;
    if (miner.solo && miner.ths > 0 && net.network_hashrate_hs > 0) {
      soloYears = (net.network_hashrate_hs / (miner.ths * 1e12)) * BLOCK_SECONDS / (365.25 * 24 * 3600);
    }
    return {
      hashprice: hp, btcUsd: btc, revDay: revDay, revMonth: revDay == null ? null : revDay * DPM,
      powerDay: powerDay, powerMonth: powerDay * DPM,
      netDay: netDay, netMonth: netDay == null ? null : netDay * DPM,
      paybackMonths: payback, soloYears: soloYears, price: price
    };
  }

  root.RadarMine = { hashpriceUsdPerThDay: hashpriceUsdPerThDay, estimate: estimate, DPM: DPM };
  if (typeof document === "undefined") return;

  function money(x) {
    if (x == null || !isFinite(x)) return "–";
    var sign = x < 0 ? "−" : "";
    var n = Math.abs(x);
    if (n < 10) return sign + "$" + n.toFixed(2);
    return sign + "$" + Math.round(n).toLocaleString("en-US");
  }
  function years(y) {
    if (y == null || !isFinite(y)) return "–";
    if (y < 1) return "about " + Math.max(1, Math.round(y * 12)) + " months";
    if (y < 100) return "about " + y.toFixed(1) + " years";
    return "about " + Math.round(y).toLocaleString("en-US") + " years";
  }
  function setText(sel, text) {
    var el = document.querySelector(sel);
    if (el) el.textContent = text;
  }

  function bind() {
    var cfg = root.RADAR_MINE;
    var form = document.getElementById("mine-form");
    if (!cfg || !form) return;
    var minerEl = document.getElementById("mine-miner");
    var kwhEl = document.getElementById("mine-kwh");
    var btcEl = document.getElementById("mine-btc");
    var priceEl = document.getElementById("mine-price");
    var doubleEl = document.getElementById("mine-double");
    var host = document.getElementById("mine-host");
    var status = document.getElementById("mine-status");
    var net = {
      network_hashrate_hs: cfg.network_hashrate_hs,
      subsidy_btc: cfg.subsidy_btc,
      avg_fees_btc: cfg.avg_fees_btc,
      btc_usd: cfg.btc_usd,
      source: "snapshot"
    };
    var rateTouched = false;

    function miner() {
      var id = minerEl.value;
      for (var i = 0; i < cfg.miners.length; i++) if (cfg.miners[i].id === id) return cfg.miners[i];
      return cfg.miners[0];
    }
    function applyQuery() {
      var q = new URLSearchParams(location.search);
      var id = q.get("miner");
      if (id) minerEl.value = id;
      if (q.get("kwh")) { kwhEl.value = q.get("kwh"); rateTouched = true; }
      if (q.get("btc")) btcEl.value = q.get("btc");
    }
    function syncMiner(changed) {
      var m = miner();
      if (!m) return;
      if (changed || !priceEl.value) priceEl.value = m.price ? String(Math.round(m.price)) : "";
      if (changed && !rateTouched) kwhEl.value = m.hosted ? "0.08" : "0.15";
      if (host) {
        host.hidden = !m.hosted;
        var link = host.querySelector("a");
        if (link && m.href) link.href = m.href;
      }
      var solo = document.getElementById("mine-solo");
      if (solo) solo.hidden = !m.solo;
    }
    function paint() {
      var m = miner();
      var kwh = parseFloat(kwhEl.value);
      if (!(kwh >= 0 && kwh <= 2)) kwh = m.hosted ? 0.08 : 0.15;
      var typedBtc = parseFloat(btcEl.value);
      var typedPrice = parseFloat(priceEl.value);
      var out = estimate(m, net, kwh, {
        btcUsd: typedBtc > 0 ? typedBtc : 0,
        doubleBtc: !!(doubleEl && doubleEl.checked),
        price: typedPrice > 0 ? typedPrice : 0
      });
      setText("[data-mine=rev-day]", money(out.revDay));
      setText("[data-mine=rev-month]", money(out.revMonth));
      setText("[data-mine=power-day]", money(out.powerDay));
      setText("[data-mine=power-month]", money(out.powerMonth));
      setText("[data-mine=net-day]", money(out.netDay));
      setText("[data-mine=net-month]", money(out.netMonth));
      setText("[data-mine=payback]", out.paybackMonths == null ? (out.netMonth != null && out.netMonth <= 0 ? "Does not pay back" : "–") : out.paybackMonths.toFixed(1) + " months");
      setText("[data-mine=solo]", years(out.soloYears));
      setText("[data-mine=hashprice]", out.hashprice == null ? "–" : "$" + out.hashprice.toFixed(4) + " / TH / day");
      setText("[data-mine=btc]", "$" + Math.round(out.btcUsd).toLocaleString("en-US"));
      setText("[data-mine=verdict]", out.netMonth == null ? "Enter a power price to see the result." :
        out.netMonth > 0 ? "At this power price it earns about " + money(out.netMonth) + " a month after electricity." :
        "At this power price electricity costs about " + money(-out.netMonth) + " a month more than it earns.");
      var netEls = document.querySelectorAll("[data-mine=net-day],[data-mine=net-month]");
      for (var i = 0; i < netEls.length; i++) {
        netEls[i].classList.toggle("pos", out.netDay != null && out.netDay > 0.005);
        netEls[i].classList.toggle("neg", out.netDay != null && out.netDay < -0.005);
      }
      if (status) {
        var eh = net.network_hashrate_hs / 1e18;
        status.textContent = (net.source === "live" ? "Live from mempool.space" : "Using the network snapshot saved at the last site build") +
          ": BTC " + money(out.btcUsd).replace("−", "") + ", network about " + Math.round(eh).toLocaleString("en-US") +
          " EH/s, hashprice " + (out.hashprice == null ? "–" : "$" + out.hashprice.toFixed(4)) + " per TH/s per day. Subsidy " +
          (net.subsidy_btc || 3.125) + " BTC plus recent fees. Pool fees are not deducted.";
      }
    }
    function refreshLive() {
      Promise.all([
        fetch("https://mempool.space/api/v1/prices").then(function (r) { if (!r.ok) throw new Error("prices"); return r.json(); }),
        fetch("https://mempool.space/api/v1/mining/hashrate/3d").then(function (r) { if (!r.ok) throw new Error("hashrate"); return r.json(); })
      ]).then(function (pair) {
        var usd = Number(pair[0] && pair[0].USD);
        var hs = Number(pair[1] && pair[1].currentHashrate);
        if (!(usd > 1000 && usd < 10000000 && hs > 1e20 && hs < 1e23)) throw new Error("implausible");
        net.btc_usd = usd;
        net.network_hashrate_hs = hs;
        net.source = "live";
        paint();
      }).catch(function () {
        net.source = "snapshot";
        paint();
      });
    }

    applyQuery();
    syncMiner(false);
    if (!kwhEl.value) kwhEl.value = miner().hosted ? "0.08" : "0.15";
    minerEl.addEventListener("change", function () { syncMiner(true); paint(); });
    kwhEl.addEventListener("input", function () { rateTouched = true; paint(); });
    btcEl.addEventListener("input", paint);
    priceEl.addEventListener("input", paint);
    if (doubleEl) doubleEl.addEventListener("change", paint);
    form.addEventListener("submit", function (e) { e.preventDefault(); });
    form.hidden = false;
    paint();
    refreshLive();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", bind);
  else bind();
})(typeof window !== "undefined" ? window : globalThis);
