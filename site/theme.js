/* Light / dark theme. Default is dark. The choice is stored in localStorage as radar-theme.
   A tiny inline script in <head> applies the saved theme before first paint. */
(function () {
  var KEY = "radar-theme";
  var root = document.documentElement;

  function current() {
    return root.getAttribute("data-theme") === "light" ? "light" : "dark";
  }

  function apply(theme) {
    var next = theme === "light" ? "light" : "dark";
    root.setAttribute("data-theme", next);
    try { localStorage.setItem(KEY, next); } catch (e) {}
    var meta = document.querySelector('meta[name="theme-color"]');
    if (meta) meta.setAttribute("content", next === "light" ? "#f4f6fb" : "#0b1222");
    var btn = document.querySelector(".theme-toggle");
    if (!btn) return;
    var going = next === "light" ? "dark" : "light";
    btn.setAttribute("aria-label", "Switch to " + going + " mode");
    btn.setAttribute("title", "Switch to " + going + " mode");
    btn.setAttribute("aria-pressed", next === "light" ? "true" : "false");
  }

  apply(current());

  document.addEventListener("click", function (e) {
    var btn = e.target.closest && e.target.closest(".theme-toggle");
    if (!btn) return;
    apply(current() === "light" ? "dark" : "light");
  });
})();
