/* Horus render: measurement. Runs only with ?measure=1, in headless Chrome, and writes one JSON
   report into a hidden pre element (id horus-measure) for the engine to read from the dumped DOM.
   It measures what only a browser knows: the size of every chart slot, whether text overflows or
   is clipped, how many lines a title takes, the smallest type on a page, whether every character
   is drawn by a brand font, whether images loaded, and the direction of the page. */
(function () {
  "use strict";
  if (!new URLSearchParams(location.search).has("measure")) { return; }

  var GENERIC = /^(serif|sans-serif|monospace|cursive|fantasy|system-ui|ui-serif|ui-sans-serif|ui-monospace|ui-rounded|emoji|math|fangsong)$/i;
  var SKIP_CHAR = /[\s\u00A0\u00AD\u200B-\u200F\u202A-\u202E\u2060-\u206F\uFEFF\u0300-\u036F\u064B-\u065F\u0670\u06D6-\u06ED]/;

  function round(v) { return Math.round(v * 10) / 10; }
  function rectOf(el) { var r = el.getBoundingClientRect(); return {l: r.left, t: r.top, r: r.right, b: r.bottom, w: r.width, h: r.height}; }
  function ownText(el) {
    var text = "";
    for (var n = el.firstChild; n; n = n.nextSibling) { if (n.nodeType === 3) { text += n.nodeValue; } }
    return text.replace(/\s+/g, " ").trim();
  }
  function label(el) {
    var text = (el.textContent || "").replace(/\s+/g, " ").trim();
    return text.length > 60 ? text.slice(0, 57) + "..." : text;
  }
  function floorFor(el, fallback) {
    var holder = el.closest("[data-minfont]");
    return holder ? parseFloat(holder.getAttribute("data-minfont")) : fallback;
  }
  function families(style) {
    return style.fontFamily.split(",").map(function (f) { return f.trim(); }).filter(function (f) { return !GENERIC.test(f.replace(/["']/g, "")); });
  }

  function measurePage(page, kind) {
    var pr = page.getBoundingClientRect();
    var out = {
      page: Number(page.getAttribute("data-page")), type: page.getAttribute("data-type") || "",
      dir: getComputedStyle(page).direction, width: round(pr.width), height: round(pr.height),
      overflow: [], outside: [], small: [], collide: [], images: [], slots: [], words: 0, title_lines: null, min_font: null
    };
    var title = page.querySelector(".title");
    if (title) {
      var ts = getComputedStyle(title);
      out.title_lines = Math.round(title.getBoundingClientRect().height / parseFloat(ts.lineHeight));
    }
    /* boxes that must hold their content */
    var fits = page.querySelectorAll("[data-fit]");
    for (var i = 0; i < fits.length; i++) {
      var el = fits[i];
      var dv = el.scrollHeight - el.clientHeight, dh = el.scrollWidth - el.clientWidth;
      if (dv > 2 || dh > 2) {
        out.overflow.push({what: el.getAttribute("data-fit"), by_v: Math.max(0, dv), by_h: Math.max(0, dh), text: label(el)});
      }
    }
    /* chart slots */
    var slots = page.querySelectorAll(".chart-slot[data-slot]");
    for (var s = 0; s < slots.length; s++) {
      var sl = slots[s];
      out.slots.push({slot: sl.getAttribute("data-slot"), w: Math.floor(sl.clientWidth), h: Math.floor(sl.clientHeight),
        filled: sl.classList.contains("filled"), missing: sl.classList.contains("missing")});
    }
    /* every element that draws text: inside the page, and not below the type floor */
    var content = page.querySelector(".content");
    var cr = content ? content.getBoundingClientRect() : null;
    var walker = document.createTreeWalker(page, NodeFilter.SHOW_ELEMENT);
    var words = 0, minFont = null;
    for (var node = walker.nextNode(); node; node = walker.nextNode()) {
      if (node.closest("[data-bleed]")) { continue; }
      var inSvg = !!node.closest("svg");
      var text = ownText(node);
      var isImg = node.tagName === "IMG";
      if (!text && !isImg) { continue; }
      var st = getComputedStyle(node);
      if (st.display === "none" || st.visibility === "hidden") { continue; }
      var r = node.getBoundingClientRect();
      if (r.width === 0 && r.height === 0) { continue; }
      if (kind === "deck") {
        if (r.left < pr.left - 1 || r.right > pr.right + 1 || r.top < pr.top - 1 || r.bottom > pr.bottom + 1) {
          out.outside.push({what: "the slide", text: isImg ? "(image)" : label(node)});
        } else if (cr && content.contains(node) && (r.left < cr.left - 3 || r.right > cr.right + 3 || r.top < cr.top - 3 || r.bottom > cr.bottom + 3)) {
          out.outside.push({what: "the content zone", text: isImg ? "(image)" : label(node)});
        }
      } else if (r.left < pr.left - 1 || r.right > pr.right + 1) {
        out.outside.push({what: "the page width", text: isImg ? "(image)" : label(node)});
      } else if (page.classList.contains("sheet") && (r.top < pr.top - 1 || r.bottom > pr.bottom + 1)) {
        out.outside.push({what: "the page", text: isImg ? "(image)" : label(node)});
      }
      if (!text) { continue; }
      if (!inSvg && (kind !== "deck" || (content && content.contains(node)))) { words += text.split(" ").length; }
      if (node.matches("bdi, .num, .lat, .code, sup, sub")) { continue; }
      var size = parseFloat(st.fontSize);
      if (inSvg) {
        var svg = node.closest("svg");
        var vb = svg.viewBox && svg.viewBox.baseVal;
        var sr = svg.getBoundingClientRect();
        if (vb && vb.width) { size = size * (sr.width / vb.width); }
      }
      /* slides: 16 px on the 1920 canvas (15 for chart labels); documents: 8 pt, the brand manual's floor */
      var floor = inSvg ? (kind === "deck" ? 15 : 10.66) : floorFor(node, kind === "deck" ? 16 : 10.66);
      if (minFont === null || size < minFont) { minFont = size; }
      if (floor && size < floor - 0.26) {
        out.small.push({size: round(size), floor: floor, chart: inSvg, text: label(node)});
      }
    }
    out.words = words;
    out.min_font = minFont === null ? null : round(minFont);
    /* labels that must not sit on top of each other */
    var solid = page.querySelectorAll("[data-solid] > span");
    for (var a = 0; a < solid.length; a++) {
      var ra = solid[a].getBoundingClientRect();
      for (var b = a + 1; b < solid.length; b++) {
        var rb = solid[b].getBoundingClientRect();
        if (ra.left < rb.right - 2 && rb.left < ra.right - 2 && ra.top < rb.bottom - 2 && rb.top < ra.bottom - 2) {
          out.collide.push({a: label(solid[a]), b: label(solid[b])});
        }
      }
    }
    var imgs = page.querySelectorAll("img");
    for (var m = 0; m < imgs.length; m++) {
      if (!(imgs[m].complete && imgs[m].naturalWidth > 0)) { out.images.push({alt: imgs[m].getAttribute("alt") || "", cls: imgs[m].className}); }
    }
    return out;
  }

  /* which characters fall outside the brand fonts: compare the width of each character drawn with
     the element's own families against the bare generic. Equal on both generics means no brand
     font holds the glyph and the browser would reach for a system face. */
  function fontAudit() {
    var needs = {};
    var brandNames = (document.body.getAttribute("data-brand") || "").split("|").filter(Boolean);
    function branded(list) {
      return list.filter(function (f) { return brandNames.indexOf(f.replace(/["']/g, "")) !== -1; });
    }
    var walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
    for (var node = walker.nextNode(); node; node = walker.nextNode()) {
      var parent = node.parentElement;
      if (!parent || parent.closest("script, style, pre#horus-measure")) { continue; }
      var value = node.nodeValue;
      if (!value || !value.trim()) { continue; }
      var st = getComputedStyle(parent);
      if (st.display === "none") { continue; }
      var fams = branded(families(st));
      var key = fams.join(",") + "|" + st.fontWeight + "|" + st.fontStyle;
      var page = parent.closest("[data-page]");
      var entry = needs[key] || (needs[key] = {fams: fams, weight: st.fontWeight, style: st.fontStyle, chars: {}, declared: st.fontFamily});
      var seen = Array.from(value);
      for (var i = 0; i < seen.length; i++) {
        var ch = seen[i];
        if (SKIP_CHAR.test(ch)) { continue; }
        if (!entry.chars[ch]) { entry.chars[ch] = page ? Number(page.getAttribute("data-page")) : 0; }
      }
    }
    var keys = Object.keys(needs);
    var loads = [];
    keys.forEach(function (key) {
      var e = needs[key];
      var text = Object.keys(e.chars).join("");
      e.fams.forEach(function (fam) {
        loads.push(document.fonts.load(e.style + " " + e.weight + " 40px " + fam, text).catch(function () { return null; }));
      });
    });
    return Promise.all(loads).then(function () {
      var ctx = document.createElement("canvas").getContext("2d");
      var missing = [], unbranded = [];
      keys.forEach(function (key) {
        var e = needs[key];
        if (!e.fams.length) { unbranded.push({declared: e.declared, sample: Object.keys(e.chars).slice(0, 12).join("")}); return; }
        var stack = e.fams.join(",");
        var prefix = e.style + " " + e.weight + " 40px ";
        Object.keys(e.chars).forEach(function (ch) {
          ctx.font = prefix + stack + ",serif"; var w1 = ctx.measureText(ch).width;
          ctx.font = prefix + "serif"; var s1 = ctx.measureText(ch).width;
          if (w1 !== s1) { return; }
          ctx.font = prefix + stack + ",monospace"; var w2 = ctx.measureText(ch).width;
          ctx.font = prefix + "monospace"; var s2 = ctx.measureText(ch).width;
          if (w2 !== s2) { return; }
          missing.push({ch: ch, code: "U+" + ch.codePointAt(0).toString(16).toUpperCase().padStart(4, "0"), page: e.chars[ch], families: stack});
        });
      });
      var faces = [];
      document.fonts.forEach(function (f) { faces.push({family: f.family.replace(/["']/g, ""), weight: f.weight, style: f.style, status: f.status}); });
      return {missing: missing, unbranded: unbranded, faces: faces};
    });
  }

  function run() {
    var kind = document.body.getAttribute("data-kind") || "deck";
    var brand = (document.body.getAttribute("data-brand") || "").split("|").filter(Boolean);
    var pages = Array.prototype.slice.call(document.querySelectorAll("[data-page]")).map(function (p) { return measurePage(p, kind); });
    var doc = {
      scroll_width: document.documentElement.scrollWidth, client_width: document.documentElement.clientWidth,
      dir: getComputedStyle(document.documentElement).direction, lang: document.documentElement.getAttribute("lang")
    };
    var layout = window.horusLayoutResult || null;
    return fontAudit().then(function (fonts) {
      fonts.foreign = fonts.faces.filter(function (f) { return brand.indexOf(f.family) === -1; }).map(function (f) { return f.family; });
      fonts.failed = fonts.faces.filter(function (f) { return f.status === "error"; }).map(function (f) { return f.family + " " + f.weight; });
      fonts.loaded = fonts.faces.filter(function (f) { return f.status === "loaded"; }).length;
      delete fonts.faces;
      return {ok: true, kind: kind, pages: pages, fonts: fonts, doc: doc, layout: layout, agent: navigator.userAgent};
    });
  }

  function write(result) {
    var pre = document.createElement("pre");
    pre.id = "horus-measure";
    pre.setAttribute("data-report", "1");
    pre.style.display = "none";
    pre.textContent = JSON.stringify(result);
    document.body.appendChild(pre);
  }

  function start() {
    /* after one frame, or after 250 ms when no frame comes: headless Chrome on a Mac whose display
       is asleep gets no display link and never runs animation frames */
    var started = false;
    function go() {
      if (started) { return; }
      started = true;
      setTimeout(function () {
        run().then(write, function (err) { write({ok: false, error: String(err && err.stack || err)}); });
      }, 30);
    }
    requestAnimationFrame(go);
    setTimeout(go, 250);
  }
  /* documents and notes are paginated first (paginate.js); slides are measured as they stand */
  var ready = (document.fonts && document.fonts.ready ? document.fonts.ready : Promise.resolve());
  if (window.horusLayout) {
    ready = window.horusLayout.then(function (result) { window.horusLayoutResult = result; });
  }
  ready.then(start, start);
})();
