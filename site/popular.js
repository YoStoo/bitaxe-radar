/* Homepage Most Popular Miners carousel. Pages by the visible card count. */
(function () {
  "use strict";
  var track = document.getElementById("pop-track");
  if (!track) return;
  var prev = document.querySelector("[data-pop-prev]");
  var next = document.querySelector("[data-pop-next]");
  var reduce = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function metrics() {
    var card = track.querySelector(".pop-card");
    if (!card) return { step: track.clientWidth, max: 0 };
    var styles = window.getComputedStyle(track);
    var gap = parseFloat(styles.columnGap || styles.gap) || 12;
    var width = card.getBoundingClientRect().width;
    var visible = Math.max(1, Math.round((track.clientWidth + gap) / (width + gap)));
    return { step: visible * (width + gap), max: Math.max(0, track.scrollWidth - track.clientWidth) };
  }

  function sync() {
    var m = metrics();
    if (prev) prev.disabled = track.scrollLeft <= 2;
    if (next) next.disabled = track.scrollLeft >= m.max - 2;
  }

  function go(dir) {
    track.scrollBy({ left: dir * metrics().step, behavior: reduce ? "auto" : "smooth" });
  }

  if (prev) prev.addEventListener("click", function () { go(-1); });
  if (next) next.addEventListener("click", function () { go(1); });
  track.addEventListener("scroll", sync, { passive: true });
  window.addEventListener("resize", sync);
  sync();
})();
