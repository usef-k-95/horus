# -*- coding: utf-8 -*-
"""HTML templates of the Horus website. Standard library only, Python 3.9+ (the system python3 runs the build).

One set of templates serves both languages: every word comes from web/content (ar.py, en.py, guide_ar.py,
guide_en.py, shared.py), so the Arabic and English pages cannot drift apart. Content strings may carry inline HTML
(<bdi>, <strong>) and are inserted as they are; attributes get the text with tags stripped and escaped.
No inline styles and no inline scripts: the Content-Security-Policy allows the site's own files only."""
import html
import json
import re

SITE = "https://horushq.ai"
FSI, PDI = "⁨", "⁩"  # first-strong isolate: keeps a Latin run whole inside Arabic plain text


def esc(s):
    return html.escape(str(s), quote=True)


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", str(s)))


def attr(s):
    return esc(plain(s))


def n2(i):
    return "%02d" % i


class Ctx:
    """What a template needs: the language's words, the shared facts and the asset URLs."""

    def __init__(self, lang_mod, guide_mod, shared, urls, samples):
        self.c = lang_mod.C
        self.g = guide_mod.GUIDE
        self.s = shared
        self.u = urls
        self.samples = samples
        self.lang = lang_mod.LANG
        self.dir = lang_mod.DIR
        self.other = lang_mod.OTHER
        self.ar = self.lang == "ar"
        self.home = "/" if self.ar else "/en/"
        self.guide = self.home + "scope-of-work/"
        self.other_home = "/en/" if self.ar else "/"

    def t(self, s):
        """A time or figure that must read left to right inside Arabic."""
        return '<bdi dir="ltr">%s</bdi>' % s if self.ar else s


# ------------------------------------------------------------------------------------------------ document
def document(x, *, title, description, path, alt_path, main, page_class="", nav_prefix=""):
    c = x.c
    canonical = SITE + path
    ar_path, en_path = (path, alt_path) if x.ar else (alt_path, path)
    fonts = "".join('<link rel="preload" href="%s" as="font" type="font/woff2" crossorigin>\n' % f for f in x.u["preload"][x.lang])
    og = x.u["og"][x.lang]
    msg = dict(c["msg"])
    if x.ar:  # plain text for the script: isolate the Latin runs so they cannot jump across the Arabic punctuation
        msg = {k: v.replace(x.s.CONTACT, FSI + x.s.CONTACT + PDI) for k, v in msg.items()}
    ld = {
        "@context": "https://schema.org",
        "@type": "Organization",
        "name": "Horus",
        "alternateName": "حورس",
        "url": SITE + "/",
        "logo": SITE + x.u["img"]["mark"],
        "email": x.s.CONTACT,
        "description": plain(c["site"]["description"]),
    }
    head = f"""<!doctype html>
<html lang="{x.lang}" dir="{x.dir}">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{attr(title)}</title>
<meta name="description" content="{attr(description)}">
<link rel="canonical" href="{canonical}">
<link rel="alternate" hreflang="ar" href="{SITE}{ar_path}">
<link rel="alternate" hreflang="en" href="{SITE}{en_path}">
<link rel="alternate" hreflang="x-default" href="{SITE}{ar_path}">
<meta name="theme-color" content="#08090B">
<meta name="color-scheme" content="dark">
<link rel="icon" href="{x.u["img"]["favicon"]}" type="image/svg+xml">
{fonts}<link rel="stylesheet" href="{x.u["css"]}">
<script src="{x.u["js"]}" defer></script>
<meta property="og:type" content="website">
<meta property="og:site_name" content="{"حورس" if x.ar else "Horus"}">
<meta property="og:locale" content="{"ar_AR" if x.ar else "en_GB"}">
<meta property="og:locale:alternate" content="{"en_GB" if x.ar else "ar_AR"}">
<meta property="og:title" content="{attr(title)}">
<meta property="og:description" content="{attr(description)}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="{SITE}{og}">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta property="og:image:alt" content="{attr(c["site"]["og_alt"])}">
<meta name="twitter:card" content="summary_large_image">
<script type="application/ld+json">{json.dumps(ld, ensure_ascii=False)}</script>
</head>
<body class="{page_class}" data-msg="{esc(json.dumps(msg, ensure_ascii=False))}">
<a class="skip" href="#main">{c["site"]["skip"]}</a>
"""
    return head + header(x, alt_path, nav_prefix) + '<main id="main">\n' + main + "</main>\n" + footer(x) + "</body>\n</html>\n"


