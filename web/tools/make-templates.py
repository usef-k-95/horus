#!/usr/bin/env python3
"""Write the downloadable scope-of-work templates, in Arabic and English, from web/content/guide_ar.py and guide_en.py.

    python3 web/tools/make-templates.py

Writes, in web/assets/downloads/:
  horus-scope-of-work-template-<lang>.docx   the editable Word file, written directly as WordprocessingML with the
                                             standard library. Arial throughout (it carries Arabic and is on every
                                             computer that opens Word), right to left for Arabic, a box under every
                                             element and clickable check boxes for the checklist.
  horus-scope-of-work-template-<lang>.pdf    the same template for printing, in the brand typography, printed from HTML
                                             by headless Google Chrome.
Needs Google Chrome (for the PDF and for the logo in the Word header). web/build.py copies the results into the site;
run this again after changing the template text in web/content and commit the four files."""
import html
import importlib.util
import re
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.dom import minidom

WEB = Path(__file__).resolve().parent.parent
BRAND = WEB.parent / "brand"
OUT = WEB / "assets" / "downloads"
CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
STAMP = (2026, 12, 1, 0, 0, 0)  # fixed zip times: the same text gives the same file, so its fingerprint stays put

W_NS = ('xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main" '
        'xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships" '
        'xmlns:wp="http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing" '
        'xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main" '
        'xmlns:pic="http://schemas.openxmlformats.org/drawingml/2006/picture" '
        'xmlns:mc="http://schemas.openxmlformats.org/markup-compatibility/2006" '
        'xmlns:w14="http://schemas.microsoft.com/office/word/2010/wordml" mc:Ignorable="w14"')
REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
TEXT_W = 9298  # A4 width 11906 twips less two margins of 1304
INK, INK2, INK3, INK4, GOLD_DEEP, RULE, RULE_STRONG, PANEL = "08090B", "2A2E35", "5B616C", "8B919B", "8A6A1F", "DADCE0", "B9BDC4", "F5F4F0"
LATIN = re.compile(r"[A-Za-z0-9@][A-Za-z0-9@./:_\-]*(?:[ /][A-Za-z0-9@][A-Za-z0-9@./:_\-]*)*")


