/* Horus website: the menu, the language switch and the two request forms.
   Plain script, no dependencies, no third-party requests. Everything works without it except the forms' inline
   validation and messages (a form still posts to the request API on its own). The page's messages come from the
   data-msg attribute on <body>, in the page's language. */
(function () {
  'use strict';

  var MAX_FILE = 15 * 1024 * 1024;   // the request API refuses larger files (worker-src.js)
  var ALLOWED = ['pdf', 'doc', 'docx', 'txt', 'md', 'rtf', 'odt', 'pages', 'ppt', 'pptx', 'xls', 'xlsx', 'csv', 'zip'];
  var EMAIL = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

  var msg = {};
  try { msg = JSON.parse(document.body.getAttribute('data-msg') || '{}'); } catch (e) { msg = {}; }
  function t(key) { return msg[key] || key; }

  /* ---- menu (narrow screens) ---- */
  var hdr = document.querySelector('.hdr');
  var menuBtn = document.querySelector('.menu-btn');
  function setMenu(open) {
    if (!hdr || !menuBtn) return;
    if (open) hdr.setAttribute('data-open', ''); else hdr.removeAttribute('data-open');
    menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
  }
  if (hdr && menuBtn) {
    menuBtn.addEventListener('click', function () { setMenu(!hdr.hasAttribute('data-open')); });
    hdr.addEventListener('click', function (e) { if (e.target.closest && e.target.closest('.nav a')) setMenu(false); });
    document.addEventListener('keydown', function (e) {
      if (e.key === 'Escape' && hdr.hasAttribute('data-open')) { setMenu(false); menuBtn.focus(); }
    });
  }

  /* ---- language switch: stay on the same section of the other version ---- */
  function syncLangLinks() {
    var links = document.querySelectorAll('a[data-lang-switch]');
    for (var i = 0; i < links.length; i++) {
      links[i].href = links[i].getAttribute('href').split('#')[0] + (location.hash || '');
    }
  }
  syncLangLinks();
  window.addEventListener('hashchange', syncLangLinks);

  /* ---- clips: the poster loads when a clip comes near the screen, and one clip plays at a time ---- */
  var videos = document.querySelectorAll('video');
  function poster(el) { if (el.getAttribute('data-poster') && !el.getAttribute('poster')) el.setAttribute('poster', el.getAttribute('data-poster')); }
  if ('IntersectionObserver' in window) {
    var seen = new IntersectionObserver(function (entries) {
      entries.forEach(function (en) { if (en.isIntersecting) { poster(en.target); seen.unobserve(en.target); } });
    }, { rootMargin: '800px 0px' });
    for (var o = 0; o < videos.length; o++) seen.observe(videos[o]);
  } else {
    for (var q = 0; q < videos.length; q++) poster(videos[q]);
  }
  for (var v = 0; v < videos.length; v++) {
    videos[v].addEventListener('play', function (e) {
      for (var k = 0; k < videos.length; k++) if (videos[k] !== e.target) videos[k].pause();
    });
  }

  /* ---- forms ---- */
  function human(bytes) {
    if (bytes >= 1048576) return (bytes / 1048576).toFixed(1) + ' MB';
    return Math.max(1, Math.round(bytes / 1024)) + ' KB';
  }
  function ext(name) {
    var i = name.lastIndexOf('.');
    return i < 0 ? '' : name.slice(i + 1).toLowerCase();
  }

  function wireFile(form) {
    var input = form.querySelector('input[type=file]');
    if (!input) return;
    var drop = input.closest('.drop');
    var label = drop.querySelector('[data-file-name]');
    var clear = form.querySelector('[data-file-clear]');
    var initial = label.textContent;
    function show() {
      var f = input.files && input.files[0];
      drop.classList.toggle('has', !!f);
      label.textContent = f ? t('file_chosen') + ' ' : initial;
      if (f) {
        var name = document.createElement('bdi');
        name.textContent = f.name + ' (' + human(f.size) + ')';
        label.appendChild(name);
      }
      if (clear) clear.hidden = !f;
    }
    input.addEventListener('change', show);
    form.addEventListener('reset', function () { setTimeout(show, 0); });
    if (clear) clear.addEventListener('click', function () { input.value = ''; show(); input.focus(); });
    ['dragenter', 'dragover'].forEach(function (n) { drop.addEventListener(n, function () { drop.classList.add('over'); }); });
    ['dragleave', 'drop'].forEach(function (n) { drop.addEventListener(n, function () { drop.classList.remove('over'); }); });
  }

  function wireForm(form) {
    var kind = form.getAttribute('data-kind') || 'engagement';
    var status = form.querySelector('[data-status]');
    var button = form.querySelector('button[type=submit]');
    wireFile(form);

    function field(name) { return form.querySelector('[name="' + name + '"]:not([type=radio])'); }
    function value(name) { var el = field(name); return el ? el.value.trim() : ''; }
    function mark(names) {
      var all = form.querySelectorAll('[aria-invalid]');
      for (var i = 0; i < all.length; i++) all[i].removeAttribute('aria-invalid');
      names.forEach(function (n) {
        var el = n === 'scope' ? field('scope_text') : field(n);
        if (el) el.setAttribute('aria-invalid', 'true');
      });
    }
    function say(cls, text, items, ref) {
      status.className = 'status ' + cls;
      status.textContent = '';
      var p = document.createElement('p');
      p.textContent = text;
      status.appendChild(p);
      if (items && items.length) {
        var ul = document.createElement('ul');
        items.forEach(function (key) { var li = document.createElement('li'); li.textContent = t(key); ul.appendChild(li); });
        status.appendChild(ul);
      }
      if (ref) {
        var r = document.createElement('span');
        r.className = 'ref';
        r.textContent = ref;
        var lead = document.createElement('span');
        lead.textContent = t('ref') + ' ';
        r.setAttribute('dir', 'ltr');
        p.appendChild(document.createElement('br'));
        p.appendChild(lead);
        p.appendChild(r);
      }
    }
    function problems() {
      var out = [];
      var file = form.querySelector('input[type=file]');
      var f = file && file.files && file.files[0];
      if (f && f.size > MAX_FILE) return ['file_too_large'];
      if (f && ALLOWED.indexOf(ext(f.name)) < 0) return ['file_type'];
      if (kind === 'engagement' && !f && !value('scope_text')) out.push('scope');
      if (!value('organisation')) out.push('organisation');
      if (kind === 'engagement' && !value('country')) out.push('country');
      if (!value('name')) out.push('name');
      if (!EMAIL.test(value('email'))) out.push('email');
      if (kind === 'demo' && (value('phone').match(/\d/g) || []).length < 7) out.push('phone');
      return out;
    }
    function fail(keys) {
      mark(keys);
      if (keys.length === 1 && (keys[0] === 'file_too_large' || keys[0] === 'file_type')) say('err', t(keys[0]));
      else say('err', t('fix'), keys);
      var first = form.querySelector('[aria-invalid=true]');
      if (first) first.focus();
    }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      var bad = problems();
      if (bad.length) { fail(bad); return; }
      mark([]);
      var data = new FormData(form);
      var file = data.get('scope_file');
      if (file && typeof file === 'object' && !file.size) data.delete('scope_file');
      data.set('kind', kind);
      data.set('page', location.pathname);
      button.disabled = true;
      say('', t('sending'));
      fetch(form.getAttribute('action'), { method: 'POST', body: data, headers: { accept: 'application/json' } })
        .then(function (res) {
          return res.json().catch(function () { return {}; }).then(function (body) { return { res: res, body: body }; });
        })
        .then(function (r) {
          button.disabled = false;
          if (r.res.ok && r.body && r.body.ok) {
            say('ok', t(kind === 'demo' ? 'ok_demo' : 'ok_send'), null, r.body.id || '');
            form.reset();
            return;
          }
          var code = r.body && r.body.code;
          if (code === 'missing' && r.body.fields && r.body.fields.length) { fail(r.body.fields); return; }
          if (code === 'language') { say('err', t('language')); return; }
          if (r.res.status === 413 || code === 'file_too_large') { say('err', t('file_too_large')); return; }
          if (r.res.status === 415 || code === 'file_type') { say('err', t('file_type')); return; }
          if (r.res.status === 429 || code === 'rate_limited') { say('err', t('rate_limited')); return; }
          say('err', t('unavailable'));
        })
        .catch(function () {
          button.disabled = false;
          say('err', t('network'));
        });
    });
  }

  var forms = document.querySelectorAll('form[data-kind]');
  for (var f = 0; f < forms.length; f++) wireForm(forms[f]);
})();