def lockup(x, cls=""):
    """Bilingual lockup on wide screens, the page language's own lockup on narrow ones. The mark is never mirrored:
    the -rtl files put the mark on the right for Arabic pages, as the brand kit prescribes."""
    img = x.u["img"]
    wide, narrow = (img["lockup_bi_rtl"], img["lockup_ar_rtl"]) if x.ar else (img["lockup_bi"], img["lockup_en"])
    return (f'<picture class="{cls}"><source media="(min-width: 720px)" srcset="{wide[0]}" width="{wide[1]}" height="{wide[2]}">'
            f'<img src="{narrow[0]}" width="{narrow[1]}" height="{narrow[2]}" alt="{attr(x.c["site"]["lockup_alt"])}"></picture>')


def header(x, alt_path, nav_prefix):
    c = x.c
    items = "".join(f'<li><a href="{nav_prefix}#{k}">{v}</a></li>' for k, v in c["nav"])
    o = x.other
    return f"""<header class="hdr">
<div class="wrap hdr-in">
<a class="brand" href="{x.home}" aria-label="{attr(c["site"]["name"] + " · " + c["site"]["home"])}">{lockup(x)}</a>
<nav class="nav" id="nav" aria-label="{attr(c["site"]["menu"])}"><ul>{items}</ul></nav>
<a class="lang" href="{alt_path}" hreflang="{o["lang"]}" lang="{o["lang"]}" title="{attr(o["title"])}" data-lang-switch>{o["label"]}</a>
<a class="btn btn-primary hdr-cta" href="{nav_prefix}#send">{c["cta"]["send"]}</a>
<button class="menu-btn" type="button" aria-expanded="false" aria-controls="nav"><span class="bars" aria-hidden="true"></span><span class="sr">{c["site"]["menu"]}</span></button>
</div>
</header>
"""


def footer(x):
    c, f = x.c, x.c["footer"]
    o = x.other
    phones = "".join(f'<li><a class="tel" href="tel:{n}"><bdi dir="ltr">{shown}</bdi></a></li>' for n, shown in x.s.PHONES)
    return f"""<footer class="ftr">
<div class="wrap">
<div class="ftr-in">
<div>{lockup(x, "ftr-mark")}<p class="ftr-line">{f["line"]}</p></div>
<div><h2>{f["contact_label"]}</h2><ul><li><a class="mail" href="mailto:{x.s.CONTACT}"><bdi>{x.s.CONTACT}</bdi></a></li>{phones}</ul></div>
<div><h2>{f["pages_label"]}</h2><ul><li><a href="{x.home}">{c["site"]["home"]}</a></li><li><a href="{x.other_home}" hreflang="{o["lang"]}" lang="{o["lang"]}">{o["label"]}</a></li></ul></div>
</div>
<div class="ftr-base"><span>{f["privacy"]}</span><span>{f["rights"]}</span></div>
</div>
</footer>
"""


def eyebrow(i, text):
    return f'<p class="eyebrow"><b>{n2(i)}</b> · {text}</p>'


def section(sid, i, block, inner, cls="sec"):
    return (f'<section class="{cls}" id="{sid}" aria-labelledby="{sid}-h">\n<div class="wrap">\n'
            f'{eyebrow(i, block["eyebrow"])}\n<h2 class="title" id="{sid}-h">{block["title"]}</h2>\n{inner}</div>\n</section>\n')


# ------------------------------------------------------------------------------------------------ home
def home(x):
    c = x.c
    # sections 8 (deployment) and 9 (questions) are off the page since 15 Dec 2026; deployment() and faq() and their
    # text in content/ stay, so either can come back with one word here
    parts = [hero(x), what(x), why(x), how(x), demo(x), receive(x), kinds(x), scope(x), start(x)]
    return document(x, title=c["site"]["title"], description=c["site"]["description"], path=x.home,
                    alt_path=x.other_home, main="".join(parts), page_class="home")


