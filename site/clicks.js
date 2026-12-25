// Count outbound shop clicks. Fire-and-forget: never blocks or delays the shop page.
// No cookies. The Worker stores daily totals only (shop, miner, page, affiliate flag).
(function () {
  "use strict";
  var ENDPOINT = "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/click";

  function send(a) {
    var shop = a.getAttribute("data-shop");
    if (!shop) return;
    var body = JSON.stringify({
      shop: shop,
      model: a.getAttribute("data-model") || "",
      page: location.pathname || "/",
      affiliate: a.getAttribute("data-aff") === "1"
    });
    try {
      if (navigator.sendBeacon) {
        navigator.sendBeacon(ENDPOINT, new Blob([body], { type: "text/plain" }));
        return;
      }
    } catch (e) {}
    try {
      fetch(ENDPOINT, { method: "POST", body: body, keepalive: true, headers: { "Content-Type": "text/plain" } });
    } catch (e) {}
  }

  function onActivate(e) {
    if (e.defaultPrevented) return;
    if (e.type === "click" && e.button !== 0) return;
    if (e.type === "auxclick" && e.button !== 1) return;
    var t = e.target;
    var a = t && t.closest ? t.closest("a[data-shop]") : null;
    if (a) send(a);
  }

  document.addEventListener("click", onActivate, true);
  document.addEventListener("auxclick", onActivate, true);
})();