def load(name):
    spec = importlib.util.spec_from_file_location("horus_site_" + name, WEB / "content" / (name + ".py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def plain(s):
    return html.unescape(re.sub(r"<[^>]+>", "", str(s)))


def esc(s):
    return html.escape(s, quote=True)


# ---------------------------------------------------------------- WordprocessingML
class Doc:
    def __init__(self, ar):
        self.ar = ar

    def run(self, text, rpr="", rtl=False):
        props = rpr + ("<w:rtl/>" if rtl else "")
        return '<w:r>%s<w:t xml:space="preserve">%s</w:t></w:r>' % ("<w:rPr>%s</w:rPr>" % props if props else "", esc(text))

    def runs(self, text, rpr=""):
        """Arabic text in right-to-left runs, Latin fragments (addresses, Word, PDF) in left-to-right runs."""
        text = plain(text)
        if not self.ar:
            return self.run(text, rpr)
        out, pos = [], 0
        for m in LATIN.finditer(text):
            if m.start() > pos:
                out.append(self.run(text[pos:m.start()], rpr, True))
            out.append(self.run(m.group(0), rpr, False))
            pos = m.end()
        if pos < len(text):
            out.append(self.run(text[pos:], rpr, True))
        return "".join(out)

    def p(self, content, style=None, keep=False):
        ppr = ('<w:pStyle w:val="%s"/>' % style if style else "") + ("<w:keepNext/>" if keep else "") + ("<w:bidi/>" if self.ar else "")
        return "<w:p>%s%s</w:p>" % ("<w:pPr>%s</w:pPr>" % ppr if ppr else "", content)

    def table(self, cols, rows, borders, height=None):
        """rows: list of lists of (paragraph xml, fill or None)."""
        b = "".join('<w:%s w:val="single" w:sz="4" w:space="0" w:color="%s"/>' % (side, colour) for side, colour in borders)
        grid = "".join('<w:gridCol w:w="%d"/>' % c for c in cols)
        trs = []
        for row in rows:
            tcs = []
            for (content, fill), width in zip(row, cols):
                shd = '<w:shd w:val="clear" w:color="auto" w:fill="%s"/>' % fill if fill else ""
                tcs.append('<w:tc><w:tcPr><w:tcW w:w="%d" w:type="dxa"/>%s</w:tcPr>%s</w:tc>' % (width, shd, content))
            trpr = '<w:trPr><w:cantSplit/><w:trHeight w:val="%d" w:hRule="atLeast"/></w:trPr>' % height if height else "<w:trPr><w:cantSplit/></w:trPr>"
            trs.append("<w:tr>%s%s</w:tr>" % (trpr, "".join(tcs)))
        return ('<w:tbl><w:tblPr>%s<w:tblW w:w="%d" w:type="pct"/><w:tblBorders>%s</w:tblBorders><w:tblLayout w:type="fixed"/>'
                '<w:tblCellMar><w:top w:w="110" w:type="dxa"/><w:left w:w="150" w:type="dxa"/><w:bottom w:w="110" w:type="dxa"/>'
                '<w:right w:w="150" w:type="dxa"/></w:tblCellMar><w:tblLook w:val="0000"/></w:tblPr><w:tblGrid>%s</w:tblGrid>%s</w:tbl>'
                % ("<w:bidiVisual/>" if self.ar else "", 5000, b, grid, "".join(trs)))

    def checkbox(self):
        font = '<w:rFonts w:ascii="MS Gothic" w:eastAsia="MS Gothic" w:hAnsi="MS Gothic" w:hint="eastAsia"/>'
        return ('<w:sdt><w:sdtPr><w:rPr>%s</w:rPr><w14:checkbox><w14:checked w14:val="0"/>'
                '<w14:checkedState w14:val="2612" w14:font="MS Gothic"/><w14:uncheckedState w14:val="2610" w14:font="MS Gothic"/>'
                '</w14:checkbox></w:sdtPr><w:sdtContent><w:r><w:rPr>%s<w:color w:val="%s"/></w:rPr><w:t>☐</w:t></w:r></w:sdtContent></w:sdt>'
                % (font, font, GOLD_DEEP))


def styles(ar):
    kicker = ('<w:b/><w:bCs/><w:color w:val="%s"/><w:sz w:val="18"/><w:szCs w:val="21"/>' % GOLD_DEEP if ar else
              '<w:b/><w:bCs/><w:caps/><w:color w:val="%s"/><w:spacing w:val="30"/><w:sz w:val="16"/><w:szCs w:val="16"/>' % GOLD_DEEP)

    def para(sid, name, ppr, rpr, extra=""):
        return ('<w:style w:type="paragraph" w:styleId="%s"><w:name w:val="%s"/><w:basedOn w:val="Normal"/>%s<w:qFormat/>'
                '<w:pPr>%s</w:pPr><w:rPr>%s</w:rPr></w:style>' % (sid, name, extra, ppr, rpr))
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:styles %s>'
            '<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Arial" w:eastAsia="Arial" w:hAnsi="Arial" w:cs="Arial"/>'
            '<w:color w:val="%s"/><w:sz w:val="21"/><w:szCs w:val="23"/><w:lang w:val="en-GB" w:eastAsia="en-GB" w:bidi="ar-EG"/></w:rPr></w:rPrDefault>'
            '<w:pPrDefault><w:pPr><w:spacing w:after="120" w:line="300" w:lineRule="auto"/></w:pPr></w:pPrDefault></w:docDefaults>'
            '<w:style w:type="paragraph" w:default="1" w:styleId="Normal"><w:name w:val="Normal"/><w:qFormat/>'
            '<w:rPr><w:rFonts w:ascii="Arial" w:eastAsia="Arial" w:hAnsi="Arial" w:cs="Arial"/></w:rPr></w:style>'
            % (W_NS, INK2)
            + para("Kicker", "Kicker", '<w:spacing w:before="240" w:after="60"/>', kicker)
            + para("Title", "Title", '<w:spacing w:before="0" w:after="40" w:line="240" w:lineRule="auto"/>',
                   '<w:b/><w:bCs/><w:color w:val="%s"/><w:sz w:val="56"/><w:szCs w:val="56"/>' % INK, '<w:next w:val="Normal"/>')
            + para("Subtitle", "Subtitle", '<w:spacing w:before="0" w:after="280"/>', '<w:color w:val="%s"/><w:sz w:val="28"/><w:szCs w:val="30"/>' % INK4)
            + para("Heading1", "heading 1", '<w:keepNext/><w:keepLines/><w:spacing w:before="400" w:after="60"/><w:outlineLvl w:val="0"/>',
                   '<w:b/><w:bCs/><w:color w:val="%s"/><w:sz w:val="26"/><w:szCs w:val="28"/>' % INK, '<w:next w:val="Normal"/>')
            + para("Guidance", "Guidance", '<w:keepNext/><w:spacing w:after="120"/>', '<w:color w:val="%s"/><w:sz w:val="19"/><w:szCs w:val="21"/>' % INK3)
            + para("Label", "Label", '<w:spacing w:after="0"/>', '<w:b/><w:bCs/><w:color w:val="%s"/><w:sz w:val="19"/><w:szCs w:val="21"/>' % INK3)
            + para("Box", "Box", '<w:spacing w:after="0"/>', "")
            + para("Check", "Check", '<w:spacing w:after="80"/><w:ind w:left="0"/>', "")
            + para("Closing", "Closing", '<w:spacing w:before="320" w:after="60"/>', '<w:color w:val="%s"/>' % INK2)
            + para("Header", "header", '<w:spacing w:after="0"/>', "")
            + para("Footer", "footer", '<w:spacing w:after="0"/>', '<w:color w:val="%s"/><w:sz w:val="16"/><w:szCs w:val="18"/>' % INK4)
            + '<w:style w:type="character" w:styleId="PlaceholderText"><w:name w:val="Placeholder Text"/><w:uiPriority w:val="99"/>'
              '<w:rPr><w:color w:val="%s"/></w:rPr></w:style>' % INK4
            + '<w:style w:type="character" w:styleId="Hyperlink"><w:name w:val="Hyperlink"/><w:uiPriority w:val="99"/>'
              '<w:rPr><w:color w:val="%s"/><w:u w:val="single"/></w:rPr></w:style>' % GOLD_DEEP
            + '<w:style w:type="character" w:styleId="Number"><w:name w:val="Number"/><w:rPr><w:b/><w:bCs/><w:color w:val="%s"/></w:rPr></w:style>' % GOLD_DEEP
            + '<w:style w:type="table" w:default="1" w:styleId="TableNormal"><w:name w:val="Normal Table"/><w:uiPriority w:val="99"/><w:semiHidden/>'
              '<w:tblPr><w:tblInd w:w="0" w:type="dxa"/><w:tblCellMar><w:top w:w="0" w:type="dxa"/><w:left w:w="108" w:type="dxa"/>'
              '<w:bottom w:w="0" w:type="dxa"/><w:right w:w="108" w:type="dxa"/></w:tblCellMar></w:tblPr></w:style>'
            + "</w:styles>")


def docx(g, lang, logo_png, logo_size, path):
    ar = lang == "ar"
    d = Doc(ar)
    t, els = g["doc"], g["elements"]["items"]
    ph = '<w:rStyle w:val="PlaceholderText"/>'
    body = [d.p(d.runs(t["kicker"]), "Kicker"), d.p(d.runs(t["title"]), "Title"), d.p(d.runs(t["subtitle"], ph), "Subtitle"),
            d.p(d.runs(t["intro"]), "Guidance")]
    rows = [[(d.p(d.runs(label), "Label"), PANEL), (d.p(d.runs(hint, ph) if hint else "", "Box"), None)] for label, hint in t["fields"]]
    body.append(d.table([2700, TEXT_W - 2700], rows, [(s, RULE) for s in ("top", "left", "bottom", "right", "insideH", "insideV")]))
    box = [(s, RULE_STRONG) for s in ("top", "left", "bottom", "right")]
    for i, it in enumerate(els, 1):
        body.append(d.p(d.run("%02d" % i, '<w:rStyle w:val="Number"/>') + d.run("   ") + d.runs(it["h"]), "Heading1"))
        body.append(d.p(d.runs(it["what"]), "Guidance", keep=True))
        body.append(d.table([TEXT_W], [[(d.p(d.runs(t["write_here"], ph), "Box"), None)]], box, height=1300))
    body.append(d.p(d.runs(t["checklist_title"]), "Heading1"))
    for it in els:
        body.append(d.p(d.checkbox() + d.run("  ") + d.runs(it["check"]), "Check"))
    body.append(d.p(d.runs(t["send"]), "Closing"))
    sect = ('<w:sectPr><w:headerReference w:type="default" r:id="rIdHeader"/><w:footerReference w:type="default" r:id="rIdFooter"/>'
            '<w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="1440" w:right="1304" w:bottom="1304" w:left="1304" w:header="600" w:footer="560" w:gutter="0"/>'
            '%s</w:sectPr>' % ("<w:bidi/>" if ar else ""))
    document = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:document %s><w:body>%s%s</w:body></w:document>' % (W_NS, "".join(body), sect)
    cx = int(4.6 * 360000)
    cy = int(cx * logo_size[1] / logo_size[0])
    drawing = ('<w:r><w:drawing><wp:inline distT="0" distB="0" distL="0" distR="0"><wp:extent cx="%d" cy="%d"/><wp:docPr id="1" name="Horus"/>'
               '<a:graphic><a:graphicData uri="http://schemas.openxmlformats.org/drawingml/2006/picture"><pic:pic><pic:nvPicPr>'
               '<pic:cNvPr id="0" name="horus.png" descr="Horus"/><pic:cNvPicPr/></pic:nvPicPr><pic:blipFill><a:blip r:embed="rIdLogo"/>'
               '<a:stretch><a:fillRect/></a:stretch></pic:blipFill><pic:spPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="%d" cy="%d"/></a:xfrm>'
               '<a:prstGeom prst="rect"><a:avLst/></a:prstGeom></pic:spPr></pic:pic></a:graphicData></a:graphic></wp:inline></w:drawing></w:r>'
               % (cx, cy, cx, cy))
    header = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:hdr %s>%s</w:hdr>' % (W_NS, d.p(drawing, "Header"))
    page = '<w:fldSimple w:instr=" PAGE "><w:r><w:t>1</w:t></w:r></w:fldSimple>'
    footer = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:ftr %s>%s</w:ftr>' % (W_NS, d.p(d.runs(t["footer"]) + d.run("     ") + page, "Footer"))
    settings = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<w:settings %s><w:defaultTabStop w:val="720"/>'
                '<w:characterSpacingControl w:val="doNotCompress"/><w:compat><w:compatSetting w:name="compatibilityMode" '
                'w:uri="http://schemas.microsoft.com/office/word" w:val="15"/></w:compat><w:themeFontLang w:val="en-GB" w:bidi="ar-EG"/></w:settings>' % W_NS)
    types = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
             '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
             '<Default Extension="xml" ContentType="application/xml"/><Default Extension="png" ContentType="image/png"/>'
             '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
             '<Override PartName="/word/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.styles+xml"/>'
             '<Override PartName="/word/settings.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.settings+xml"/>'
             '<Override PartName="/word/header1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.header+xml"/>'
             '<Override PartName="/word/footer1.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.footer+xml"/>'
             '<Override PartName="/docProps/core.xml" ContentType="application/vnd.openxmlformats-package.core-properties+xml"/>'
             '<Override PartName="/docProps/app.xml" ContentType="application/vnd.openxmlformats-officedocument.extended-properties+xml"/></Types>')
    rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
            '<Relationship Id="rId1" Type="%s/officeDocument" Target="word/document.xml"/>'
            '<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/package/2006/relationships/metadata/core-properties" Target="docProps/core.xml"/>'
            '<Relationship Id="rId3" Type="%s/extended-properties" Target="docProps/app.xml"/></Relationships>' % (REL, REL))
    doc_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdStyles" Type="%s/styles" Target="styles.xml"/><Relationship Id="rIdSettings" Type="%s/settings" Target="settings.xml"/>'
                '<Relationship Id="rIdHeader" Type="%s/header" Target="header1.xml"/><Relationship Id="rIdFooter" Type="%s/footer" Target="footer1.xml"/>'
                '</Relationships>' % (REL, REL, REL, REL))
    hdr_rels = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rIdLogo" Type="%s/image" Target="media/horus.png"/></Relationships>' % REL)
    core = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<cp:coreProperties xmlns:cp="http://schemas.openxmlformats.org/package/2006/metadata/core-properties" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">'
            '<dc:title>%s</dc:title><dc:creator>Horus</dc:creator><dc:language>%s</dc:language>'
            '<dcterms:created xsi:type="dcterms:W3CDTF">2026-12-01T00:00:00Z</dcterms:created></cp:coreProperties>' % (esc(plain(t["kicker"])), lang))
    app = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n<Properties xmlns="http://schemas.openxmlformats.org/officeDocument/2006/extended-properties">'
           '<Application>Horus</Application></Properties>')
    parts = [("[Content_Types].xml", types), ("_rels/.rels", rels), ("docProps/core.xml", core), ("docProps/app.xml", app),
             ("word/document.xml", document), ("word/styles.xml", styles(ar)), ("word/settings.xml", settings),
             ("word/header1.xml", header), ("word/footer1.xml", footer), ("word/_rels/document.xml.rels", doc_rels),
             ("word/_rels/header1.xml.rels", hdr_rels)]
    for name, xml in parts:
        minidom.parseString(xml.encode("utf-8"))  # every part must be well-formed XML
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, xml in parts:
            z.writestr(zipfile.ZipInfo(name, STAMP), xml.encode("utf-8"), zipfile.ZIP_DEFLATED)
        z.writestr(zipfile.ZipInfo("word/media/horus.png", STAMP), logo_png, zipfile.ZIP_STORED)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None