def hero(x):
    c, h = x.c, x.c["hero"]
    tiles = []
    for s in c["stats"]:
        pre = f'<span class="stat-pre">{s["pre"]}</span>' if s.get("pre") else ""
        tiles.append(f'<li class="stat"><span class="stat-fig">{pre}<span class="stat-n" dir="ltr">{s["n"]}</span>'
                     f'<span class="stat-unit">{s["unit"]}</span></span><span class="stat-label">{s["label"]}</span>'
                     f'<span class="src">{s["src"]}</span></li>')
    return f"""<section class="hero" aria-labelledby="hero-h">
<div class="wrap">
<div class="hero-in">
<div class="hero-text">
<h1 id="hero-h">{h["h1"]}</h1>
<p class="hero-lead">{h["lead"]}</p>
<p class="hero-sub">{h["sub"]}</p>
<div class="actions"><a class="btn btn-primary" href="#send">{c["cta"]["send"]}</a><a class="btn" href="#demo">{c["cta"]["watch"]}</a></div>
<p class="motto">{h["motto"]}</p>
</div>
<div class="hero-seal" aria-hidden="true"><img src="{x.u["img"]["seal"]}" width="200" height="200" alt=""></div>
</div>
<ul class="stats">{"".join(tiles)}</ul>
</div>
</section>
"""


def what(x):
    b = x.c["what"]
    cards = "".join(f'<article class="card"><span class="num">{n2(i)}</span><h3>{k["h"]}</h3><p>{k["p"]}</p><div class="outs">{k["outs"]}</div></article>'
                    for i, k in enumerate(b["cards"], 1))
    return section("what", 1, b, f'<div class="grid c3">{cards}</div>\n')


def why(x):
    b = x.c["why"]
    rows = "".join(f'<tr><th scope="row"><span><span class="num">{n2(i)}</span><span>{r["h"]}</span></span></th>'
                   f'<td class="usual" data-label="{attr(b["col_usual"])}">{r["usual"]}</td>'
                   f'<td class="horus" data-label="{attr(b["col_horus"])}">{r["horus"]}</td></tr>'
                   for i, r in enumerate(b["rows"], 1))
    table = (f'<table class="cmp"><caption class="sr">{b["title"]}</caption><thead><tr><th scope="col">{b["col_reason"]}</th>'
             f'<th scope="col" class="usual">{b["col_usual"]}</th><th scope="col" class="horus">{b["col_horus"]}</th></tr></thead>'
             f'<tbody>{rows}</tbody></table>\n')
    return section("why", 2, b, table)


def how(x):
    b = x.c["how"]
    steps = "".join(f'<li class="tl-step"><div class="tl-head"><span class="num">{n2(i)}</span><h3>{s["h"]}</h3></div>'
                    f'<p class="tl-does"><span class="sr">{b["horus_does"]}: </span>{s["does"]}</p>'
                    f'<p class="tl-dec"><span class="sr">{b["client_decides"]}: </span>{s["decides"]}</p></li>'
                    for i, s in enumerate(b["steps"], 1))
    inner = (f'<div class="span"><span>{b["span_from"]}</span><span class="span-mid">{b["span"]}</span><span class="span-end">{b["span_to"]}</span></div>\n'
             f'<ol class="tl">{steps}</ol>\n'
             f'<div class="legend" aria-hidden="true"><span><i></i>{b["legend_step"]}</span><span><i class="d"></i>{b["legend_decision"]}</span></div>\n'
             f'<p class="takeaway">{b["takeaway"]}</p>\n')
    return section("how", 3, b, inner)


def demo(x):
    d = x.c["demo"]
    strip = []
    for s in d["strip"]:
        cls = "strip-t word" if s.get("word") else "strip-t"
        t = s["t"] if s.get("word") else x.t(s["t"])
        strip.append(f'<li><span class="{cls}">{t}</span><span class="strip-h">{s["h"]}</span></li>')
    steps = "".join(demo_step(x, i, s) for i, s in enumerate(d["steps"], 1))
    inner = (f'<p class="lead">{d["lead"]}</p>\n<ol class="strip" aria-label="{attr(d["strip_label"])}">{"".join(strip)}</ol>\n'
             f'<div class="steps">{steps}</div>\n<p class="note demo-note">{d["note"]}</p>\n')
    return section("demo", 4, d, inner)


