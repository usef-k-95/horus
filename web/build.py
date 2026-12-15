#!/usr/bin/env python3
"""Build the Horus website into web/dist. Standard library only; runs with the system python3 (3.9 or later).

    python3 web/build.py           build web/dist (pages, assets, the Worker bundle)
    python3 web/build.py --check   check the content only: both languages must carry the same keys

Inputs (all in the repository): web/content (the words: one module per language, same keys), web/lib/pages.py (the
templates both languages share), web/src (stylesheet and script), web/assets (demo clips and posters, sample
deliverables with their manifest, sharing images, the scope-of-work templates) and brand/ (fonts, tokens and marks,
read-only, copied in at build time). Output: web/dist, served by Cloudflare Workers Static Assets, and
web/dist/worker.js (web/worker/build.py), which deploy.py uploads as the Worker script.

Everything under /assets/ is fingerprinted (name.<hash>.ext) and cached for a year. The clips go to /media/ so the
Worker can answer the byte-range requests that video players send. Pages and downloads keep stable addresses."""
import hashlib
import importlib.util
import json
import re
import shutil
import struct
import sys
from pathlib import Path

WEB = Path(__file__).resolve().parent
REPO = WEB.parent
BRAND = REPO / "brand"
DIST = WEB / "dist"
ASSETS = WEB / "assets"
sys.path.insert(0, str(WEB / "lib"))
import pages  # noqa: E402

SITE = pages.SITE


def load(name):
    path = WEB / "content" / (name + ".py")
    spec = importlib.util.spec_from_file_location("horus_site_" + name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ------------------------------------------------------------------------------------------------ content checks
def shape_diff(a, b, path=""):
    """Where two content trees differ in shape (keys, list lengths, types). Text may differ; structure may not."""
    out = []
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b), key=str):
            if k not in a or k not in b:
                out.append("%s/%s only in %s" % (path, k, "Arabic" if k in a else "English"))
            else:
                out += shape_diff(a[k], b[k], "%s/%s" % (path, k))
    elif isinstance(a, (list, tuple)) and isinstance(b, (list, tuple)):
        if len(a) != len(b):
            out.append("%s: %d items in Arabic, %d in English" % (path, len(a), len(b)))
        for i, (x, y) in enumerate(zip(a, b)):
            out += shape_diff(x, y, "%s[%d]" % (path, i))
    elif type(a) is not type(b):
        out.append("%s: %s in Arabic, %s in English" % (path, type(a).__name__, type(b).__name__))
    return out


def check_content(ar, en, gar, gen, shared):
    a = json.loads(json.dumps(ar.C))
    e = json.loads(json.dumps(en.C))
    lines = a["demo"].pop("lines")  # Arabic renderings of the English recording; English shows the recording as spoken
    e["demo"].pop("lines")
    problems = shape_diff(a, e) + shape_diff(json.loads(json.dumps(gar.GUIDE)), json.loads(json.dumps(gen.GUIDE)), "/guide")
    ids = [l[0] for clip in shared.LINES.values() for l in clip]
    problems += ["/demo/lines/%s: no Arabic rendering" % i for i in ids if not lines.get(i)]
    problems += ["/demo/lines/%s: not a line of any clip" % i for i in lines if i not in ids]
    return problems


# ------------------------------------------------------------------------------------------------ assets
def image_size(data):
    """(width, height) of a PNG, WebP, JPEG or SVG, read from its header."""
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return struct.unpack(">II", data[16:24])
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        kind = data[12:16]
        if kind == b"VP8X":
            return (int.from_bytes(data[24:27], "little") + 1, int.from_bytes(data[27:30], "little") + 1)
        if kind == b"VP8 ":
            w, h = struct.unpack("<HH", data[26:30])
            return (w & 0x3FFF, h & 0x3FFF)
        if kind == b"VP8L":
            bits = int.from_bytes(data[21:25], "little")
            return ((bits & 0x3FFF) + 1, ((bits >> 14) & 0x3FFF) + 1)
    if data[:2] == b"\xff\xd8":
        i = 2
        while i < len(data) - 9:
            if data[i] != 0xFF:
                i += 1
                continue
            marker = data[i + 1]
            if marker in (0xC0, 0xC1, 0xC2):
                h, w = struct.unpack(">HH", data[i + 5:i + 9])
                return (w, h)
            i += 2 + struct.unpack(">H", data[i + 2:i + 4])[0]
    m = re.search(rb'viewBox="\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)', data[:2000])
    if m:
        return (round(float(m.group(1))), round(float(m.group(2))))
    raise ValueError("unknown image format")


