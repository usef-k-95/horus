/* Horus render: pagination of A4 documents and notes.

   Chrome's own print fragmentation cannot draw running heads, page numbers or full-bleed bands, so
   documents are laid out the way slides are: as fixed A4 sheets. The content is written once, in
   reading order, into a hidden flow; this script moves it unit by unit into sheets made from a
   template. A paragraph that does not fit is split between words (two lines at least on each
   side); a list between items; a table between rows, with its head repeated; a heading never ends
   a page (it travels with what follows); an exhibit that does not fit may wait for the top of the
   next page while the text after it fills the space. The screen layout and the printed layout are
   the same boxes, so the measurement script sees exactly what the PDF will hold.
   Exposes window.horusLayout, a promise of {pages, unplaced, toolarge}. */
(function () {
  "use strict";
  var flow = document.getElementById("flow");
  var book = document.getElementById("book");
  var tpl = document.getElementById("sheet-tpl");
  if (!flow || !book || !tpl) { window.horusLayout = Promise.resolve(null); return; }
  var numerals = document.body.getAttribute("data-numerals") || "latn";
  var DIGITS = "٠١٢٣٤٥٦٧٨٩";
  function digits(s) { return numerals === "arab" ? String(s).replace(/[0-9]/g, function (d) { return DIGITS.charAt(+d); }) : String(s); }

  var sheet = null, body = null, toolarge = 0;

  function open() {
    sheet = tpl.content.firstElementChild.cloneNode(true);
    book.appendChild(sheet);
    body = sheet.querySelector(".sheet-body");
    return sheet;
  }
  function bottomLimit() {
    var r = body.getBoundingClientRect(), cs = getComputedStyle(body);
    return r.top + body.clientHeight - parseFloat(cs.paddingBottom || "0");
  }
  function fits() {
    var last = body.lastElementChild;
    if (!last) { return true; }
    return last.getBoundingClientRect().bottom <= bottomLimit() + 0.5 && body.scrollHeight <= body.clientHeight + 1;
  }
  function room() {
    var last = body.lastElementChild;
    var top = last ? last.getBoundingClientRect().bottom : body.getBoundingClientRect().top;
    return bottomLimit() - top;
  }
  function trial(el) { body.appendChild(el); var ok = fits(); body.removeChild(el); return ok; }
  function height(el) { body.appendChild(el); var h = el.getBoundingClientRect().height; body.removeChild(el); return h; }

  function isKeep(el) { return el.matches(".sec-head, .sum-head, .note-head, .dh2, h2, h3, h4, .toc .tk, [data-keep]"); }
  function isSection(el) { return el.matches(".sec-head, .sum-head, [data-break]"); }
  function isFloat(el) { return el.matches("figure.exh") && !el.hasAttribute("data-anchor"); }

  /* a paragraph, split between words by binary search on the longest head that fits */
  function splitText(el) {
    var points = [];
    var walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT);
    for (var n = walker.nextNode(); n; n = walker.nextNode()) {
      var v = n.nodeValue;
      for (var i = 0; i < v.length; i++) { if (v.charAt(i) === " ") { points.push([n, i + 1]); } }
    }
    if (points.length < 6) { return null; }
    function part(from, to) {
      var r = document.createRange();
      if (from) { r.setStart(from[0], from[1]); } else { r.setStart(el, 0); }
      if (to) { r.setEnd(to[0], to[1]); } else { r.setEnd(el, el.childNodes.length); }
      var copy = el.cloneNode(false);
      copy.appendChild(r.cloneContents());
      return copy;
    }
    var lo = 0, hi = points.length - 1, best = -1;
    while (lo <= hi) {
      var mid = (lo + hi) >> 1;
      if (trial(part(null, points[mid]))) { best = mid; lo = mid + 1; } else { hi = mid - 1; }
    }
    if (best < 0) { return null; }
    var head = part(null, points[best]), tail = part(points[best], null);
    var line = parseFloat(getComputedStyle(el).lineHeight) || 22;
    if (height(head) < line * 1.9 || height(tail) < line * 1.9) { return null; }
    tail.classList.add("cont");
    tail.removeAttribute("data-no");
    tail.removeAttribute("id");
    return [head, tail];
  }

  /* a list, split between items */
  function splitList(el) {
    var items = Array.prototype.slice.call(el.children);
    if (items.length < 2) { return null; }
    var head = el.cloneNode(false);
    body.appendChild(head);
    var k = 0;
    for (; k < items.length; k++) {
      head.appendChild(items[k].cloneNode(true));
      if (!fits()) { head.removeChild(head.lastChild); break; }
    }
    body.removeChild(head);
    if (k === 0 || k >= items.length) { return null; }
    var tail = el.cloneNode(false);
    for (var j = k; j < items.length; j++) { tail.appendChild(items[j].cloneNode(true)); }
    if (el.tagName === "OL") { tail.setAttribute("start", String(parseInt(el.getAttribute("start") || "1", 10) + k)); }
    tail.classList.add("cont");
    tail.removeAttribute("id");
    return [head, tail];
  }

  /* an exhibit table, split between rows; the head of the table repeats, the source goes last */
  function splitTable(fig) {
    var table = fig.querySelector("table");
    if (!table || !table.tBodies.length) { return null; }
    var rows = Array.prototype.slice.call(table.tBodies[0].rows);
    if (rows.length < 4) { return null; }
    var head = fig.cloneNode(true);
    var src = head.querySelector(".exh-src");
    if (src) { src.parentNode.removeChild(src); }
    var hb = head.querySelector("tbody");
    while (hb.firstChild) { hb.removeChild(hb.firstChild); }
    body.appendChild(head);
    var k = 0;
    for (; k < rows.length; k++) {
      hb.appendChild(rows[k].cloneNode(true));
      if (!fits()) { hb.removeChild(hb.lastChild); break; }
    }
    body.removeChild(head);
    if (k < 2 || k >= rows.length - 1) { return null; }
    var tail = fig.cloneNode(true);
    var tb = tail.querySelector("tbody");
    for (var j = 0; j < k; j++) { tb.removeChild(tb.rows[0]); }
    tail.classList.add("cont");
    tail.removeAttribute("id");
    head.setAttribute("data-anchor", "1");
    tail.setAttribute("data-anchor", "1");
    return [head, tail];
  }

  function split(el) {
    if (el.matches("p")) { return splitText(el); }
    if (el.matches("ul, ol")) { return splitList(el); }
    if (el.matches("figure.exh") && el.querySelector("table")) { return splitTable(el); }
    return null;
  }

  function layout() {
    var units = Array.prototype.slice.call(flow.children);
    units.forEach(function (u) { flow.removeChild(u); });
    var first = book.querySelector(".sheet") ? null : open();
    var mast = null;
    if (units.length && units[0].hasAttribute("data-masthead")) { mast = units.shift(); }
    if (!first) { open(); }
    if (mast) {
      var slot = sheet.querySelector(".sheet-mast");
      if (slot) { slot.appendChild(mast); sheet.classList.add("first"); } else { units.unshift(mast); }
    }
    var deferred = [];
    function place(list) { list.forEach(function (d) { body.appendChild(d); if (!fits()) { d.setAttribute("data-toolarge", "1"); toolarge++; } }); }
    function next() { open(); var waiting = deferred; deferred = []; place(waiting); }
    var guard = 0;
    while (units.length && guard++ < 5000) {
      var u = units.shift();
      var empty = !body.lastElementChild;
      if (u.hasAttribute("data-break") && !empty) {
        if (deferred.length) { next(); }
        next();
        empty = !body.lastElementChild;
      } else if (deferred.length && isSection(u)) {
        next();   // an exhibit waiting for room stays in its own section
        empty = !body.lastElementChild;
      }
      body.appendChild(u);
      if (fits()) { continue; }
      body.removeChild(u);
      if (u.hasAttribute("data-optional")) { continue; }   // a closing line never opens a page of its own
      var parts = split(u);
      if (parts) {
        body.appendChild(parts[0]);
        units.unshift(parts[1]);
        next();
        continue;
      }
      if (isFloat(u) && !empty && units.length && !isSection(units[0]) && room() > 0.22 * body.clientHeight) {
        deferred.push(u);   // the text after it fills this page; the exhibit opens the next one
        continue;
      }
      var carry = [];
      while (body.lastElementChild && isKeep(body.lastElementChild)) { carry.unshift(body.removeChild(body.lastElementChild)); }
      if (!body.lastElementChild && !carry.length && empty) {
        body.appendChild(u);   // taller than a whole page: the measurement reports it
        u.setAttribute("data-toolarge", "1");
        toolarge++;
        continue;
      }
      next();
      carry.forEach(function (c) { body.appendChild(c); });
      units.unshift(u);
    }
    if (deferred.length) { next(); }
    var sheets = book.querySelectorAll(".sheet");
    var total = sheets.length;
    for (var i = 0; i < total; i++) {
      sheets[i].setAttribute("data-page", String(i + 1));
      var pg = sheets[i].querySelector(".pg");
      if (pg) {
        var fmt = pg.getAttribute("data-fmt") || "{n} / {N}";
        pg.textContent = fmt.replace("{n}", digits(i + 1)).replace("{N}", digits(total));
      }
    }
    var marks = document.querySelectorAll("[data-toc]");
    for (var m = 0; m < marks.length; m++) {
      var target = document.getElementById(marks[m].getAttribute("data-toc"));
      var holder = target && target.closest(".sheet");
      marks[m].textContent = holder ? digits(holder.getAttribute("data-page")) : "";
    }
    document.documentElement.setAttribute("data-pages", String(total));
    return {pages: total, unplaced: flow.children.length + units.length, toolarge: toolarge};
  }

  function loadFaces() {
    var faces = [];
    if (document.fonts) { document.fonts.forEach(function (f) { faces.push(f.load().catch(function () { return null; })); }); }
    return Promise.all(faces).then(function () { return document.fonts ? document.fonts.ready : null; });
  }

  window.horusLayout = loadFaces().then(function () {
    try { return layout(); } catch (err) {
      document.documentElement.setAttribute("data-layout-error", String(err && err.message || err));
      return {pages: 0, unplaced: -1, toolarge: 0, error: String(err && err.stack || err)};
    }
  });
})();