def demo_step(x, i, s):
    t = f'<span class="word">{s["t"]}</span>' if s.get("word") else f'<span dir="ltr">{s["t"]}</span>'
    text = [f'<p class="step-k"><span class="num">{n2(i)}</span><span class="sep" aria-hidden="true"></span>{t}</p>',
            f'<h3>{s["h"]}</h3>', f'<p class="step-p">{s["p"]}</p>']
    if s.get("points"):
        text.append('<ul class="points">' + "".join(f"<li>{p}</li>" for p in s["points"]) + "</ul>")
    if s.get("quote"):
        orig = f'<span class="orig" lang="en" dir="ltr">{s["quote_orig"]}</span>' if s.get("quote_orig") else ""
        text.append(f'<div class="quote"><p class="quote-label">{s["quote_label"]}</p><blockquote><p>{s["quote"]}</p></blockquote>{orig}</div>')
    sid = s["id"]
    if sid in x.s.CLIPS:
        media = clip(x, sid, s)
    elif sid in x.samples["stills"]:
        media = still(x, sid)
    elif s.get("facts"):
        media = facts(x, s)
    else:
        media = ""
    wide = " wide" if sid == "meeting" else ""
    return f'<article class="step{wide}" id="step-{sid}"><div class="step-text">{"".join(text)}</div>{media}</article>'


def clip(x, key, s):
    d = x.c["demo"]
    meta = d["clips"][key]
    u = x.u["media"][key]
    track = (f'<track kind="subtitles" srclang="ar" label="{attr(d["live_caption"])}" src="{u["vtt"]}"{" default" if x.ar else ""}>'
             if u.get("vtt") else "")
    note = f'<p class="frame-note">{s["media_note"]}</p>' if s.get("media_note") else ""
    lines = []
    for lid, who, _a, _b, said in x.s.LINES[key]:
        label = d["speaker"][who]
        if x.ar:
            lines.append(f'<li><span class="who {who}">{label}</span><span class="tr">{d["lines"][lid]}</span>'
                         f'<span class="said" lang="en" dir="ltr">{esc(said)}</span></li>')
        else:
            lines.append(f'<li><span class="who {who}">{label}</span><span class="said">{esc(said)}</span></li>')
    tx = (f'<details class="tx"><summary>{d["transcript"]}</summary><p class="tx-note">{d["transcript_note"]}</p>'
          f'<ol>{"".join(lines)}</ol></details>')
    w, h = x.s.MEDIA_SIZE
    return (f'<figure class="frame clip-frame"><figcaption class="frame-bar"><span>{meta["title"]}</span><span class="dur">{meta["dur"]}</span></figcaption>'
            f'<div class="clip">'
            f'<video controls preload="none" playsinline width="{w}" height="{h}" data-poster="{u["poster"]}" aria-label="{attr(meta["alt"])}">'
            f'<source src="{u["video"]}" type="video/mp4">{track}</video></div>{note}{tx}</figure>')


def still(x, key):
    """A sample page from web/assets/samples/manifest.json (stills), linked to itself at full size."""
    st = x.samples["stills"][key]
    img = st["img"]
    page = " page" if img["h"] > img["w"] else ""
    return (f'<figure class="frame still{page}"><div class="frame-bar"><span>{st["label"]}</span><span class="dur">{st["meta"]}</span></div>'
            f'<a class="still-img" href="{img["url"]}" title="{attr(x.c["receive"]["enlarge"])}">'
            f'<img src="{img["url"]}" width="{img["w"]}" height="{img["h"]}" alt="{attr(st["alt"])}" loading="lazy" decoding="async"></a>'
            f'<figcaption class="frame-note">{st["caption"]}</figcaption></figure>')


