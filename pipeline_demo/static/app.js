// Pipeline demo: progressive enhancement only. The page works without this file.
(function () {
  "use strict";
  var selected = null; // station name whose panel is open; survives live re-renders of the line

  function card() { return document.getElementById("line-card"); }

  function select(name, opts) {
    var c = card();
    if (!c) return;
    selected = name;
    c.querySelectorAll(".stop-btn").forEach(function (b) {
      var on = b.dataset.station === name;
      b.setAttribute("aria-expanded", on ? "true" : "false");
      b.closest(".stop").classList.toggle("is-open", on);
      var p = document.getElementById("panel-" + b.dataset.station);
      if (p) p.hidden = !on;
    });
    var hint = c.querySelector("[data-hint]");
    if (hint) hint.hidden = !!name;
    if (name && opts && opts.scroll && window.matchMedia("(max-width: 760px)").matches) {
      var open = c.querySelector(".stop.is-open");
      if (open) open.scrollIntoView({ block: "nearest", behavior: reduced() ? "auto" : "smooth" });
    }
  }

  function reduced() { return window.matchMedia("(prefers-reduced-motion: reduce)").matches; }

  document.addEventListener("click", function (e) {
    var b = e.target.closest(".stop-btn");
    if (b) { select(selected === b.dataset.station ? null : b.dataset.station, { scroll: true }); return; }
    var g = e.target.closest("[data-open-guide]");
    if (g) { var d = document.getElementById("guide"); if (d && d.showModal) d.showModal(); return; }
    if (e.target.id === "guide") e.target.close(); // click on the backdrop
    var t = e.target.closest("[data-theme-toggle]");
    if (t) {
      var cur = document.documentElement.getAttribute("data-theme");
      var dark = cur === "dark" || (cur === "auto" && window.matchMedia("(prefers-color-scheme: dark)").matches);
      var next = dark ? "light" : "dark";
      document.documentElement.setAttribute("data-theme", next);
      try { localStorage.setItem("pd-theme", next); } catch (err) {}
    }
  });

  document.addEventListener("keydown", function (e) {
    if (e.key === "Escape" && selected && !document.querySelector("dialog[open]")) {
      var name = selected; select(null);
      var b = document.querySelector('.stop-btn[data-station="' + name + '"]'); if (b) b.focus();
    }
  });

  function localTimes(root) {
    (root || document).querySelectorAll("time[data-local]").forEach(function (t) {
      var d = new Date(t.getAttribute("datetime"));
      if (!isNaN(d)) t.title = "Your time: " + d.toLocaleString();
    });
  }

  function announce() {
    var c = card(), live = document.getElementById("live");
    if (c && live && live.textContent !== c.dataset.summary) live.textContent = c.dataset.summary;
  }

  document.body.addEventListener("htmx:afterSwap", function (e) {
    if (e.target && e.target.id === "line-card") {
      select(selected && document.querySelector('.stop-btn[data-station="' + selected + '"]') ? selected : null);
      localTimes(e.target); announce();
    }
  });
  document.body.addEventListener("htmx:beforeRequest", function (e) {
    var el = e.detail.elt; if (el && el.hasAttribute && el.hasAttribute("data-run-now")) { el.setAttribute("aria-busy", "true"); el.disabled = true; }
  });
  document.body.addEventListener("htmx:afterRequest", function (e) {
    var el = e.detail.elt; if (el && el.hasAttribute && el.hasAttribute("data-run-now")) { el.removeAttribute("aria-busy"); el.disabled = false; }
  });
  document.body.addEventListener("htmx:responseError", function () {
    var c = card(); if (!c) return;
    var p = c.querySelector(".notice-err") || document.createElement("p");
    p.className = "notice notice-warn notice-err"; p.setAttribute("role", "status");
    p.textContent = "Something went wrong talking to the server. Try again in a moment.";
    c.insertBefore(p, c.querySelector(".line"));
  });


  // After a visitor's own run finishes, bring the fresh documents into view (smooth, or instant under
  // reduced motion). No-ops if they are already on screen; any wheel/touch/key/mouse input since pressing Run now cancels it.
  var armed = false, userMoved = false;
  function userInput() { userMoved = true; }
  ["wheel", "touchstart", "keydown", "mousedown"].forEach(function (t) {
    window.addEventListener(t, userInput, { passive: true });
  });
  document.addEventListener("click", function (e) {
    if (e.target.closest("[data-run-now]")) { armed = true; userMoved = false; }
  });
  function showResults() {
    var sec = document.getElementById("documents"), c = card();
    if (!armed || !sec || !c || c.dataset.runStatus !== "success") { armed = armed && !!c && c.dataset.runStatus === "running"; return; }
    armed = false;
    var tries = 0;
    (function go() {
      if (userMoved || tries++ > 8) return;
      var r = sec.getBoundingClientRect(), vh = window.innerHeight;
      if (tries === 1 && r.top >= 72 && r.top < vh * 0.6) { sec.focus({ preventScroll: true }); return; } // already visible
      if (Math.abs(r.top - 76) > 12) sec.scrollIntoView({ block: "start", behavior: reduced() ? "auto" : "smooth" });
      if (tries === 1) sec.focus({ preventScroll: true });
      setTimeout(go, 300); // documents finish rendering after the swap, so re-aim a few times
    })();
  }
  document.body.addEventListener("runDone", function () { setTimeout(showResults, 400); });

  // Deep link: /#station-fetch style hashes open that station.
  function fromHash() {
    var m = /^#panel-([a-z]+)$/.exec(location.hash);
    if (m) select(m[1], { scroll: true });
  }
  window.addEventListener("hashchange", fromHash);
  document.addEventListener("DOMContentLoaded", function () { localTimes(); fromHash(); announce(); });
})();