# ---------------------------------------------------------------- PDF (HTML printed by Chrome)
def css_string(s):
    return '"%s"' % plain(s).replace("\\", "\\\\").replace('"', '\\"')


def pdf_html(g, lang):
    ar = lang == "ar"
    t, els = g["doc"], g["elements"]["items"]
    fonts = (BRAND / "fonts" / "fonts.css").read_text(encoding="utf-8")
    fonts = re.sub(r"url\((['\"]?)([^)'\"]+\.woff2)\1\)", lambda m: "url('%s')" % (BRAND / "fonts" / Path(m.group(2)).name).as_uri(), fonts)
    lockup = BRAND / "assets" / ("horus-lockup-bilingual-on-light-rtl.svg" if ar else "horus-lockup-bilingual-on-light.svg")
    foot_side, page_side = ("right", "left") if ar else ("left", "right")
    text_font = '"IBM Plex Sans Arabic", "Archivo", sans-serif' if ar else '"Archivo", sans-serif'
    title_font = '"Alexandria", "Archivo", sans-serif' if ar else '"Archivo", sans-serif'
    label_font = text_font if ar else '"IBM Plex Mono", monospace'
    counter = ('counter(page) " من " counter(pages);font:400 7.5pt/1.4 ' + text_font if ar else
               'counter(page) " / " counter(pages);font:500 7.5pt/1.4 "IBM Plex Mono",monospace')
    fields = "".join('<tr><th>%s</th><td>%s</td></tr>' % (label, '<span class="hint">%s</span>' % hint if hint else "") for label, hint in t["fields"])
    sections = "".join('<section class="el"><h2><span class="n">%02d</span><span>%s</span></h2><p class="what">%s</p>'
                       '<div class="box"><span>%s</span></div></section>' % (i, it["h"], it["what"], t["write_here"]) for i, it in enumerate(els, 1))
    checks = "".join('<li><i></i><span>%s</span></li>' % it["check"] for it in els)
    send = re.sub(r"([A-Za-z0-9@.]+\.ai)", r'<bdi dir="ltr">\1</bdi>', t["send"]) if ar else t["send"]
    return """<!doctype html>
<html lang="%(lang)s" dir="%(dir)s"><head><meta charset="utf-8"><title>%(doc_title)s</title>
<style>
%(fonts)s
@page{size:A4;margin:17mm 17mm 19mm;
  @bottom-%(foot_side)s{content:%(footer)s;font:400 7.5pt/1.4 %(text_font)s;color:#8B919B;vertical-align:top;padding-top:5mm}
  @bottom-%(page_side)s{content:%(counter)s;color:#8B919B;vertical-align:top;padding-top:5mm}}
*{box-sizing:border-box}
html{font:400 10pt/1.55 %(text_font)s;color:#2A2E35;-webkit-print-color-adjust:exact;print-color-adjust:exact}
html[lang=ar]{font-size:10.5pt;line-height:1.75}
body{margin:0}
:lang(ar){letter-spacing:0!important;text-transform:none!important}
bdi{unicode-bidi:isolate}
.lock{height:11mm;display:block;margin-bottom:13mm}
.kicker{font:500 8pt/1.4 %(label_font)s;letter-spacing:.16em;text-transform:uppercase;color:#8A6A1F;margin:0 0 3mm}
html[lang=ar] .kicker{font-size:10pt;font-weight:600}
h1{font:600 30pt/1.1 %(title_font)s;color:#08090B;margin:0 0 3mm}
html[lang=ar] h1{font-size:27pt;line-height:1.35}
.sub{border-bottom:1px solid #B9BDC4;padding-bottom:2.5mm;color:#8B919B;font-size:13pt;margin-bottom:7mm}
.intro{color:#5B616C;margin:0 0 6mm;max-width:150mm}
table{width:100%%;border-collapse:collapse;margin-bottom:4mm}
th,td{border:1px solid #DADCE0;padding:2.6mm 3mm;text-align:start;vertical-align:top;height:11mm}
th{width:46mm;background:#F5F4F0;font-weight:600;color:#5B616C;font-size:9pt}
html[lang=ar] th{font-size:9.5pt}
.hint{color:#8B919B;font-size:9pt}
.el{break-inside:avoid;padding-top:6.5mm}
h2{display:flex;gap:4mm;align-items:baseline;font:600 12.5pt/1.3 %(title_font)s;color:#08090B;margin:0 0 1.5mm}
html[lang=ar] h2{font-size:12pt;line-height:1.5}
.n{font:600 9.5pt/1 "IBM Plex Mono",monospace;color:#8A6A1F;flex:none}
.what{margin:0 0 2.5mm;color:#5B616C;font-size:9pt;line-height:1.5}
html[lang=ar] .what{font-size:9.5pt;line-height:1.7}
.box{border:1px solid #B9BDC4;height:30mm;padding:2.5mm 3mm;color:#B9BDC4;font-size:8.5pt}
.checklist{break-inside:avoid;padding-top:9mm}
.checklist h2{font-size:15pt;margin-bottom:5mm}
.checklist ul{list-style:none;margin:0;padding:0}
.checklist li{display:flex;gap:4mm;align-items:baseline;padding:2.4mm 0;border-top:1px solid #DADCE0}
.checklist li:last-child{border-bottom:1px solid #DADCE0}
.checklist i{flex:none;width:3.6mm;height:3.6mm;border:1.2px solid #8A6A1F;position:relative;top:.5mm}
.send{margin:9mm 0 1.5mm;font-weight:600;color:#08090B}
</style></head><body>
<img class="lock" src="%(lockup)s" alt="Horus">
<p class="kicker">%(kicker)s</p>
<h1>%(h1)s</h1>
<div class="sub">%(subtitle)s</div>
<p class="intro">%(intro)s</p>
<table>%(fields)s</table>
%(sections)s
<section class="checklist"><h2>%(checklist_title)s</h2><ul>%(checks)s</ul></section>
<p class="send">%(send)s</p>
</body></html>
""" % dict(lang=lang, dir="rtl" if ar else "ltr", doc_title=esc(plain(t["kicker"])), h1=t["title"], counter=counter, fonts=fonts, foot_side=foot_side, page_side=page_side,
           footer=css_string(t["footer"]), text_font=text_font, title_font=title_font, label_font=label_font, lockup=lockup.as_uri(),
           kicker=t["kicker"], subtitle=t["subtitle"], intro=t["intro"], fields=fields, sections=sections, checklist_title=t["checklist_title"],
           checks=checks, send=send)


