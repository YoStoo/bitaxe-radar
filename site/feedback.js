/* Slide-up visitor feedback. No cookies. Stores only helpful, page, comment. */
(function () {
  "use strict";
  var KEY = "radarFeedbackDone";
  var ENDPOINT = "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/feedback";
  var DELAY_MS = 80000;
  var MIN_SCROLL_PX = 240;
  var MIN_SCROLL_RATIO = 0.28;
  try { if (localStorage.getItem(KEY) === "1") return; } catch (e) {}

  var shown = false;
  var dismissed = false;
  var root = null;
  var started = Date.now();
  var pendingAsk = false;

  function markDone() {
    dismissed = true;
    try { localStorage.setItem(KEY, "1"); } catch (e) {}
  }

  function hide() {
    if (root) root.hidden = true;
  }

  function askIsOpen() {
    var askRoot = document.getElementById("radar-ask-root");
    if (askRoot && askRoot.classList.contains("ra-open")) return true;
    var bubble = document.getElementById("radar-ask-bubble");
    return !!(bubble && bubble.getAttribute("aria-expanded") === "true");
  }

  function send(helpful, comment) {
    var body = JSON.stringify({
      helpful: !!helpful,
      page: location.pathname || "/",
      comment: String(comment || "").slice(0, 500)
    });
    try {
      fetch(ENDPOINT, { method: "POST", body: body, keepalive: true, headers: { "Content-Type": "text/plain" } });
    } catch (e) {}
  }

  function showThanks() {
    root.innerHTML = '<p class="fb-thanks">Thanks!</p>';
    markDone();
    setTimeout(hide, 1800);
  }

  function showNote(helpful) {
    var label = helpful ? "Anything else we should know? (optional)" : "What was missing or confusing?";
    root.innerHTML =
      '<button type="button" class="fb-x" aria-label="Close feedback">×</button>' +
      '<p class="fb-q">' + label + "</p>" +
      '<form class="fb-form"><label class="sr" for="fb-note">Your note</label>' +
      '<textarea id="fb-note" maxlength="500" rows="2" placeholder="Optional note"></textarea>' +
      '<button type="submit" class="btn sm">Submit</button></form>';
    root.querySelector(".fb-x").addEventListener("click", function () { markDone(); hide(); });
    root.querySelector("form").addEventListener("submit", function (e) {
      e.preventDefault();
      send(helpful, root.querySelector("#fb-note").value);
      showThanks();
    });
    root.querySelector("#fb-note").focus();
  }

  function showCard() {
    if (shown || dismissed) return;
    shown = true;
    pendingAsk = false;
    root = document.createElement("div");
    root.id = "radar-feedback";
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-label", "Quick feedback");
    root.innerHTML =
      '<button type="button" class="fb-x" aria-label="Close feedback">×</button>' +
      '<p class="fb-q">Did you find what you were looking for?</p>' +
      '<div class="fb-actions">' +
        '<button type="button" class="btn sm" data-fb="yes">Yes</button>' +
        '<button type="button" class="btn ghost sm" data-fb="no">No</button>' +
      "</div>";
    document.body.appendChild(root);
    root.querySelector(".fb-x").addEventListener("click", function () { markDone(); hide(); });
    root.querySelector('[data-fb="yes"]').addEventListener("click", function () { showNote(true); });
    root.querySelector('[data-fb="no"]').addEventListener("click", function () { showNote(false); });
  }

  function timeReady() {
    return Date.now() - started >= DELAY_MS;
  }

  function scrollReady() {
    var y = window.scrollY || window.pageYOffset || 0;
    var doc = document.documentElement;
    var max = Math.max(0, (doc.scrollHeight || 0) - window.innerHeight);
    if (max < 80) return true;
    return y >= MIN_SCROLL_PX || y >= max * MIN_SCROLL_RATIO;
  }

  function syncAskVisibility() {
    if (!root || dismissed) return;
    if (askIsOpen()) {
      root.hidden = true;
      return;
    }
    if (shown) root.hidden = false;
  }

  function maybeShow() {
    if (dismissed) return;
    if (shown) {
      syncAskVisibility();
      return;
    }
    if (!timeReady() || !scrollReady()) return;
    if (askIsOpen()) {
      pendingAsk = true;
      return;
    }
    showCard();
  }

  function watchAsk() {
    var askRoot = document.getElementById("radar-ask-root");
    if (!askRoot || typeof MutationObserver !== "function") return;
    var obs = new MutationObserver(function () {
      if (askIsOpen()) {
        pendingAsk = pendingAsk || (!shown && timeReady() && scrollReady());
        syncAskVisibility();
        return;
      }
      if (pendingAsk || shown) maybeShow();
      syncAskVisibility();
    });
    obs.observe(askRoot, { attributes: true, attributeFilter: ["class"] });
    var bubble = document.getElementById("radar-ask-bubble");
    if (bubble) obs.observe(bubble, { attributes: true, attributeFilter: ["aria-expanded"] });
  }

  setTimeout(maybeShow, DELAY_MS);
  window.addEventListener("scroll", maybeShow, { passive: true });
  window.addEventListener("resize", maybeShow, { passive: true });
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", watchAsk);
  } else {
    watchAsk();
  }
  setTimeout(watchAsk, 0);
})();
