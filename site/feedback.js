/* Slide-up visitor feedback. No cookies. Stores only helpful, page, comment. */
(function () {
  "use strict";
  var KEY = "radarFeedbackDone";
  var ENDPOINT = "https://bitaxe-radar-alerts.bitaxeradar.workers.dev/feedback";
  try { if (localStorage.getItem(KEY) === "1") return; } catch (e) {}

  var shown = false;
  var root = null;

  function markDone() {
    try { localStorage.setItem(KEY, "1"); } catch (e) {}
  }

  function hide() {
    if (root) root.hidden = true;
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
    if (shown) return;
    shown = true;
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

  function maybeScroll() {
    var doc = document.documentElement;
    var max = Math.max(1, (doc.scrollHeight || 0) - window.innerHeight);
    if ((window.scrollY || window.pageYOffset || 0) >= max * 0.5) showCard();
  }

  setTimeout(showCard, 25000);
  window.addEventListener("scroll", maybeScroll, { passive: true });
})();