def facts(x, s):
    c1, c2 = s["facts_cols"]
    rows = "".join(f'<tr><th scope="row"><span class="num">{n2(i)}</span></th><td data-label="{attr(c1)}">{a}</td>'
                   f'<td class="chg" data-label="{attr(c2)}">{b}</td></tr>' for i, (a, b) in enumerate(s["facts"], 1))
    return (f'<figure class="frame changes"><figcaption class="frame-bar"><span>{s["facts_title"]}</span></figcaption>'
            f'<table class="ftab"><thead><tr><th scope="col"><span class="sr">#</span></th><th scope="col">{c1}</th><th scope="col" class="chg">{c2}</th></tr></thead>'
            f'<tbody>{rows}</tbody></table><p class="frame-note">{s["facts_src"]}</p></figure>')


def receive(x):
    r = x.c["receive"]
    dl = "".join(f"<div><dt>{a}</dt><dd>{b}</dd></div>" for a, b in r["list"])
    figs = []
    for it in x.samples["items"]:
        img = it["img"]
        tall = " tall" if it["tall"] else ""
        figs.append(f'<figure class="sample{tall}"><a href="{img["url"]}" title="{attr(r["enlarge"])}">'
                    f'<img src="{img["url"]}" width="{img["w"]}" height="{img["h"]}" alt="{attr(it["alt"])}" loading="lazy" decoding="async"></a>'
                    f'<figcaption><b>{it["title"]}</b>{it["caption"]}</figcaption></figure>')
    rec = x.samples["recommendation"]
    reasons = "".join(f"<li><b>{a}</b>{b}</li>" for a, b in rec["reasons"])
    note = x.samples.get("note") or r["samples_note"]
    inner = f"""<p class="lead">{r["lead"]}</p>
<div class="recv">
<div class="recv-samples"><h3 class="sublabel">{r["samples_label"]}</h3><div class="samples">{"".join(figs)}</div><p class="note">{note}</p></div>
<div class="recv-foot">
<div><h3 class="sublabel">{r["list_label"]}</h3><dl class="dlist">{dl}</dl></div>
<section class="rec" aria-labelledby="rec-h"><p class="rec-label">{r["rec_label"]}</p><h3 id="rec-h">{rec["title"]}</h3>
<p class="rec-decision">{rec["decision"]}</p><ul class="rec-reasons">{reasons}</ul><p class="rec-cond">{rec["conditions"]}</p></section>
</div>
</div>
"""
    return section("deliverables", 5, r, inner)


def kinds(x):
    b = x.c["kinds"]
    cards = "".join(f'<article class="card"><span class="num">{n2(i)}</span><h3>{k["h"]}</h3><p>{k["p"]}</p><div class="outs">{k["outs"]}</div></article>'
                    for i, k in enumerate(b["cards"], 1))
    return section("engagements", 6, b, f'<div class="grid c3">{cards}</div>\n')


def downloads(x, lang=None):
    """Links to the scope-of-work templates. lang=None: the page's language first, then the other."""
    g = x.g["template"]
    out = []
    langs = [lang] if lang else ([x.lang, "en" if x.ar else "ar"])
    for lg in langs:
        for kind in ("docx", "pdf"):
            f = x.u["downloads"][lg][kind]
            label = g[lg]
            out.append(f'<a class="dl" href="{f["url"]}" download="{f["name"]}" hreflang="{lg}"><span class="ext">{kind.upper()}</span>'
                       f'<span>{g[kind]} · {label}</span><span class="kb" dir="ltr">{f["kb"]} KB</span></a>')
    return '<div class="dl-row">' + "".join(out) + "</div>"


def scope(x):
    b = x.c["scope"]
    els = "".join(f'<li><span class="num">{n2(i)}</span><b>{e["h"]}</b><span class="d">{e["brief"]}</span></li>'
                  for i, e in enumerate(x.g["elements"]["items"], 1))
    inner = (f'<p class="lead">{b["lead"]}</p>\n<ol class="els">{els}</ol>\n'
             f'<h3 class="sublabel">{b["downloads_label"]}</h3>\n{downloads(x)}\n<p class="note">{b["downloads_note"]}</p>\n')
    return section("scope", 7, b, inner)