def chrome(*args):
    subprocess.run([CHROME, "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run"] + list(args),
                   check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=120)


def logo(svg, tmp):
    vb = re.search(r'viewBox="([\d.\s-]+)"', svg.read_text()).group(1).split()
    w, h = 1200, round(1200 * float(vb[3]) / float(vb[2]))
    page = tmp / ("logo-%s.html" % svg.stem)
    page.write_text('<!doctype html><html><head><style>html,body{margin:0;background:transparent}img{display:block;width:%dpx;height:%dpx}</style>'
                    '</head><body><img src="%s"></body></html>' % (w, h, svg.as_uri()))
    png = tmp / (svg.stem + ".png")
    chrome("--default-background-color=00000000", "--force-device-scale-factor=1", "--window-size=%d,%d" % (w, h),
           "--screenshot=%s" % png, page.as_uri())
    return png.read_bytes(), (w, h)


def main():
    if not Path(CHROME).exists():
        sys.exit("Google Chrome is needed: " + CHROME)
    OUT.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        for lang in ("ar", "en"):
            g = load("guide_" + lang).GUIDE
            name = g["doc"]["filename"]
            svg = BRAND / "assets" / ("horus-lockup-bilingual-on-light-rtl.svg" if lang == "ar" else "horus-lockup-bilingual-on-light.svg")
            png, size = logo(svg, tmp)
            docx(g, lang, png, size, OUT / (name + ".docx"))
            page = tmp / (name + ".html")
            page.write_text(pdf_html(g, lang), encoding="utf-8")
            chrome("--no-pdf-header-footer", "--virtual-time-budget=5000", "--print-to-pdf=%s" % (OUT / (name + ".pdf")), page.as_uri())
            for ext in ("docx", "pdf"):
                f = OUT / ("%s.%s" % (name, ext))
                print("%-44s %6.1f KB" % (f.name, f.stat().st_size / 1024))


if __name__ == "__main__":
    main()
