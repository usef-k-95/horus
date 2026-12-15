"""From a validated spec to one self-contained HTML page.

The page carries its own fonts, marks, styles and scripts: it is the print source for the PDF, the
page the meeting bot presents (`deck.html`), and the page the checks measure.

Charts are drawn by `horus_render.charts` (imported lazily). A chart needs the size of the box it
fills, and that size is decided by the browser's layout, not guessed here: the first build leaves
an empty slot per chart, the measurement reports each slot's size, and the second build draws the
charts at exactly that size.
"""

from __future__ import annotations

import base64
import html as _html
import json
import mimetypes
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup, escape

from . import __version__, brand, i18n, richtext
from .spec import DeckSpec, DocSpec, NoteSpec, STRUCTURAL_TYPES

TEMPLATES = Path(__file__).resolve().parent / "templates"

# Documents and notes: one text column of 160 mm (the brand manual's A4 page), drawn at its true
# width with the exhibits module's print scale, so a chart label prints at about 9 pt.
DOC_CHART_WIDTH = 604
DOC_CHART_HEIGHT = 300
NOTE_CHART_HEIGHT = 262
DOC_CHART_SCALE = 0.8
_BLANK_CELLS = {"", "—", "–", "-", "…", "n/a", "N/A", "لا ينطبق", "غير متاح"}   # placeholders do not make a column textual
ANNEX_KEYS = {"ar": "أ ب ج د هـ و ز ح ط ي".split(), "en": list("ABCDEFGHIJ")}
_TOP_P = re.compile(r"<(/?)(p|li|blockquote|table|figure)\b([^>]*)>", re.I)


@dataclass
class BuildResult:
    html: str
    slots: list[str] = field(default_factory=list)          # chart slots waiting for a size
    problems: list[dict] = field(default_factory=list)      # faults found while building (missing image, bad chart spec)
    notes: dict[str, str] = field(default_factory=dict)     # deck: speaker notes by slide number
    outline: list[dict] = field(default_factory=list)       # deck: number, type, section and title of every slide
    pages: int = 0                                          # deck: number of slides


_SVG_TEXT = re.compile(r">([^<>]*…[^<>]*)<")


def cut_labels(svg: str, ex: dict) -> list[str]:
    """Labels a chart had to cut with an ellipsis to fit its box: text drawn with "…" that the exhibit itself does not
    contain. Read from the finished SVG, so labels shortened only while a chart tries layouts are not reported."""
    if "…" in json.dumps(ex, ensure_ascii=False):
        return []   # the author wrote an ellipsis somewhere; drawn ones cannot be told apart
    found: list[str] = []
    for raw in _SVG_TEXT.findall(svg):
        text = _html.unescape(raw).strip()
        if text and text not in found:
            found.append(text)
    return found


def _charts():
    """The exhibits module, or None while it is missing or broken."""
    try:
        from . import charts  # noqa: WPS433 (lazy on purpose)

        if not (hasattr(charts, "render_chart") and hasattr(charts, "validate") and hasattr(charts, "TYPES")):
            return None
        return charts
    except Exception:
        return None


def chart_types() -> tuple[str, ...]:
    mod = _charts()
    return tuple(mod.TYPES) if mod else ()