def deployment(x):
    b = x.c["deploy"]
    labels = '<div class="ways-labels" aria-hidden="true"><span></span>' + "".join(f"<span>{l}</span>" for l in b["rows_label"]) + "</div>"
    ways = []
    for o in b["options"]:
        cells = "".join(f"<div><dt>{l}</dt><dd>{v}</dd></div>" for l, v in zip(b["rows_label"], o["cells"]))
        ways.append(f'<article class="way"><div class="way-head"><span class="way-k">{o["k"]}</span><h3>{o["h"]}</h3>'
                    f'<span class="tag">{b["live"]}</span></div><dl>{cells}</dl></article>')
    hl = "".join(f"<li><b>{a}</b><span>{v}</span></li>" for a, v in b["handling"])
    inner = (f'<div class="ways" role="group" aria-label="{attr(b["table_caption"])}">{labels}{"".join(ways)}</div>\n'
             f'<p class="takeaway">{b["takeaway"]}</p>\n<h3 class="sublabel">{b["handling_label"]}</h3>\n<ul class="handling">{hl}</ul>\n')
    return section("deployment", 8, b, inner)


def faq(x):
    b = x.c["faq"]
    items = "".join(f'<div><dt><span class="num">{n2(i)}</span><span>{q}</span></dt><dd>{a}</dd></div>' for i, (q, a) in enumerate(b["items"], 1))
    return section("questions", 9, b, f'<dl class="faq">{items}</dl>\n')


# ------------------------------------------------------------------------------------------------ the forms
def form(x, kind):
    """The two request forms. They post to the request API without the script too (multipart); site.js adds
    inline checks, the messages and the request number. The language choice travels as `language` (ar | en).
    The demo request asks for the name, the email, the organisation and a contact number only; its language is the
    page's."""
    f, c = x.c["form"], x.c
    p = "f" if kind == "engagement" else "d"
    demo = kind == "demo"
    req = f' <span class="opt">({f["required"]})</span>'
    accept = ",".join("." + e for e in ("pdf", "doc", "docx", "txt", "md", "rtf", "odt", "pages", "ppt", "pptx", "xls", "xlsx", "csv", "zip"))
    country = (f'<div class="field"><label for="{p}-country">{f["country"]}</label>'
               f'<input id="{p}-country" name="country" type="text" autocomplete="country-name" maxlength="300" required></div>')
    phone = (f'<div class="field"><label for="{p}-phone">{f["phone"]}</label><input id="{p}-phone" name="phone" type="tel" autocomplete="tel" maxlength="40" required dir="ltr" placeholder="{attr(f["phone_ph"])}"></div>')
    pre = "ar" if x.ar else "en"
    radios = []
    for v in ("ar", "en"):
        mark = f' <small>({f["language_default"]})</small>' if (x.ar and v == "ar") else ""
        checked = " checked" if v == pre else ""
        radios.append(f'<label><input type="radio" name="language" value="{v}"{checked}><span class="box" aria-hidden="true"></span>'
                      f'<span lang="{v}">{f["language_" + v]}{mark}</span></label>')
    help_txt = f["language_help"]
    help_html = f'<p class="help" id="{p}-lang-help">{help_txt}</p>' if help_txt else ""
    described = f' aria-describedby="{p}-lang-help"' if help_txt else ""
    submit = f["submit_demo"] if demo else f["submit_send"]
    note = f["note_demo"] if demo else f["note_send"]
    second = (f'<div class="two"><div class="field"><label for="{p}-name">{f["name"]}</label><input id="{p}-name" name="name" type="text" autocomplete="name" maxlength="300" required placeholder="{attr(f["name_ph"])}"></div>'
              f'<div class="field"><label for="{p}-email">{f["email"]}</label><input id="{p}-email" name="email" type="email" autocomplete="email" maxlength="300" required dir="ltr" placeholder="name@ministry.gov"></div></div>')
    first = (f'<div class="two"><div class="field"><label for="{p}-org">{f["organisation"]}</label><input id="{p}-org" name="organisation" type="text" autocomplete="organization" maxlength="300" required placeholder="{attr(f["organisation_ph"])}"></div>'
             + (phone if demo else country) + "</div>")
    if demo:
        scope_fields = ""
        language = f'<input type="hidden" name="language" value="{pre}">\n'
    else:
        scope_fields = f"""<div class="field"><label for="{p}-file">{f["file"]}</label>
<div class="drop"><input id="{p}-file" type="file" name="scope_file" accept="{accept}" aria-describedby="{p}-file-help"><span class="drop-cta" data-file-name>{f["file_cta"]}</span><span class="drop-help" id="{p}-file-help">{f["file_help"]}</span></div>
<button class="file-clear" type="button" data-file-clear hidden>{f["file_remove"]}</button></div>
<div class="field"><label for="{p}-text">{f["text"]}</label><textarea id="{p}-text" name="scope_text" rows="5" maxlength="60000" placeholder="{attr(f["text_ph"])}"></textarea></div>
"""
        language = f'<fieldset class="field"{described}><legend>{f["language"]}</legend><div class="choice">{"".join(radios)}</div>{help_html}</fieldset>\n'
    return f"""<form class="form" action="/api/requests" method="post" enctype="multipart/form-data" data-kind="{kind}" novalidate>
<noscript><p class="noscript">{f["noscript"]}</p></noscript>
<input type="hidden" name="kind" value="{kind}">
<div class="fields">
{scope_fields}{first}
{second}
{language}<div class="hp" aria-hidden="true"><label for="{p}-website">{f["honeypot"]}</label><input id="{p}-website" name="website" type="text" tabindex="-1" autocomplete="off"></div>
<div class="form-foot"><button class="btn btn-primary" type="submit">{submit}</button><p class="form-note">{note}</p></div>
<div class="status" data-status role="status" aria-live="polite"></div>
</div>
</form>"""


