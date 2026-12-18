// Guided tour: first-visit walkthrough (popup card + spotlight). Progressive enhancement; the page works without it.
(function () {
  "use strict";
  var KEY = "pipeline-tour-seen";
  var STEPS = [
    { sel: '[data-tour="stats"]', title: "Everything at a glance", body: "Documents stored, runs so far, which model labels them, and when it runs." },
    { sel: '[data-tour="run"]', title: "Press Run now", body: "Starts a real run on the server. Public runs are limited by a cooldown, so if it says one ran recently, the log below is still live." },
    { sel: '[data-tour="line"]', title: "Seven stations, one line", body: "Discover, fetch, parse, clean, enrich, store, export. Each fills in as it finishes. Click a station to read its log, timing and counts." },
    { sel: '[data-tour="export"]', title: "Take the data with you", body: "Download exactly what was stored as CSV or JSON. It is the last station on the line." },
    { sel: '[data-tour="search"]', title: "Search what it produced", body: "Every scraped page becomes a row with a label from the enrichment step. Search and filter without leaving the page." }
  ];
  var i = 0, active = false, els = {}, opener = null;

  function reduced() { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }
  function seen() { try { return !!localStorage.getItem(KEY); } catch (e) { return false; } }
  function markSeen() { try { localStorage.setItem(KEY, "1"); } catch (e) {} }
  function phone() { return window.matchMedia("(max-width: 640px)").matches; }
  function headH() { var h = document.querySelector(".top"); return h ? Math.round(h.getBoundingClientRect().bottom) : 0; }
  function target() { return document.querySelector(STEPS[i].sel); }

  function build() {
    var shield = document.createElement("div"); shield.className = "tour-shield";
    var ring = document.createElement("div"); ring.className = "tour-ring"; ring.setAttribute("aria-hidden", "true");
    var card = document.createElement("div"); card.className = "tour-card";
    card.setAttribute("role", "dialog"); card.setAttribute("aria-modal", "true"); card.setAttribute("aria-labelledby", "tour-title"); card.setAttribute("aria-describedby", "tour-body");
    card.innerHTML = '<div class="tour-count" id="tour-count" aria-live="polite"></div><h2 id="tour-title"></h2><p id="tour-body"></p>' +
      '<div class="tour-dots" aria-hidden="true"></div>' +
      '<div class="tour-nav"><button type="button" class="btn btn-ghost tour-skip">Skip tour</button>' +
      '<button type="button" class="btn tour-back">Back</button><button type="button" class="btn btn-primary tour-next">Next</button></div>';
    els = { shield: shield, ring: ring, card: card, count: card.querySelector("#tour-count"), title: card.querySelector("#tour-title"),
      body: card.querySelector("#tour-body"), dots: card.querySelector(".tour-dots"), back: card.querySelector(".tour-back"),
      next: card.querySelector(".tour-next"), skip: card.querySelector(".tour-skip") };
    STEPS.forEach(function () { els.dots.appendChild(document.createElement("i")); });
    els.next.addEventListener("click", function () { if (i === STEPS.length - 1) close(); else go(i + 1); });
    els.back.addEventListener("click", function () { go(i - 1); });
    els.skip.addEventListener("click", close);
    document.body.appendChild(shield); document.body.appendChild(ring); document.body.appendChild(card);
  }

  function place() {
    if (!active) return;
    var t = target(), card = els.card, ring = els.ring, pad = 8;
    var vw = window.innerWidth, vh = window.innerHeight;
    card.classList.toggle("is-dock", phone());
    if (!t) { ring.classList.add("is-center"); center(); return; }
    var r = t.getBoundingClientRect();
    var top = Math.max(r.top - pad, headH() + 4), bottom = Math.min(r.bottom + pad, vh - 4);
    ring.classList.remove("is-center");
    ring.style.top = top + "px"; ring.style.left = Math.max(r.left - pad, 4) + "px";
    ring.style.width = Math.min(r.width + pad * 2, vw - 8) + "px"; ring.style.height = Math.max(bottom - top, 0) + "px";
    if (phone()) { card.style.top = ""; return; }
    var ch = card.offsetHeight, cw = card.offsetWidth, gap = 14;
    var left = Math.min(Math.max(r.left, 12), vw - cw - 12), y;
    if (bottom + gap + ch <= vh - 12) y = bottom + gap;
    else if (top - gap - ch >= 12) y = top - gap - ch;
    else { y = vh - ch - 16; left = vw - cw - 16; }
    card.style.left = left + "px"; card.style.top = y + "px";
  }
  function center() {
    var c = els.card; if (phone()) return;
    c.style.left = Math.max((window.innerWidth - c.offsetWidth) / 2, 12) + "px"; c.style.top = Math.max((window.innerHeight - c.offsetHeight) / 2, 12) + "px";
  }

  function reveal(t) {
    var r = t.getBoundingClientRect(), vh = window.innerHeight, ch = phone() ? els.card.offsetHeight + 24 : 0;
    var avail = vh - ch, header = headH() + 12, want;
    if (r.height + header + 24 <= avail) want = r.top - (header + (avail - header - r.height) / 2 - 12) ; // centre in free area
    else want = r.top - header;
    if (Math.abs(want) > 2) window.scrollBy({ top: want, behavior: reduced() ? "auto" : "smooth" });
  }

  function go(n) {
    i = Math.max(0, Math.min(STEPS.length - 1, n));
    var s = STEPS[i], last = i === STEPS.length - 1;
    els.count.textContent = "Step " + (i + 1) + " of " + STEPS.length;
    var tt = target();
    els.title.textContent = s.title; els.body.textContent = (tt && tt.getAttribute("data-tour-body")) || s.body;
    els.back.hidden = i === 0; els.next.textContent = last ? "Done" : "Next";
    [].forEach.call(els.dots.children, function (d, k) { d.className = k <= i ? "on" : ""; });
    els.card.style.animation = "none"; void els.card.offsetWidth; els.card.style.animation = "";
    var t = target();
    place();
    if (t) { reveal(t); setTimeout(place, 60); }
    els.next.focus({ preventScroll: true });
  }

  function onKey(e) {
    if (!active) return;
    if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); close(); }
    else if (e.key === "ArrowRight") { e.preventDefault(); if (i < STEPS.length - 1) go(i + 1); }
    else if (e.key === "ArrowLeft") { e.preventDefault(); if (i > 0) go(i - 1); }
    else if (e.key === "Tab") {
      var f = [].filter.call(els.card.querySelectorAll("button"), function (b) { return !b.hidden; });
      var first = f[0], last = f[f.length - 1];
      if (!els.card.contains(document.activeElement)) { e.preventDefault(); first.focus(); }
      else if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
      else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
    }
  }

  function start() {
    if (active || document.querySelector("dialog[open]")) return;
    active = true; opener = document.activeElement;
    build(); go(0);
    document.addEventListener("keydown", onKey, true);
    window.addEventListener("resize", place); window.addEventListener("scroll", place, { passive: true });
    document.body.addEventListener("htmx:afterSwap", place);
  }

  function close() {
    if (!active) return;
    active = false; markSeen();
    document.removeEventListener("keydown", onKey, true);
    window.removeEventListener("resize", place); window.removeEventListener("scroll", place);
    document.body.removeEventListener("htmx:afterSwap", place);
    [els.shield, els.ring, els.card].forEach(function (n) { if (n.parentNode) n.parentNode.removeChild(n); });
    if (opener && opener.focus && document.contains(opener)) opener.focus({ preventScroll: true });
  }

  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-start-tour]")) start();
  });
  document.addEventListener("DOMContentLoaded", function () {
    if (!seen() && !/^#panel-/.test(location.hash)) setTimeout(start, 700);
  });
})();
