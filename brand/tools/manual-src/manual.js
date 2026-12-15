/* Section index: mark the section in view. The page works without this script. */
(function () {
  var links = Array.prototype.slice.call(document.querySelectorAll('.index li a'));
  if (!links.length || !('IntersectionObserver' in window)) return;
  var byId = {};
  links.forEach(function (a) { byId[a.getAttribute('href').slice(1)] = a; });
  var current = null;
  function mark(id) {
    if (id === current || !byId[id]) return;
    if (current) byId[current].removeAttribute('aria-current');
    byId[id].setAttribute('aria-current', 'true');
    current = id;
    var list = byId[id].closest('ol');
    if (list && list.scrollWidth > list.clientWidth) {
      list.scrollLeft = byId[id].offsetLeft - list.clientWidth / 2 + byId[id].offsetWidth / 2;
    }
  }
  var seen = {};
  var io = new IntersectionObserver(function (entries) {
    entries.forEach(function (e) { seen[e.target.id] = e.isIntersecting; });
    for (var i = 0; i < links.length; i++) {
      var id = links[i].getAttribute('href').slice(1);
      if (seen[id]) { mark(id); break; }
    }
  }, { rootMargin: '-18% 0px -72% 0px' });
  Object.keys(byId).forEach(function (id) {
    var s = document.getElementById(id);
    if (s) io.observe(s);
  });
})();