class Out:
    """Writes files into web/dist and remembers what went where."""

    def __init__(self, root):
        self.root = root
        self.files = []

    def put(self, data, rel, fingerprint=True):
        if isinstance(data, str):
            data = data.encode("utf-8")
        if fingerprint:
            stem, dot, ext = rel.rpartition(".")
            rel = "%s.%s.%s" % (stem, hashlib.sha256(data).hexdigest()[:10], ext)
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        self.files.append(rel)
        return "/" + rel

    def copy(self, src, rel, fingerprint=True):
        return self.put(Path(src).read_bytes(), rel, fingerprint)


def vtt(clip, shared, ar):
    """Arabic subtitles for an English clip, placed at the top of the frame so they never cover the English
    captions burned into the recording."""
    def ts(t):
        return "%02d:%02d:%06.3f" % (int(t // 3600), int(t % 3600 // 60), t % 60)
    cues = ["WEBVTT", ""]
    for n, (lid, _who, a, b, _said) in enumerate(shared.LINES[clip], 1):
        cues += [str(n), "%s --> %s line:4%% position:50%% align:center" % (ts(a), ts(b)), pages.plain(ar.C["demo"]["lines"][lid]), ""]
    return "\n".join(cues)


def build_assets(out, shared, ar):
    u = {"img": {}, "media": {}, "downloads": {"ar": {}, "en": {}}, "og": {}}
    # fonts: the brand's faces, fingerprinted; fonts.css is rewritten to point at the copies
    font_urls = {}
    for f in sorted((BRAND / "fonts").glob("*.woff2")):
        font_urls[f.name] = out.copy(f, "assets/fonts/" + f.name)
    for f in sorted((BRAND / "fonts").glob("OFL-*.txt")):
        out.copy(f, "assets/fonts/" + f.name, fingerprint=False)
    fonts_css = (BRAND / "fonts" / "fonts.css").read_text(encoding="utf-8")
    fonts_css = re.sub(r'url\("([^"]+\.woff2)"\)', lambda m: 'url("%s")' % font_urls[m.group(1)], fonts_css)
    css = "\n".join([fonts_css, (BRAND / "assets" / "tokens.css").read_text(encoding="utf-8"),
                     (WEB / "src" / "styles.css").read_text(encoding="utf-8")])
    u["css"] = out.put(css, "assets/site.css")
    u["js"] = out.copy(WEB / "src" / "site.js", "assets/site.js")
    u["preload"] = {
        "ar": [font_urls["ibm-plex-sans-arabic-arabic-400.woff2"], font_urls["alexandria-arabic-var.woff2"]],
        "en": [font_urls["archivo-latin-var.woff2"]],
    }
    # marks
    marks = {"favicon": "favicon.svg", "mark": "horus-mark-gold.svg", "seal": "horus-seal-gold.svg",
             "lockup_bi": "horus-lockup-bilingual-on-dark.svg", "lockup_bi_rtl": "horus-lockup-bilingual-on-dark-rtl.svg",
             "lockup_en": "horus-lockup-en-on-dark.svg", "lockup_ar_rtl": "horus-lockup-ar-on-dark-rtl.svg"}
    for key, name in marks.items():
        data = (BRAND / "assets" / name).read_bytes()
        url = out.put(data, "assets/img/" + name)
        u["img"][key] = (url,) + tuple(image_size(data)) if key.startswith("lockup") else url
    # the demo: clips under /media (the Worker serves byte ranges), posters and Arabic subtitles under /assets
    media = ASSETS / "media"
    for key, clip in shared.CLIPS.items():
        u["media"][key] = {
            "video": out.copy(media / clip["video"], "media/" + clip["video"]),
            "poster": out.copy(media / clip["poster"], "assets/media/" + clip["poster"]),
            "vtt": out.put(vtt(key, shared, ar), "assets/media/%s.ar.vtt" % clip["video"].rsplit(".", 1)[0]),
        }
    # sharing images (web/tools/render.py og)
    for lang in ("ar", "en"):
        og = ASSETS / "og" / ("og-%s.png" % lang)
        if og.exists():
            u["og"][lang] = out.copy(og, "assets/og/" + og.name)
        else:
            print("  ! %s is missing: run web/tools/render.py og" % og.relative_to(REPO), file=sys.stderr)
            u["og"][lang] = u["img"]["mark"]
    # the scope-of-work templates (web/tools/make-templates.py)
    for lang in ("ar", "en"):
        for kind in ("docx", "pdf"):
            name = "horus-scope-of-work-template-%s.%s" % (lang, kind)
            src = ASSETS / "downloads" / name
            if not src.exists():
                print("  ! %s is missing: run web/tools/make-templates.py" % src.relative_to(REPO), file=sys.stderr)
                u["downloads"][lang][kind] = {"url": "#", "name": name, "kb": 0}
                continue
            data = src.read_bytes()
            u["downloads"][lang][kind] = {"url": out.put(data, "assets/downloads/" + name), "name": name, "kb": max(1, round(len(data) / 1024))}
    return u


def build_samples(out, lang):
    """The sample pages, from web/assets/samples/manifest.json (see the note inside it): the "what you receive"
    exhibits of this language's page, in the order of pages.<lang>, and the demo's two sample pages (stills)."""
    folder = ASSETS / "samples"
    m = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    other = "en" if lang == "ar" else "ar"
    pick = lambda d: d.get(lang) or d.get(other) or ""  # noqa: E731

    def image(entry):
        data = (folder / pick(entry["file"])).read_bytes()
        w, h = image_size(data)
        return {"url": out.put(data, "assets/samples/" + pick(entry["file"])), "w": w, "h": h}
    by_id = {it["id"]: it for it in m["items"]}
    missing = [i for i in m["pages"][lang] if i not in by_id]
    if missing:
        sys.exit("web/assets/samples/manifest.json: pages.%s lists %s, which is not an item" % (lang, ", ".join(missing)))
    items = [{"img": image(it), "tall": bool(it.get("tall")), "title": pick(it["title"]), "caption": pick(it["caption"]),
              "alt": pick(it["alt"])} for it in (by_id[i] for i in m["pages"][lang])]
    stills = {key: {"img": image(st), "label": pick(st["label"]), "meta": pick(st["meta"]), "caption": pick(st["caption"]),
                    "alt": pick(st["alt"])} for key, st in m.get("stills", {}).items()}
    return {"items": items, "stills": stills, "recommendation": pick(m["recommendation"]), "note": pick(m.get("display_note") or {})}


HEADERS = """# Headers for files served straight from static assets (Cloudflare reads this; it is not uploaded as a file).
# Pages, downloads and clips go through the Worker, which sets its own headers.
/assets/*
  Cache-Control: public, max-age=31536000, immutable
  X-Content-Type-Options: nosniff
  Referrer-Policy: strict-origin-when-cross-origin
"""


def build():
    shared, ar, en, gar, gen = load("shared"), load("ar"), load("en"), load("guide_ar"), load("guide_en")
    problems = check_content(ar, en, gar, gen, shared)
    if problems:
        sys.exit("The Arabic and English content have drifted apart:\n  " + "\n  ".join(problems))
    if DIST.exists():
        shutil.rmtree(DIST)
    DIST.mkdir(parents=True)
    out = Out(DIST)
    urls = build_assets(out, shared, ar)
    xa = pages.Ctx(ar, gar, shared, urls, build_samples(out, "ar"))
    xe = pages.Ctx(en, gen, shared, urls, build_samples(out, "en"))
    out.put(pages.home(xa), "index.html", fingerprint=False)
    out.put(pages.home(xe), "en/index.html", fingerprint=False)
    # the scope-of-work guide (pages.guide) is off the site since 15 Dec 2026: the Worker sends its old addresses to
    # section 7, and content/guide_*.py stays, because section 7 and the downloadable templates read it
    out.put(pages.not_found(xa, xe), "404.html", fingerprint=False)
    out.put("User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n" % SITE, "robots.txt", fingerprint=False)
    locs = []
    for ar_path, en_path in (("/", "/en/"),):
        for path in (ar_path, en_path):
            locs.append('<url><loc>%s%s</loc><xhtml:link rel="alternate" hreflang="ar" href="%s%s"/><xhtml:link rel="alternate" hreflang="en" href="%s%s"/></url>'
                        % (SITE, path, SITE, ar_path, SITE, en_path))
    out.put('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" xmlns:xhtml="http://www.w3.org/1999/xhtml">\n'
            + "\n".join(locs) + "\n</urlset>\n", "sitemap.xml", fingerprint=False)
    out.put(HEADERS, "_headers", fingerprint=False)
    total = sum((DIST / f).stat().st_size for f in out.files)
    print("built web/dist: %d files, %.1f MB" % (len(out.files), total / 1048576))
    spec = importlib.util.spec_from_file_location("horus_worker_build", WEB / "worker" / "build.py")
    worker_build = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker_build)
    worker_build.build()


if __name__ == "__main__":
    if "--check" in sys.argv:
        s, a, e, ga, ge = load("shared"), load("ar"), load("en"), load("guide_ar"), load("guide_en")
        p = check_content(a, e, ga, ge, s)
        print("\n".join(p) if p else "content: Arabic and English carry the same keys")
        sys.exit(1 if p else 0)
    build()