class Builder:
    def __init__(self, spec, *, base_dir: Path | None = None, sizes: dict[str, tuple[int, int]] | None = None):
        self.spec = spec
        self.lang = spec.lang
        self.dir = "rtl" if spec.lang == "ar" else "ltr"
        self.theme = spec.theme
        self.numerals = spec.numerals
        self.base_dir = Path(base_dir) if base_dir else Path.cwd()
        self.sizes = sizes or {}
        self.slots: list[str] = []
        self.problems: list[dict] = []
        self._where = ""           # set while a slide or block is being built, for problem messages
        self._page = None
        self._exhibit_no = 0
        self._table_no = 0
        self._para_no = 0
        self.env = self._environment()

    # ---- environment ------------------------------------------------------------------------

    def _environment(self) -> Environment:
        env = Environment(
            loader=FileSystemLoader(str(TEMPLATES)),
            autoescape=True,
            trim_blocks=True,
            lstrip_blocks=True,
            undefined=StrictUndefined,
        )
        env.filters["t"] = self.t
        env.filters["plain"] = lambda v: Markup(richtext.plain(v, self.lang, self.numerals))
        env.filters["md"] = self.md
        env.filters["num"] = self.num
        env.filters["two"] = lambda n: self.num(i18n.two_digits(int(n)))
        env.globals.update(
            L=self.L,
            lang=self.lang,
            dir=self.dir,
            theme=self.theme,
            numerals=self.numerals,
            exhibit=self.exhibit,
            harvey=self.harvey,
            asset=brand.svg_data_uri,
            svg=lambda name: Markup(brand.svg_text(name)),
            lockup=lambda theme=None, bilingual=False: brand.svg_data_uri(brand.lockup(self.lang, theme or self.theme, bilingual=bilingual)),
            version=__version__,
        )
        return env

    def t(self, value) -> Markup:
        return richtext.inline(value, self.lang, self.numerals)

    def md(self, value, shift: int = 0) -> Markup:
        return richtext.markdown(value, self.lang, self.numerals, heading_shift=shift)

    def num(self, value) -> Markup:
        """A number the engine prints itself (page, step, exhibit number)."""
        text = str(value)
        if self.numerals == "arab":
            text = i18n.to_arabic_digits(text)
        return Markup(escape(text))

    def L(self, key: str) -> str:
        return i18n.label(self.lang, key)

    def problem(self, kind: str, message: str, *, level: str = "error") -> None:
        self.problems.append({"level": level, "kind": kind, "page": self._page, "where": self._where, "message": message})

    # ---- exhibits ---------------------------------------------------------------------------

    def harvey(self, rating: int) -> Markup:
        """A Harvey ball: 0 (empty) to 4 (full), drawn in the current text colour."""
        rating = max(0, min(4, int(rating)))
        ring = '<circle cx="18" cy="18" r="15" fill="none" stroke="currentColor" stroke-width="2"/>'
        if rating == 0:
            fill = ""
        elif rating == 4:
            fill = '<circle cx="18" cy="18" r="15" fill="currentColor"/>'
        else:
            end = {1: (33, 18), 2: (18, 33), 3: (3, 18)}[rating]
            large = 1 if rating == 3 else 0
            fill = f'<path d="M18 18 L18 3 A15 15 0 {large} 1 {end[0]} {end[1]} Z" fill="currentColor"/>'
        return Markup(f'<svg class="harvey" viewBox="0 0 36 36" width="36" height="36" role="img" aria-label="{rating}/4">{fill}{ring}</svg>')

    def exhibit(self, ex: dict, slot: str, *, mode: str = "slide") -> Markup:
        """The body of one exhibit: a chart slot or drawn chart, a table, or an image."""
        kind = str(ex.get("type") or "").strip()
        if kind == "table":
            return self._table(ex)
        if kind == "image":
            return self._image(ex)
        return self._chart(ex, slot, mode)

    def _chart(self, ex: dict, slot: str, mode: str) -> Markup:
        charts = _charts()
        if charts is None:
            self.problem("exhibit", "the exhibits module (horus_render.charts) is not available, so the chart could not be drawn")
            return Markup(f'<div class="chart-slot missing" data-slot="{escape(slot)}"><span>{escape(self.L("exhibit_unavailable"))}</span></div>')
        kind = str(ex.get("type") or "").lower()
        kind = getattr(charts, "ALIASES", {}).get(kind, kind)
        if kind not in charts.TYPES:
            self.problem("exhibit", f"unknown exhibit type '{kind}'. Types: table, image, {', '.join(charts.TYPES)}")
            return Markup(f'<div class="chart-slot missing" data-slot="{escape(slot)}"><span>{escape(self.L("exhibit_unavailable"))}</span></div>')
        try:
            faults = list(charts.validate(ex))
        except Exception as exc:  # a validator must not take the render down
            faults = [f"the exhibit could not be validated ({exc})"]
        if faults:
            for fault in faults:
                self.problem("exhibit", str(fault))
            return Markup(f'<div class="chart-slot missing" data-slot="{escape(slot)}"><span>{escape(self.L("exhibit_unavailable"))}</span></div>')
        scale = None
        if mode in ("doc", "note"):
            width = DOC_CHART_WIDTH
            height = int(ex.get("height") or (DOC_CHART_HEIGHT if mode == "doc" else NOTE_CHART_HEIGHT))
            scale = DOC_CHART_SCALE
        else:
            size = self.sizes.get(slot)
            if size is None:
                self.slots.append(slot)
                return Markup(f'<div class="chart-slot" data-slot="{escape(slot)}"></div>')
            width, height = size
        theme = self._exhibit_theme
        try:
            extra = {"scale": scale} if scale else {}
            svg = charts.render_chart(ex, width=width, height=height, theme=theme, lang=self.lang, numerals=self.numerals, header=False, **extra)
        except Exception as exc:
            self.problem("exhibit", f"the chart could not be drawn ({type(exc).__name__}: {exc})")
            return Markup(f'<div class="chart-slot missing" data-slot="{escape(slot)}"><span>{escape(self.L("exhibit_unavailable"))}</span></div>')
        cut = cut_labels(str(svg), ex)
        if cut:
            shown = "; ".join(f"«{t}»" for t in cut[:3]) + ("; …" if len(cut) > 3 else "")
            self.problem("exhibit", f"{len(cut)} chart label(s) cut to fit the box: {shown}. Shorten the label or give the exhibit more room",
                         level="warning")
        cls = "chart-slot filled" if mode == "slide" else "chart-flow"
        return Markup(f'<div class="{cls}" data-slot="{escape(slot)}" data-w="{width}" data-h="{height}">{svg}</div>')

    def _table(self, ex: dict) -> Markup:
        columns = ex.get("columns") or []
        rows = ex.get("rows") or []
        if not columns or not rows:
            self.problem("exhibit", "a table exhibit needs `columns` and `rows`")
            return Markup("")
        norm_rows = []
        for i, row in enumerate(rows, 1):
            cells = row.get("cells") if isinstance(row, dict) else row
            if isinstance(row, dict) and "label" in row:
                cells = [row["label"], *(row.get("cells") or [])]
            if not isinstance(cells, (list, tuple)) or len(cells) != len(columns):
                self.problem("exhibit", f"table row {i} has {len(cells) if isinstance(cells, (list, tuple)) else 0} cells for {len(columns)} columns")
                continue
            norm_rows.append([self._cell(c) for c in cells])
        aligns = list(ex.get("align") or [])
        numeric = []
        for ci in range(len(columns)):
            values = [r[ci]["text"] for r in norm_rows if r[ci]["text"].strip() not in _BLANK_CELLS]
            is_num = ci > 0 and bool(values) and all(re.fullmatch(r"[+\-−±~≈<>]?\s?[\d.,٠-٩٫٬]+\s?[%٪×]?(\s?[–\-]\s?[\d.,]+\s?[%٪]?)?", v.strip()) for v in values)
            numeric.append(is_num)
        template = self.env.get_template("exhibits.html.j2")
        return Markup(template.module.table(
            columns=[self._cell(c) for c in columns], rows=norm_rows, aligns=aligns, numeric=numeric,
            highlight_row=ex.get("highlight_row"), highlight_col=ex.get("highlight_col"),
            total_row=bool(ex.get("total_row")), density=ex.get("density") or ("compact" if len(norm_rows) > 9 else "regular"),
        ))

    @staticmethod
    def _cell(value) -> dict:
        if isinstance(value, dict):
            return {"text": "" if value.get("text") is None else str(value.get("text")), "rating": value.get("rating"), "tone": value.get("tone"), "strong": bool(value.get("strong"))}
        return {"text": "" if value is None else str(value), "rating": None, "tone": None, "strong": False}

    def _image(self, ex: dict) -> Markup:
        raw = ex.get("path")
        if not raw:
            self.problem("image", "an image exhibit needs `path`")
            return Markup("")
        path = Path(str(raw))
        if not path.is_absolute():
            path = self.base_dir / path
        if not path.is_file():
            self.problem("image", f"the image file does not exist: {raw}")
            return Markup(f'<div class="chart-slot missing"><span>{escape(self.L("exhibit_unavailable"))}</span></div>')
        mime = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        if not mime.startswith("image/"):
            self.problem("image", f"not an image file: {raw}")
            return Markup("")
        uri = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        template = self.env.get_template("exhibits.html.j2")
        return Markup(template.module.image(uri=uri, alt=ex.get("alt") or ex.get("title") or "", frame=ex.get("frame"), callouts=ex.get("callouts") or []))

    # ---- the cover dial ----------------------------------------------------------------------

    def dial(self, *, mark: bool = True, width: int = 1173, height: int = 1080, radius: float = 432, centre_x: float = 757, centre_y: float = 536, cross: bool = True) -> Markup:
        """The instrument dial of a cover, drawn as the brand manual draws it (section 03, the seal).

        A hairline ring of radius R with a tick every 3 degrees (gold and long every 30 degrees,
        short and grey between), dashed construction circles at 0.611 R and 0.407 R, dotted guides
        at the top of the brow bar and at the baseline of the mark running from the ring to the far
        edge, and the kit's own mark with the pupil on the centre. Drawn at page size with hairline
        strokes (the kit's small seal would print far too heavy at this scale). Arabic layouts put
        the dial on the other side, so the box is mirrored; the mark itself is never mirrored.
        """
        import math

        rtl = self.dir == "rtl"
        cx = width - centre_x if rtl else centre_x
        cy = centre_y
        parts = [f'<svg class="dial-svg" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" aria-hidden="true">']
        if cross:
            parts.append(f'<line x1="{cx:.1f}" y1="0" x2="{cx:.1f}" y2="{height}" class="d-cross"/>')
            parts.append(f'<line x1="0" y1="{cy:.1f}" x2="{width}" y2="{cy:.1f}" class="d-cross"/>')
        unit = radius * 1.3093 / 114          # one unit of the mark's drawing (114 by 96 units)
        mark_w, mark_h = 114 * unit, 96 * unit
        mark_x, mark_y = cx - mark_w / 2, cy - 43 * unit   # the pupil sits 43 units below the top of the drawing
        if mark:
            x_from, x_to = (cx + radius, 0) if rtl else (cx - radius, width)
            for y in (cy - 40 * unit, cy + 50 * unit):   # top of the brow bar, baseline of the strokes
                parts.append(f'<line x1="{x_from:.1f}" y1="{y:.1f}" x2="{x_to:.1f}" y2="{y:.1f}" class="d-guide"/>')
        for r in (radius * 0.611, radius * 0.407):
            parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r:.1f}" class="d-con"/>')
        parts.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{radius:.1f}" class="d-ring"/>')
        major, minor = [], []
        for k in range(120):
            angle = math.radians(k * 3)
            if k % 10 == 0:
                r1, r2, bucket = radius, radius * (408 / 432), major
            else:
                r1, r2, bucket = radius * (427 / 432), radius * (417 / 432), minor
            sx, sy = math.sin(angle), math.cos(angle)
            bucket.append(f"M{cx + r1 * sx:.1f} {cy - r1 * sy:.1f}L{cx + r2 * sx:.1f} {cy - r2 * sy:.1f}")
        parts.append(f'<path class="d-minor" d="{"".join(minor)}"/>')
        parts.append(f'<path class="d-major" d="{"".join(major)}"/>')
        if mark:
            body = re.search(r"<svg[^>]*>(.*)</svg>", brand.svg_text("horus-mark.svg"), re.S).group(1)
            parts.append(f'<svg x="{mark_x:.1f}" y="{mark_y:.1f}" width="{mark_w:.1f}" height="{mark_h:.1f}" viewBox="3 19 114 96" class="d-mark">{body}</svg>')
        parts.append("</svg>")
        return Markup("".join(parts))

    # ---- shared context ---------------------------------------------------------------------

    def _meta(self) -> dict[str, Any]:
        m = self.spec.meta
        return {
            "title": m.title,
            "subtitle": m.subtitle,
            "kicker": m.kicker,
            "client": m.client,
            "place": m.place,
            "date": i18n.format_date(m.date, self.lang),
            "year": _year(m.date),
            "classification": i18n.classification_label(self.lang, m.classification),
            "status_key": m.status,
            "status": i18n.status_label(self.lang, m.status),
            "reference": m.reference,
            "version": m.version,
            "short_title": m.short_title or m.title,
            "to": m.to,
            "sender": m.sender,
            "illustrative": m.illustrative,
        }

    def _styles(self, *names: str) -> Markup:
        css = "\n".join((TEMPLATES / "css" / name).read_text(encoding="utf-8") for name in names)
        return Markup(css)

    def _script(self, name: str) -> Markup:
        return Markup((TEMPLATES / "js" / name).read_text(encoding="utf-8"))

    def _shell(self) -> dict[str, Any]:
        return {
            "meta": self._meta(),
            "fonts_css": Markup(brand.fonts_css_inline()),
            "tokens_css": Markup(brand.tokens_css()),
            "measure_js": self._script("measure.js"),
            "brand_families": list(brand.BRAND_FAMILIES),
        }

    # ---- deck -------------------------------------------------------------------------------

    def deck(self) -> BuildResult:
        spec: DeckSpec = self.spec
        views = self._deck_views(spec)
        template = self.env.get_template("deck.html.j2")
        self._exhibit_theme = self.theme
        html = template.render(
            **self._shell(),
            css=self._styles("base.css", "components.css", "deck.css"),
            present_js=self._script("present.js"),
            slides=views,
            builder=self,
        )
        notes = {str(v["n"]): richtext.strip_markup(v["s"].notes or "") for v in views}
        outline = [
            {
                "n": v["n"], "type": v["type"], "section": v["section"], "title": richtext.strip_markup(v["title"] or ""),
                "backup": bool(getattr(v["s"], "backup", False)),
                "evidence": list(getattr(v["s"], "evidence", None) or []),     # for traceability and `deliverables.evidence_used`
                "draws_on": list(getattr(v["s"], "draws_on", None) or []),
            }
            for v in views
        ]
        return BuildResult(html=html, slots=list(self.slots), problems=list(self.problems), notes=notes, outline=outline, pages=len(views))

    def enter(self, view: dict) -> str:
        """Called by the template as each slide starts, so problems name the slide they belong to."""
        self._page = view["n"]
        self._where = f"slide {view['n']} ({view['type']})"
        self._exhibit_theme = view["theme"]
        return ""

    def _deck_views(self, spec: DeckSpec) -> list[dict]:
        # sections: a numbered run of body slides under one eyebrow
        section_names: list[str] = []
        current: str | None = None
        assigned: list[tuple[str | None, int | None]] = []
        for slide in spec.slides:
            if slide.type == "section":
                current = slide.title
                section_names.append(current)
                assigned.append((current, len(section_names)))
                continue
            if slide.type in STRUCTURAL_TYPES:
                assigned.append((None, None))
                continue
            name = getattr(slide, "section", None)
            backup = getattr(slide, "backup", False) or slide.type in ("appendix", "sources")
            if backup:
                assigned.append((name or self.L("appendix"), None))
                continue
            if name and name != current:
                current = name
                section_names.append(current)
            assigned.append((current, len(section_names) if current else None))
        total_sections = len(section_names)
        views: list[dict] = []
        for index, slide in enumerate(spec.slides, 1):
            name, number = assigned[index - 1]
            dark = slide.type in STRUCTURAL_TYPES
            backup = getattr(slide, "backup", False) or slide.type in ("appendix", "sources")
            tracker = []
            if number and not dark:
                tracker = ["done" if i < number else "on" if i == number else "" for i in range(1, total_sections + 1)]
            tag = getattr(slide, "tag", None)
            if not tag and spec.meta.illustrative and not dark:
                tag = self.L("illustrative")
            title = getattr(slide, "title", None)
            if slide.type == "cover":
                title = slide.title or spec.meta.title
            source = getattr(slide, "source", None)
            if slide.type == "exhibit" and not source:
                source = slide.exhibit.get("source")  # one exhibit: its source is the slide's source line
            views.append({
                "n": index,
                "type": slide.type,
                "s": slide,
                "theme": "obsidian" if dark else self.theme,
                "title": title,
                "section": name,
                "section_no": number,
                "backup": backup,
                "tracker": tracker if total_sections > 1 else [],
                "tag": tag,
                "source": source,
                "takeaway": getattr(slide, "takeaway", None),
            })
        return views

    # ---- document and note ------------------------------------------------------------------

    def doc(self) -> BuildResult:
        spec: DocSpec = self.spec
        self._exhibit_theme = "paper" if self.theme == "paper" else "obsidian"
        template = self.env.get_template("doc.html.j2")
        html = template.render(
            **self._shell(),
            css=self._styles("base.css", "components.css", "doc.css"),
            paginate_js=self._script("paginate.js"),
            spec=spec,
            doc_type=i18n.doc_type_label(self.lang, spec.doc_type),
            builder=self,
            callout_label=lambda kind: i18n.callout_label(self.lang, kind),
        )
        return BuildResult(html=html, slots=[], problems=list(self.problems))

    def note(self) -> BuildResult:
        spec: NoteSpec = self.spec
        self._exhibit_theme = "paper" if self.theme == "paper" else "obsidian"
        template = self.env.get_template("note.html.j2")
        html = template.render(
            **self._shell(),
            css=self._styles("base.css", "components.css", "doc.css"),
            paginate_js=self._script("paginate.js"),
            spec=spec,
            doc_type=i18n.doc_type_label(self.lang, "note"),
            builder=self,
            callout_label=lambda kind: i18n.callout_label(self.lang, kind),
        )
        return BuildResult(html=html, slots=[], problems=list(self.problems))

    def at(self, where: str) -> str:
        """Called by document templates to name the place a problem belongs to."""
        self._where = where
        self._page = None
        return ""

    def next_exhibit(self, kind: str = "exhibit") -> int:
        """Exhibits and tables are numbered in two series, as reports number them."""
        if kind == "table":
            self._table_no += 1
            return self._table_no
        self._exhibit_no += 1
        return self._exhibit_no

    def section(self, key) -> str:
        """Kept for the templates' readability; paragraph numbers run on through the whole document."""
        return ""

    def annex_key(self, index: int) -> str:
        keys = ANNEX_KEYS["ar" if self.lang == "ar" else "en"]
        return keys[index - 1] if 0 < index <= len(keys) else str(index)

    def para(self) -> str:
        """The next paragraph number. Numbers run continuously, so a reader can cite 'paragraph 13'."""
        self._para_no += 1
        return str(self.num(self._para_no))

    def prose(self, text, numbered: bool = False) -> Markup:
        """Markdown for a document: every top-level paragraph is its own unit of the page flow and,
        when `numbered`, carries the next paragraph number."""
        html = str(self.md(text))
        if not numbered:
            return Markup(html)
        out, pos, depth = [], 0, 0
        for m in _TOP_P.finditer(html):
            closing, tag = m.group(1), m.group(2).lower()
            if tag == "p" and not closing and depth == 0:
                out.append(html[pos:m.start()])
                out.append(f'<p class="np" data-no="{self.para()}"{m.group(3)}>')
                pos = m.end()
                continue
            if tag != "p":
                depth += -1 if closing else 1
        out.append(html[pos:])
        return Markup("".join(out))


def _year(value) -> str:
    if value is None:
        return ""
    match = re.search(r"(19|20)\d{2}", str(value))
    return match.group(0) if match else ""


def build(spec, *, base_dir: Path | None = None, sizes: dict[str, tuple[int, int]] | None = None) -> BuildResult:
    builder = Builder(spec, base_dir=base_dir, sizes=sizes)
    if isinstance(spec, DeckSpec):
        return builder.deck()
    if isinstance(spec, DocSpec):
        return builder.doc()
    if isinstance(spec, NoteSpec):
        return builder.note()
    raise TypeError(f"not a spec: {type(spec).__name__}")
