/* Glossary search and category pills. Vanilla JS, no dependencies. */
(function () {
  var q = document.getElementById("g-q");
  var list = document.getElementById("g-list");
  var empty = document.getElementById("g-empty");
  var count = document.getElementById("g-count");
  if (!q || !list) return;
  var items = [].slice.call(list.querySelectorAll("[data-term]"));
  var pills = [].slice.call(document.querySelectorAll("[data-gcat]"));
  var cat = "";

  function run() {
    var needle = (q.value || "").trim().toLowerCase();
    var shown = 0;
    items.forEach(function (el) {
      var hay = (el.getAttribute("data-term") + " " + el.textContent).toLowerCase();
      var okCat = !cat || el.getAttribute("data-cat") === cat;
      var okQ = !needle || hay.indexOf(needle) !== -1;
      var on = okCat && okQ;
      el.hidden = !on;
      if (on) shown++;
    });
    if (empty) empty.hidden = shown !== 0;
    if (count) count.textContent = shown + " of " + items.length + " terms";
  }

  q.addEventListener("input", run);
  pills.forEach(function (btn) {
    btn.addEventListener("click", function () {
      cat = btn.getAttribute("data-gcat") || "";
      pills.forEach(function (b) {
        var on = b === btn;
        b.setAttribute("aria-pressed", on ? "true" : "false");
        b.classList.toggle("on", on);
      });
      run();
    });
  });
  run();
})();
