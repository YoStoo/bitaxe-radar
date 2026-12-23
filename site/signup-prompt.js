// Lightweight signup prompt after a visitor's 2nd miner-card or deal-link click.
// Remembers dismissed / signed-up state in localStorage. Privacy browsers that block storage never throw.
(function () {
  "use strict";
  if (document.getElementById("signupPrompt")) return;

  var KEY_CLICKS = "bitaxeRadarDealClicks";
  var KEY_DISMISS = "bitaxeRadarSignupPromptDismissed";
  var KEY_SIGNED = "bitaxeRadarSignedUp";
  var KEY_PENDING = "bitaxeRadarSignupPromptPending";

  function storeGet(key) {
    try { return localStorage.getItem(key); } catch (e) { return null; }
  }
  function storeSet(key, value) {
    try { localStorage.setItem(key, value); } catch (e) {}
  }

  function blocked() {
    return storeGet(KEY_DISMISS) === "1" || storeGet(KEY_SIGNED) === "1";
  }

  function clickCount() {
    var n = parseInt(storeGet(KEY_CLICKS) || "0", 10);
    return n > 0 ? n : 0;
  }

  function signupHref() {
    return document.getElementById("alerts") ? "#alerts" : "/#alerts";
  }

  function hidePrompt() {
    var el = document.getElementById("signupPrompt");
    if (el) el.hidden = true;
  }

  function dismissPrompt() {
    storeSet(KEY_DISMISS, "1");
    storeSet(KEY_PENDING, "0");
    hidePrompt();
  }

  function showPrompt() {
    if (blocked()) return;
    var existing = document.getElementById("signupPrompt");
    if (existing) { existing.hidden = false; return; }

    var box = document.createElement("aside");
    box.id = "signupPrompt";
    box.className = "signup-prompt";
    box.setAttribute("role", "dialog");
    box.setAttribute("aria-labelledby", "signupPromptTitle");
    box.setAttribute("aria-describedby", "signupPromptCopy");
    box.innerHTML =
      '<button type="button" class="signup-prompt-x" id="signupPromptDismiss" aria-label="Dismiss signup prompt">×</button>' +
      '<p class="signup-prompt-kicker">Free alerts</p>' +
      '<h2 id="signupPromptTitle">Want price-drop alerts?</h2>' +
      '<p id="signupPromptCopy">Get an email when a miner hits your price, plus weekly deal notes. No spam, unsubscribe in one click.</p>' +
      '<p class="signup-prompt-actions">' +
      '<a class="btn sm" id="signupPromptCta" href="' + signupHref() + '">Get price-drop alerts</a>' +
      '<button type="button" class="btn ghost sm" id="signupPromptLater">Not now</button>' +
      "</p>";
    document.body.appendChild(box);

    document.getElementById("signupPromptDismiss").addEventListener("click", dismissPrompt);
    document.getElementById("signupPromptLater").addEventListener("click", dismissPrompt);
    document.getElementById("signupPromptCta").addEventListener("click", function () {
      dismissPrompt();
      var form = document.getElementById("email");
      if (form) setTimeout(function () { try { form.focus(); } catch (e) {} }, 50);
    });
    storeSet(KEY_PENDING, "0");
  }

  function isMinerOrDealClick(node) {
    if (!node || !node.closest) return false;
    if (node.closest("#signupPrompt, #signup, #nlsignup, #alerts, .signup-prompt")) return false;
    if (node.closest("article.card, .hero-pick, .dotd, .cta, .buyrow")) return true;
    var a = node.closest("a");
    if (!a) return false;
    var href = a.getAttribute("href") || "";
    if (href.indexOf("/models/") !== -1) return true;
    if (href.indexOf("/deals") !== -1) return true;
    var rel = a.getAttribute("rel") || "";
    if (a.target === "_blank" && rel.indexOf("nofollow") !== -1) return true;
    return false;
  }

  function leavesPage(node) {
    var a = node && node.closest ? node.closest("a") : null;
    if (!a) return false;
    if (a.target === "_blank") return false;
    var href = a.getAttribute("href") || "";
    if (!href || href.charAt(0) === "#") return false;
    return true;
  }

  function onQualifyingClick(node) {
    if (blocked()) return;
    var next = clickCount() + 1;
    storeSet(KEY_CLICKS, String(next));
    if (next >= 2) {
      storeSet(KEY_PENDING, "1");
      // Same-tab navigations unload this page, so the next page shows the prompt from the pending flag.
      if (!leavesPage(node)) showPrompt();
    }
  }

  document.addEventListener("click", function (e) {
    if (blocked()) return;
    if (isMinerOrDealClick(e.target)) onQualifyingClick(e.target);
  }, true);

  // After a 2nd click that navigated away, show once on the next page. Do not re-open on later visits.
  if (!blocked() && storeGet(KEY_PENDING) === "1") {
    showPrompt();
  }
})();
