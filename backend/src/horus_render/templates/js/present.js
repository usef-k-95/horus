/* Horus deck: viewing and presenting.
   Contract (the meeting runtime relies on it):
     - every slide is <section class="slide" data-n="N">, N from 1;
     - ?present=1 shows only the current slide, full-bleed, nothing else on the page;
     - location.hash = "#N" and window.postMessage({type: "horus:goto", n: N}, "*") both navigate;
     - window.horusDeck = {count, current, goto(n), next(), prev()}.
   Without ?present=1 the page lists every slide scaled to the window. Speaker notes are not in
   this page: they are in deck.notes.json beside it. */
(function () {
  "use strict";
  var W = 1920, H = 1080;
  var root = document.documentElement;
  var params = new URLSearchParams(location.search);
  var slides = Array.prototype.slice.call(document.querySelectorAll("section.slide"));
  var count = slides.length;
  var presenting = params.get("present") === "1";
  var measuring = params.has("measure");
  var rtl = root.getAttribute("dir") === "rtl";
  var current = 1;

  function clamp(n) {
    n = parseInt(n, 10);
    if (!isFinite(n)) { return current; }
    return Math.min(count, Math.max(1, n));
  }
  function fromHash() {
    var m = /^#(\d+)$/.exec(location.hash);
    return m ? clamp(m[1]) : null;
  }
  function fit() {
    if (measuring) { return; }
    var vw = window.innerWidth, vh = window.innerHeight, s;
    if (presenting) {
      s = Math.min(vw / W, vh / H);
    } else {
      s = Math.min(1, (vw - 56) / W);
      root.style.setProperty("--ox", Math.max(0, (vw - W * s) / 2) + "px");
    }
    root.style.setProperty("--scale", String(s));
  }
  function show(n, fromUrl) {
    var target = clamp(n);
    var changed = target !== current;
    current = target;
    for (var i = 0; i < slides.length; i++) {
      slides[i].classList.toggle("current", Number(slides[i].getAttribute("data-n")) === current);
    }
    if (!fromUrl && location.hash !== "#" + current) {
      try { history.replaceState(null, "", "#" + current); } catch (e) { location.hash = "#" + current; }
    }
    if (!presenting && !measuring && (changed || fromUrl)) {
      var el = slides[current - 1];
      if (el && el.scrollIntoView) { el.scrollIntoView({block: "center"}); }
    }
    try {
      window.dispatchEvent(new CustomEvent("horus:slide", {detail: {n: current, count: count}}));
      if (window.parent && window.parent !== window) {
        window.parent.postMessage({type: "horus:slide", n: current, count: count}, "*");
      }
    } catch (e) { /* a listener's fault is not ours */ }
    return current;
  }

  var deck = {
    count: count,
    goto: function (n) { return show(n, false); },
    next: function () { return show(current + 1, false); },
    prev: function () { return show(current - 1, false); }
  };
  Object.defineProperty(deck, "current", {enumerable: true, get: function () { return current; }});
  window.horusDeck = deck;

  root.classList.add(measuring ? "measure" : presenting ? "present" : "overview");
  fit();
  var initial = fromHash();
  current = initial || 1;
  show(current, true);
  if (!presenting && !initial) { window.scrollTo(0, 0); }

  window.addEventListener("resize", fit);
  window.addEventListener("hashchange", function () {
    var n = fromHash();
    if (n && n !== current) { show(n, true); }
  });
  window.addEventListener("message", function (event) {
    var data = event.data;
    if (typeof data === "string") { try { data = JSON.parse(data); } catch (e) { return; } }
    if (!data || typeof data !== "object") { return; }
    if (data.type === "horus:goto") { show(data.n, false); }
    else if (data.type === "horus:next") { deck.next(); }
    else if (data.type === "horus:prev") { deck.prev(); }
  });
  window.addEventListener("keydown", function (event) {
    if (event.metaKey || event.ctrlKey || event.altKey) { return; }
    var key = event.key;
    var forward = rtl ? "ArrowLeft" : "ArrowRight";
    var back = rtl ? "ArrowRight" : "ArrowLeft";
    if (key === forward || key === "PageDown" || key === "ArrowDown" || key === " " || key === "Enter") { deck.next(); event.preventDefault(); }
    else if (key === back || key === "PageUp" || key === "ArrowUp" || key === "Backspace") { deck.prev(); event.preventDefault(); }
    else if (key === "Home") { deck.goto(1); event.preventDefault(); }
    else if (key === "End") { deck.goto(count); event.preventDefault(); }
  });
})();