def start(x):
    s, r = x.c["send"], x.c["request"]
    nxt = "".join(f'<li><span class="num">{n2(i)}</span><span>{t}</span></li>' for i, t in enumerate(s["next"], 1))
    return f"""<section class="sec start-sec" id="send" aria-labelledby="send-h">
<div class="wrap start">
<div class="start-text">
{eyebrow(8, s["eyebrow"])}
<h2 class="title" id="send-h">{s["title"]}</h2>
<p class="lead">{s["lead"]}</p>
<h3 class="sublabel">{s["next_label"]}</h3>
<ol class="next">{nxt}</ol>
</div>
{form(x, "engagement")}
</div>
<div class="wrap">
<div class="request start" id="request-demo">
<div class="start-text"><h3 id="request-demo-h">{r["title"]}</h3><p class="lead">{r["lead"]}</p><p class="note">{r["note"]}</p></div>
{form(x, "demo")}
</div>
</div>
</section>
"""


# ------------------------------------------------------------------------------------------------ the guide
def guide(x):
    g, c = x.g, x.c
    facts_html = "".join(f'<li class="stat"><span class="stat-fig"><span class="stat-n" dir="ltr">{n}</span><span class="stat-unit">{u}</span></span>'
                         f'<span class="stat-label">{l}</span></li>' for n, u, l in g["facts"])
    toc = "".join(f'<li><a href="#{k}"><span class="num">{n2(i)}</span><span>{v}</span></a></li>' for i, (k, v) in enumerate(g["toc"], 1))
    ghero = f"""<section class="ghero" aria-labelledby="g-h">
<div class="wrap">
<nav class="crumbs" aria-label="{attr(g["crumb"])}"><a href="{x.home}">{c["site"]["name"]}</a><i aria-hidden="true"></i><span aria-current="page">{g["crumb"]}</span></nav>
<h1 id="g-h">{g["h1"]}</h1>
<p class="lead">{g["lead"]}</p>
<ul class="stats facts">{facts_html}</ul>
<nav class="toc" aria-labelledby="toc-h"><h2 id="toc-h">{g["toc_label"]}</h2><ol>{toc}</ol></nav>
<aside class="aside"><h2>{g["missing_h"]}</h2><p>{g["missing_p"]}</p></aside>
</div>
</section>
"""
    rules = "".join(f'<article class="card"><span class="num">{n2(i)}</span><h3>{a}</h3><p>{b}</p></article>' for i, (a, b) in enumerate(g["rules"]["items"], 1))
    e = g["elements"]
    els = []
    for i, it in enumerate(e["items"], 1):
        els.append(f"""<article class="el" id="el-{it["id"]}"><div class="el-head"><span class="num">{n2(i)}</span><h3>{it["h"]}</h3></div>
<p class="el-what"><b>{e["what"]}:</b> {it["what"]}</p>
<div class="pair"><div class="ex weak"><p class="ex-label"><i aria-hidden="true"></i>{e["weak"]}</p><p>{it["weak"]}</p></div>
<div class="ex good"><p class="ex-label"><i aria-hidden="true"></i>{e["good"]}</p><p>{it["good"]}</p></div></div>
<p class="el-why"><b>{e["why"]}</b><span>{it["why"]}</span></p></article>""")
    checks = "".join(f'<li><i aria-hidden="true"></i><span>{it["check"]}</span></li>' for it in e["items"])
    ex = g["example"]
    doc = "".join(f'<div><dt><span class="num">{n2(i)}</span><span>{it["h"]}</span></dt><dd>{it["good"]}</dd></div>' for i, it in enumerate(e["items"], 1))
    t = g["template"]
    tpl = "".join(f'<div class="tpl-card" lang="{lg}"><h3>{t[lg]}</h3>{downloads(x, lg)}</div>' for lg in ([x.lang, "en" if x.ar else "ar"]))
    cta = g["cta"]
    main = (ghero
            + section("rules", 1, g["rules"], f'<div class="grid c3">{rules}</div>\n')
            + section("elements", 2, e, f'<p class="lead">{e["note"]}</p>\n<div class="els-full">{"".join(els)}</div>\n')
            + section("checklist", 3, g["checklist"], f'<ul class="checks">{checks}</ul>\n<p class="takeaway">{g["checklist"]["note"]}</p>\n')
            + section("example", 4, ex, f'<article class="paper h-theme-paper"><p class="kicker">{ex["doc_kicker"]}</p><h3>{ex["doc_title"]}</h3>'
                      f'<p class="meta">{ex["doc_meta"]}</p><dl>{doc}</dl></article>\n')
            + section("template", 5, t, f'<p class="lead">{t["p"]}</p>\n<div class="tpl">{tpl}</div>\n')
            + f"""<section class="cta-band" aria-labelledby="cta-h"><div class="wrap"><h2 class="title" id="cta-h">{cta["title"]}</h2><p class="lead">{cta["p"]}</p>
<div class="actions"><a class="btn btn-primary" href="{x.home}#send">{cta["button"]}</a><a class="btn" href="{x.home}">{cta["back"]}</a></div></div></section>
""")
    other_guide = "/en/scope-of-work/" if x.ar else "/scope-of-work/"
    return document(x, title=g["title"], description=g["description"], path=x.guide, alt_path=other_guide, main=main,
                    page_class="guide", nav_prefix=x.home)


# ------------------------------------------------------------------------------------------------ 404
def not_found(ar_ctx, en_ctx):
    """One bilingual page: Cloudflare serves it for any address that does not exist."""
    a, e = ar_ctx.c["notfound"], en_ctx.c["notfound"]
    main = f"""<section class="nf wrap">
<p class="nf-code">404</p>
<div lang="ar" dir="rtl"><h1>{a["title"]}</h1><p>{a["p"]}</p><p><a class="link" href="/">{a["home"]}</a></p></div>
<div lang="en" dir="ltr"><h2 class="nf-h">{e["title"]}</h2><p>{e["p"]}</p><p><a class="link" href="/en/">{e["home"]}</a></p></div>
</section>
"""
    page = document(ar_ctx, title=a["title"] + " | " + e["title"], description=plain(ar_ctx.c["site"]["description"]), path="/404.html",
                    alt_path="/en/", main=main, page_class="nf-page")
    # a 404 page must not claim to be the canonical address of anything
    page = re.sub(r'<link rel="(canonical|alternate)"[^>]*>\n', "", page)
    return page.replace("<head>\n", '<head>\n<meta name="robots" content="noindex">\n', 1)
