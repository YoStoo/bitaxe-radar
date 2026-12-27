// Floating "Ask Bitaxe Radar" chat bubble on every page. Uses window.RadarAsk (ask-api.js).
// Chips (example questions) show once per browser; dismissal is stored in sessionStorage.
(function () {
  "use strict";
  if (!window.RadarAsk || document.getElementById("radar-ask-root")) return;

  var SS_TEASER = "radarAskTeaserDismissed";
  var LS_HIST = "radarAskHistory"; // sessionStorage: follows you around this tab
  var CHIP_DELAY_MS = 3000;
  var CHIP_CYCLE_MS = 5500;
  var ASK_TIMEOUT_MS = 28000;
  var EXAMPLES = [
    "What's the cheapest Bitaxe Gamma right now?",
    "Which miner is quiet enough for a bedroom?",
    "Do I need a separate power supply for a Bitaxe?"
  ];

  var reduceMotion = false;
  try { reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches; } catch (e) {}

  function isMobile() {
    try { return window.matchMedia("(max-width: 520px)").matches; } catch (e) { return false; }
  }

  function isHome() {
    var p = location.pathname || "/";
    return p === "/" || p === "/index.html";
  }

  function modelContext() {
    var m = location.pathname.match(/^\/models\/([^\/]+)\/?$/);
    if (!m) return null;
    var id = decodeURIComponent(m[1]);
    var h = document.querySelector("main h1, h1");
    var name = h ? h.textContent.replace(/\s+/g, " ").trim() : (window.RadarAsk.modelName(id) || id);
    name = name.replace(/\s*\(.*\)\s*$/, "").trim() || name;
    return { id: id, name: name };
  }

  function chipList() {
    var ctx = modelContext();
    if (ctx) {
      return [
        "Is the " + ctx.name + " a good first solo miner?",
        "Does the " + ctx.name + " need 240V or a normal wall outlet?",
        "What's the cheapest " + ctx.name + " right now?",
        "Do I need a separate power supply for the " + ctx.name + "?"
      ];
    }
    return EXAMPLES.slice();
  }

  function chipsDismissed() {
    try { return sessionStorage.getItem(SS_TEASER) === "1"; } catch (e) { return false; }
  }
  function dismissChips() {
    try { sessionStorage.setItem(SS_TEASER, "1"); } catch (e) {}
    if (chipsEl) chipsEl.hidden = true;
  }

  // ---- DOM ----
  var root = document.createElement("div");
  root.id = "radar-ask-root";
  root.setAttribute("data-radar-ask", "1");

  var chipsEl = document.createElement("div");
  chipsEl.id = "radar-ask-chips";
  chipsEl.setAttribute("aria-live", "polite");
  chipsEl.hidden = true;

  var bubble = document.createElement("button");
  bubble.type = "button";
  bubble.id = "radar-ask-bubble";
  bubble.setAttribute("aria-haspopup", "dialog");
  bubble.setAttribute("aria-expanded", "false");
  bubble.setAttribute("aria-controls", "radar-ask-panel");
  bubble.title = "Ask Bitaxe Radar";
  bubble.innerHTML = '<span class="ra-ico" aria-hidden="true">' +
    '<svg viewBox="0 0 64 64" width="28" height="28" focusable="false">' +
    '<circle cx="32" cy="32" r="31" fill="#0f1a2e"/>' +
    '<g fill="none" stroke="#5b74a6" stroke-width="3.2"><circle cx="32" cy="32" r="25"/><circle cx="32" cy="32" r="16.5"/><circle cx="32" cy="32" r="8"/></g>' +
    '<path d="M32 32 L40.6 8.5 A25 25 0 0 1 53.2 18.8 Z" fill="#f7931a" fill-opacity=".55"/>' +
    '<circle cx="45" cy="17.5" r="4" fill="#f7931a"/><circle cx="32" cy="32" r="4" fill="#f7931a"/>' +
    '</svg></span><span class="ra-label">Ask</span>';
  if (!reduceMotion) bubble.classList.add("ra-bounce");

  var panel = document.createElement("div");
  panel.id = "radar-ask-panel";
  panel.setAttribute("role", "dialog");
  panel.setAttribute("aria-modal", "true");
  panel.setAttribute("aria-labelledby", "radar-ask-title");
  panel.hidden = true;

  panel.innerHTML =
    '<div class="ra-head">' +
      '<div class="ra-head-text"><strong id="radar-ask-title">Ask Bitaxe Radar</strong>' +
      '<span class="ra-sub">AI answers from today\'s miner prices</span></div>' +
      '<div class="ra-head-actions">' +
        '<button type="button" class="ra-new" aria-label="Start a new chat">New chat</button>' +
        '<button type="button" class="ra-close" aria-label="Close chat">&times;</button>' +
      '</div>' +
    '</div>' +
    '<div class="ra-msgs" id="radar-ask-msgs" aria-live="polite"></div>' +
    '<form class="ra-form" id="radar-ask-form">' +
      '<label class="sr" for="radar-ask-input">Your question</label>' +
      '<textarea id="radar-ask-input" maxlength="300" rows="2" enterkeyhint="send" placeholder="Ask about miners, prices, or which one to get…" required></textarea>' +
      '<button type="submit" class="ra-send" aria-label="Send">Ask</button>' +
    '</form>' +
    '<p class="ra-foot">AI can be wrong. Check the miner page before you buy.</p>';

  root.appendChild(chipsEl);
  root.appendChild(panel);
  root.appendChild(bubble);
  document.body.appendChild(root);

  var msgs = panel.querySelector("#radar-ask-msgs");
  var form = panel.querySelector("#radar-ask-form");
  var input = panel.querySelector("#radar-ask-input");
  var sendBtn = panel.querySelector(".ra-send");
  var closeBtn = panel.querySelector(".ra-close");
  var newBtn = panel.querySelector(".ra-new");
  var open = false;
  var busy = false;
  var lastFocus = null;
  var lockScrollY = 0;
  var vvListening = false;
  var abortCtl = null;
  var timeoutId = null;
  var timedOut = false;

  function el(tag, cls, text) {
    var n = document.createElement(tag);
    if (cls) n.className = cls;
    if (text != null) n.textContent = text;
    return n;
  }

  function escapeHtml(s) {
    return String(s || "").replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }

  function safeUrl(u) {
    if (!u) return false;
    if (u.charAt(0) === "/" && u.indexOf("//") !== 0 && /^\/[a-zA-Z0-9/_\-.~#?=&%]*$/.test(u)) return true;
    try {
      var p = new URL(u);
      return p.protocol === "http:" || p.protocol === "https:";
    } catch (e) {
      return false;
    }
  }

  function appendInline(parent, text) {
    // HTML-escape first so raw tags in the model reply can never become markup.
    text = escapeHtml(text);
    var re = /\*\*([^*]+)\*\*|\*([^*]+)\*|`([^`]+)`|\[([^\]]+)\]\(([^)]+)\)|(https?:\/\/[^\s<]+)/g;
    var last = 0, m;
    while ((m = re.exec(text))) {
      if (m.index > last) parent.appendChild(document.createTextNode(unescapeBasic(text.slice(last, m.index))));
      if (m[1] != null) parent.appendChild(el("strong", null, unescapeBasic(m[1])));
      else if (m[2] != null) parent.appendChild(el("em", null, unescapeBasic(m[2])));
      else if (m[3] != null) parent.appendChild(el("code", null, unescapeBasic(m[3])));
      else if (m[4] != null) {
        var href = unescapeBasic(m[5] || "");
        if (safeUrl(href)) {
          var a = el("a", "ra-md-link", unescapeBasic(m[4]));
          a.href = href;
          parent.appendChild(a);
        } else {
          parent.appendChild(document.createTextNode(unescapeBasic(m[0])));
        }
      } else if (m[6]) {
        var href = unescapeBasic(m[6]).replace(/[.,;:!?)]+$/, "");
        var punct = unescapeBasic(m[6]).slice(href.length);
        if (safeUrl(href)) {
          var a = el("a", "ra-md-link", href);
          a.href = href;
          parent.appendChild(a);
        } else {
          parent.appendChild(document.createTextNode(href));
        }
        if (punct) parent.appendChild(document.createTextNode(punct));
      }
      last = m.index + m[0].length;
    }
    if (last < text.length) parent.appendChild(document.createTextNode(unescapeBasic(text.slice(last))));
  }

  function unescapeBasic(s) {
    return String(s || "")
      .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
      .replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  }

  function renderMarkdown(text, rootEl) {
    var lines = String(text || "").replace(/\r\n/g, "\n").split("\n");
    var i = 0;
    while (i < lines.length) {
      if (/^\s*$/.test(lines[i])) { i++; continue; }
      var unordered = /^\s*[-*•]\s+/.test(lines[i]);
      var ordered = /^\s*\d+\.\s+/.test(lines[i]);
      if (unordered || ordered) {
        var list = el(ordered ? "ol" : "ul");
        var itemRe = ordered ? /^\s*\d+\.\s+/ : /^\s*[-*•]\s+/;
        while (i < lines.length && itemRe.test(lines[i])) {
          var li = el("li");
          appendInline(li, lines[i].replace(itemRe, ""));
          list.appendChild(li);
          i++;
        }
        rootEl.appendChild(list);
        continue;
      }
      var buf = [];
      while (i < lines.length && !/^\s*$/.test(lines[i]) && !/^\s*[-*•]\s+/.test(lines[i]) && !/^\s*\d+\.\s+/.test(lines[i])) {
        buf.push(lines[i]);
        i++;
      }
      var p = el("p");
      buf.forEach(function (line, idx) {
        if (idx) p.appendChild(el("br"));
        appendInline(p, line);
      });
      rootEl.appendChild(p);
    }
    if (!rootEl.childNodes.length) rootEl.appendChild(el("p", null, text || ""));
  }

  function scrollLatest() {
    requestAnimationFrame(function () {
      msgs.scrollTop = msgs.scrollHeight;
      var last = msgs.lastElementChild;
      if (last && last.scrollIntoView) {
        try { last.scrollIntoView({ block: "end", inline: "nearest" }); } catch (e) { last.scrollIntoView(false); }
      }
    });
  }

  function fitPanelToViewport() {
    if (!open || !isMobile()) {
      panel.style.top = panel.style.left = panel.style.right = panel.style.bottom = "";
      panel.style.height = panel.style.width = panel.style.borderRadius = "";
      return;
    }
    var vv = window.visualViewport;
    var top = vv ? vv.offsetTop : 0;
    var left = vv ? vv.offsetLeft : 0;
    var height = vv ? vv.height : window.innerHeight;
    var width = vv ? vv.width : window.innerWidth;
    var keyboardOpen = vv && vv.height < window.innerHeight * 0.8;
    var inset = keyboardOpen ? 0 : 8;
    panel.style.position = "fixed";
    panel.style.top = (top + inset) + "px";
    panel.style.left = (left + inset) + "px";
    panel.style.width = Math.max(0, width - inset * 2) + "px";
    panel.style.height = Math.max(0, height - inset * 2) + "px";
    panel.style.right = "auto";
    panel.style.bottom = "auto";
    panel.style.borderRadius = inset ? "16px" : "0";
  }

  function onViewportChange() {
    if (!open) return;
    fitPanelToViewport();
    scrollLatest();
  }

  function startViewportWatch() {
    if (vvListening) return;
    vvListening = true;
    window.addEventListener("resize", onViewportChange);
    if (window.visualViewport) {
      window.visualViewport.addEventListener("resize", onViewportChange);
      window.visualViewport.addEventListener("scroll", onViewportChange);
    }
  }

  function stopViewportWatch() {
    if (!vvListening) return;
    vvListening = false;
    window.removeEventListener("resize", onViewportChange);
    if (window.visualViewport) {
      window.visualViewport.removeEventListener("resize", onViewportChange);
      window.visualViewport.removeEventListener("scroll", onViewportChange);
    }
  }

  function lockBody() {
    if (!isMobile()) return;
    lockScrollY = window.scrollY || window.pageYOffset || 0;
    document.body.classList.add("ra-ask-lock");
    document.documentElement.classList.add("ra-ask-lock");
    document.body.style.top = "-" + lockScrollY + "px";
  }

  function unlockBody() {
    if (!document.body.classList.contains("ra-ask-lock")) return;
    document.body.classList.remove("ra-ask-lock");
    document.documentElement.classList.remove("ra-ask-lock");
    document.body.style.top = "";
    window.scrollTo(0, lockScrollY);
  }

  function loadHistory() {
    try {
      var raw = JSON.parse(sessionStorage.getItem(LS_HIST) || "[]");
      return Array.isArray(raw) ? raw.filter(function (m) {
        return m && (m.role === "user" || m.role === "assistant") && typeof m.content === "string" && m.content.trim();
      }).slice(-6) : [];
    } catch (e) { return []; }
  }
  function saveHistory(h) {
    try { sessionStorage.setItem(LS_HIST, JSON.stringify((h || []).slice(-6))); } catch (e) {}
  }
  var history = loadHistory();

  function historyForAsk() {
    return history.map(function (m) { return { role: m.role, content: m.content }; });
  }

  function noteFor(d) {
    if (d.sources && d.sources.length) return "From our guides · " + d.confidence + " confidence";
    if (d.in_data === false) return "General knowledge — not from our price data.";
    if (d.confidence === "low") return "Low confidence — double-check the miner page.";
    return "From our price data · " + d.confidence + " confidence";
  }

  function renderWelcome() {
    var tip = el("div", "ra-row ra-bot");
    var b = el("div", "ra-bubble");
    b.appendChild(el("p", null, "Ask about home Bitcoin miners — prices, stock, or which one to get. I use today's data from this site."));
    tip.appendChild(b);
    msgs.appendChild(tip);
  }

  function renderHistory() {
    msgs.textContent = "";
    if (!history.length) { renderWelcome(); return; }
    history.forEach(function (m) {
      if (m.role === "user") addUser(m.content, true);
      else addBot({
        ok: true,
        answer: m.content,
        models_mentioned: m.models_mentioned || [],
        sources: m.sources || [],
        confidence: m.confidence || "",
        in_data: m.in_data !== false,
        data_updated: m.data_updated
      }, true);
    });
  }

  function addUser(text, skipScroll) {
    var row = el("div", "ra-row ra-user");
    row.appendChild(el("div", "ra-bubble", text));
    msgs.appendChild(row);
    if (!skipScroll) scrollLatest();
  }

  function addTyping(label) {
    clearTyping();
    var row = el("div", "ra-row ra-bot ra-typing");
    row.id = "radar-ask-typing";
    var b = el("div", "ra-bubble");
    if (label) b.appendChild(el("span", "ra-retry", label));
    else b.innerHTML = "<span></span><span></span><span></span>";
    row.appendChild(b);
    msgs.appendChild(row);
    scrollLatest();
  }

  function clearTyping() {
    var t = document.getElementById("radar-ask-typing");
    if (t) t.remove();
  }

  function addBuyButtons(parent, ids) {
    if (!ids || !ids.length || !window.RadarAsk.cheapestBuy) return;
    var wrap = el("div", "ra-buys");
    ids.forEach(function (id) {
      var buy = window.RadarAsk.cheapestBuy(id);
      if (!buy) return;
      var a = el("a", "btn buy ra-buy", buy.label);
      a.href = buy.href;
      a.target = "_blank";
      a.rel = buy.affiliate ? "sponsored nofollow noopener" : "nofollow noopener";
      a.setAttribute("data-shop", buy.seller);
      a.setAttribute("data-model", buy.model);
      a.setAttribute("data-aff", buy.affiliate ? "1" : "0");
      if (buy.affiliate) {
        var mark = el("span", "aff");
        mark.title = "Affiliate link";
        mark.appendChild(el("span", null, "*"));
        a.appendChild(document.createTextNode(" "));
        a.appendChild(mark);
      }
      wrap.appendChild(a);
    });
    if (wrap.childNodes.length) parent.appendChild(wrap);
  }

  function addBot(d, skipScroll) {
    clearTyping();
    var row = el("div", "ra-row ra-bot");
    var b = el("div", "ra-bubble");
    if (!d.ok) {
      b.appendChild(el("p", null, d.error || "Something went wrong."));
      row.appendChild(b);
      msgs.appendChild(row);
      if (!skipScroll) scrollLatest();
      return;
    }
    var md = el("div", "ra-md");
    renderMarkdown(d.answer, md);
    b.appendChild(md);
    if (d.models_mentioned && d.models_mentioned.length) {
      var links = el("p", "ra-links");
      d.models_mentioned.forEach(function (id, i) {
        if (i) links.appendChild(document.createTextNode(" · "));
        var a = document.createElement("a");
        a.href = "/models/" + encodeURIComponent(id) + "/";
        a.textContent = window.RadarAsk.modelName(id);
        links.appendChild(a);
      });
      b.appendChild(links);
      addBuyButtons(b, d.models_mentioned);
    }
    if (d.sources && d.sources.length) {
      var src = el("p", "ra-links ra-sources");
      src.appendChild(document.createTextNode("Source: "));
      d.sources.forEach(function (s, i) {
        if (i) src.appendChild(document.createTextNode(" · "));
        var a = document.createElement("a");
        if (/^\/[a-z0-9\/-]*$/.test(s.url || "")) a.href = s.url;
        a.textContent = s.title;
        src.appendChild(a);
      });
      b.appendChild(src);
    }
    if (d.confidence || d.in_data === false) {
      b.appendChild(el("p", "ra-note", noteFor(d)));
    }
    row.appendChild(b);
    msgs.appendChild(row);
    if (!skipScroll) scrollLatest();
  }

  function setBusy(on) {
    busy = !!on;
    sendBtn.disabled = false;
    sendBtn.textContent = on ? "Stop" : "Ask";
    sendBtn.setAttribute("aria-label", on ? "Stop" : "Send");
  }

  function clearTimers() {
    if (timeoutId) { clearTimeout(timeoutId); timeoutId = null; }
  }

  function abortAsk() {
    if (abortCtl) {
      try { abortCtl.abort(); } catch (e) {}
    }
  }

  function openPanel(prefill, autoSend) {
    if (open) {
      if (prefill) { input.value = prefill; if (autoSend) submitQ(prefill); }
      input.focus();
      return;
    }
    lastFocus = document.activeElement;
    open = true;
    panel.hidden = false;
    bubble.setAttribute("aria-expanded", "true");
    bubble.classList.remove("ra-bounce");
    root.classList.add("ra-open");
    dismissChips();
    lockBody();
    startViewportWatch();
    fitPanelToViewport();
    if (prefill) input.value = prefill;
    setTimeout(function () {
      input.focus();
      fitPanelToViewport();
      scrollLatest();
    }, 30);
    if (autoSend && prefill) {
      var go = function () { submitQ(prefill); };
      if (paintWait) paintWait.then(go, go);
      else go();
    }
  }

  function closePanel() {
    if (!open) return;
    open = false;
    panel.hidden = true;
    bubble.setAttribute("aria-expanded", "false");
    root.classList.remove("ra-open");
    stopViewportWatch();
    fitPanelToViewport();
    queueDodge();
    unlockBody();
    if (lastFocus && lastFocus.focus) lastFocus.focus();
    else bubble.focus();
  }

  function submitQ(q) {
    q = String(q || "").replace(/\s+/g, " ").trim();
    if (!q || busy) return;
    if (q.length > window.RadarAsk.MAX) {
      addBot({ ok: false, error: "Keep it under " + window.RadarAsk.MAX + " characters." });
      return;
    }
    setBusy(true);
    input.value = "";
    addUser(q);
    addTyping();
    abortCtl = typeof AbortController === "function" ? new AbortController() : null;
    timedOut = false;
    timeoutId = setTimeout(function () { timedOut = true; abortAsk(); }, ASK_TIMEOUT_MS);
    var ready = window.RadarAsk.loadRadar ? window.RadarAsk.loadRadar() : Promise.resolve();
    ready.then(function () {
      return window.RadarAsk.ask(q, historyForAsk(), abortCtl && abortCtl.signal, {
        pageModel: window.RadarAsk.pageModel ? window.RadarAsk.pageModel() : "",
        onRetry: function () { addTyping("Retrying…"); }
      });
    }).then(function (d) {
      clearTimers();
      if (!d || d.aborted) {
        clearTyping();
        addBot({ ok: false, error: timedOut ? "Ask took too long. Try again." : "Stopped." });
        return;
      }
      addBot(d);
      if (d && d.ok) {
        history.push({
          role: "user", content: q
        });
        history.push({
          role: "assistant",
          content: d.answer,
          models_mentioned: d.models_mentioned || [],
          sources: d.sources || [],
          confidence: d.confidence || "",
          in_data: d.in_data,
          data_updated: d.data_updated
        });
        if (history.length > 6) history = history.slice(-6);
        saveHistory(history);
      }
    }).then(function () {
      abortCtl = null;
      setBusy(false);
      input.focus();
      fitPanelToViewport();
      scrollLatest();
    }, function () {
      clearTimers();
      abortCtl = null;
      setBusy(false);
    });
  }

  function clearChat() {
    abortAsk();
    history = [];
    saveHistory(history);
    msgs.textContent = "";
    renderWelcome();
    scrollLatest();
    input.focus();
  }

  var chipIdx = 0;
  var chipTimer = null;
  var chipsAnimated = false;
  var allChips = chipList();

  function renderChip() {
    chipsEl.textContent = "";
    var wrap = el("div", "ra-chip-wrap");
    if (!chipsAnimated && !reduceMotion) { wrap.classList.add("ra-chip-anim"); chipsAnimated = true; }
    var q = allChips[chipIdx % allChips.length];
    var btn = el("button", "ra-chip", q);
    btn.type = "button";
    btn.title = q;
    btn.addEventListener("click", function () {
      dismissChips();
      openPanel(q, true);
    });
    wrap.appendChild(btn);
    var x = el("button", "ra-chip-x", "×");
    x.type = "button";
    x.setAttribute("aria-label", "Hide suggestions");
    x.addEventListener("click", function (e) { e.stopPropagation(); dismissChips(); });
    wrap.appendChild(x);
    chipsEl.appendChild(wrap);
    chipsEl.hidden = false;
  }

  function ctaIsClear() {
    if (!isMobile()) return true;
    if (isHome()) return true;
    return !document.querySelector(".model-deal a.btn, .cta a.btn, .model-deal .btn");
  }

  var PRIMARY = "main a.btn, main button.btn, main .cta a, .dotd a.btn, #signup input, #signup select, #signup button";
  var dodgeQueued = false;
  function overlaps(a, b) {
    return a.left < b.right + 6 && a.right > b.left - 6 && a.top < b.bottom + 6 && a.bottom > b.top - 6;
  }
  function dodge() {
    dodgeQueued = false;
    if (open) { root.classList.remove("ra-dodge"); return; }
    // Homepage: keep the Ask button visible on first paint. Hide only the chip if it would cover a control.
    if (isHome()) {
      root.classList.remove("ra-dodge");
      if (!chipsEl.hidden) {
        var chipBox = chipsEl.getBoundingClientRect();
        var hideChip = false, elsHome = document.querySelectorAll("main a.btn, main button.btn, .dotd a.btn");
        for (var j = 0; j < elsHome.length && !hideChip; j++) {
          if (root.contains(elsHome[j])) continue;
          var cr = elsHome[j].getBoundingClientRect();
          if (cr.width && cr.height && cr.bottom > 0 && cr.top < window.innerHeight && overlaps(chipBox, cr)) hideChip = true;
        }
        if (hideChip) chipsEl.hidden = true;
      }
      return;
    }
    var box = bubble.getBoundingClientRect();
    if (!chipsEl.hidden) {
      var c = chipsEl.getBoundingClientRect();
      box = { left: Math.min(box.left, c.left), right: Math.max(box.right, c.right), top: Math.min(box.top, c.top), bottom: Math.max(box.bottom, c.bottom) };
    }
    var hit = false, els = document.querySelectorAll(PRIMARY);
    for (var i = 0; i < els.length && !hit; i++) {
      if (root.contains(els[i])) continue;
      var r = els[i].getBoundingClientRect();
      if (r.width && r.height && r.bottom > 0 && r.top < window.innerHeight && overlaps(box, r)) hit = true;
    }
    root.classList.toggle("ra-dodge", hit);
  }
  function queueDodge() {
    if (dodgeQueued) return;
    dodgeQueued = true;
    (window.requestAnimationFrame || setTimeout)(dodge);
  }
  window.addEventListener("scroll", queueDodge, { passive: true });
  window.addEventListener("resize", queueDodge, { passive: true });
  window.addEventListener("load", queueDodge);
  setTimeout(queueDodge, 0);

  function startChips() {
    if (chipsDismissed()) return;
    function showIfClear() {
      if (chipsDismissed() || open) return;
      if (!ctaIsClear()) { chipsEl.hidden = true; return; }
      renderChip();
      queueDodge();
    }
    showIfClear();
    window.addEventListener("scroll", showIfClear, { passive: true });
    window.addEventListener("resize", showIfClear, { passive: true });
    if (reduceMotion || allChips.length < 2) return;
    chipTimer = setInterval(function () {
      if (chipsEl.hidden || open || !ctaIsClear()) return;
      chipIdx = (chipIdx + 1) % allChips.length;
      renderChip();
    }, CHIP_CYCLE_MS);
  }

  bubble.addEventListener("click", function () { openPanel(); });
  closeBtn.addEventListener("click", closePanel);
  newBtn.addEventListener("click", clearChat);
  form.addEventListener("submit", function (e) {
    e.preventDefault();
    if (busy) { abortAsk(); return; }
    submitQ(input.value);
  });
  input.addEventListener("keydown", function (e) {
    if (e.isComposing || e.keyCode === 229) return;
    if (e.key !== "Enter" || e.shiftKey) return;
    e.preventDefault();
    if (busy || !(input.value || "").trim()) return;
    form.requestSubmit ? form.requestSubmit() : form.dispatchEvent(new Event("submit", { cancelable: true }));
  });
  input.addEventListener("focus", function () {
    if (!open) return;
    setTimeout(onViewportChange, 100);
    setTimeout(onViewportChange, 350);
  });
  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && open) { e.preventDefault(); closePanel(); }
  });
  document.addEventListener("mousedown", function (e) {
    if (!open) return;
    if (root.contains(e.target)) return;
    closePanel();
  });
  document.addEventListener("touchmove", function (e) {
    if (!open || !isMobile()) return;
    if (msgs.contains(e.target)) return;
    e.preventDefault();
  }, { passive: false });

  var painted = false;
  var paintWait = null;
  function ensurePainted() {
    if (paintWait) return paintWait;
    painted = true;
    // Wait for live data.js so restored history can redraw miner links and Buy buttons.
    paintWait = (window.RadarAsk.loadRadar ? window.RadarAsk.loadRadar() : Promise.resolve()).then(function () {
      renderHistory();
    }, function () { renderHistory(); });
    return paintWait;
  }
  var _openPanel = openPanel;
  openPanel = function (prefill, autoSend) {
    ensurePainted();
    _openPanel(prefill, autoSend);
  };

  if (window.RadarAsk.loadRadar) window.RadarAsk.loadRadar();
  setTimeout(startChips, reduceMotion ? 400 : CHIP_DELAY_MS);
})();
