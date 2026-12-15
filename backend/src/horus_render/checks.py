"""The checks every render runs, and `horus-render check` runs alone.

Three layers, each reporting problems with the page they belong to:

1. the spec, read without a browser (titles, sources, density, language);
2. the page as Chrome laid it out (overflow, clipping, title lines, type sizes, fonts, images,
   direction), from the measurement script;
3. the PDF as written (page count, page size, the fonts actually embedded, blank pages).

An error blocks the deliverable. A warning is printed and does not block.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from . import brand, richtext
from .spec import DeckSpec, DocSpec, NoteSpec, STRUCTURAL_TYPES, TEXTUAL_TYPES

# Words in the content zone of one slide (title, source line and footer not counted). Above the
# budget the slide is crowded; far above it the slide is a page of prose and is refused.
WORD_BUDGET = {
    "agenda": 90, "executive_summary": 120, "exhibit": 75, "two_exhibits": 60, "stat_tiles": 100,
    "table": 170, "options_matrix": 150, "two_column": 160, "timeline": 130, "roadmap": 110,
    "process": 140, "issue_tree": 120, "stakeholder_map": 170, "cards": 160, "voices": 170,
    "risk_matrix": 150, "decision": 140, "next_steps": 130, "appendix": 280, "sources": 340,
}
DENSITY_REFUSAL = 1.6
BACKUP_ALLOWANCE = 1.3     # backup and appendix slides are reference pages: read, not presented


def word_budget(slide) -> int | None:
    """The word budget of one slide: its type's, a table's when its exhibit is a table, more for backup."""
    budget = WORD_BUDGET.get(slide.type)
    if not budget:
        return None
    exhibits = [getattr(slide, "exhibit", None), *(getattr(slide, "exhibits", None) or [])]
    if any(isinstance(ex, dict) and ex.get("type") == "table" for ex in exhibits):
        budget = max(budget, WORD_BUDGET["table"])
    if getattr(slide, "backup", False):
        budget = int(budget * BACKUP_ALLOWANCE)
    return budget

# Types whose content is evidence and therefore needs a source line.
NEEDS_SOURCE = ("exhibit", "two_exhibits", "stat_tiles", "table", "options_matrix", "stakeholder_map", "voices")
SOURCE_ADVISED = ("risk_matrix",)

PAGE_SIZE = {"deck": (1440.0, 810.0), "doc": (595.3, 841.9), "note": (595.3, 841.9)}
BRAND_PDF_NAMES = tuple(name.replace(" ", "").lower() for name in brand.BRAND_FAMILIES)

# placeholders, in any case, and an open evidence gap written as GAP (capitals only: "the VAT gap" is prose)
_PLACEHOLDER = re.compile(r"(?i:\b(?:TBD|TBC|TODO|XXX+|lorem ipsum)\b|\?\?\?)|\bGAP\b")


def problem(level: str, kind: str, message: str, *, page: int | None = None, where: str = "") -> dict:
    return {"level": level, "kind": kind, "page": page, "where": where, "message": message}


def split(problems: list[dict]) -> tuple[list[dict], list[dict]]:
    errors = [p for p in problems if p.get("level") == "error"]
    warnings = [p for p in problems if p.get("level") != "error"]
    return errors, warnings


def _where(n: int, slide) -> str:
    return f"slide {n} ({slide.type})"


def _strings(value: Any, *, skip: tuple[str, ...] = ()) -> list[str]:
    """Every piece of prose inside a model or a plain structure."""
    out: list[str] = []
    if value is None or isinstance(value, (bool, int, float)):
        return out
    if isinstance(value, str):
        return [value]
    if isinstance(value, dict):
        for key, item in value.items():
            if key in skip:
                continue
            out.extend(_strings(item, skip=skip))
        return out
    if isinstance(value, (list, tuple)):
        for item in value:
            out.extend(_strings(item, skip=skip))
        return out
    if hasattr(value, "model_dump"):
        return _strings(value.model_dump(), skip=skip)
    return out


_NOT_CONTENT = ("type", "title", "section", "tag", "source", "evidence", "draws_on", "backup", "id", "notes", "state", "stance", "style", "layout", "kind")


def slide_words(slide) -> int:
    """Words the reader meets in the content zone, counted from the spec."""
    data = slide.model_dump()
    total = 0
    for key, value in data.items():
        if key in _NOT_CONTENT:
            continue
        if key in ("exhibit", "exhibits"):
            exhibits = value if isinstance(value, list) else [value]
            for ex in exhibits:
                if not isinstance(ex, dict):
                    continue
                total += richtext.word_count(str(ex.get("title") or ""))
                if ex.get("type") == "table":
                    total += sum(richtext.word_count(s) for s in _strings([ex.get("columns"), ex.get("rows")]))
            continue
        total += sum(richtext.word_count(s) for s in _strings(value, skip=_NOT_CONTENT))
    return total


# ---- 1. the spec ------------------------------------------------------------------------------

def static_checks(spec) -> list[dict]:
    if isinstance(spec, DeckSpec):
        return _static_deck(spec)
    if isinstance(spec, DocSpec):
        return _static_doc(spec)
    if isinstance(spec, NoteSpec):
        return _static_note(spec)
    return []


def _language(text: str, lang: str) -> str | None:
    """'missing' when an Arabic page has a title with no Arabic, 'mixed' when an English page is mostly Arabic."""
    if not text:
        return None
    arabic = len(re.findall(r"[\u0600-\u06FF]", text))
    latin = len(re.findall(r"[A-Za-z]", text))
    if lang == "ar" and arabic == 0 and latin > 0:
        return "missing"
    if lang == "en" and arabic > latin:
        return "mixed"
    return None


def _title_checks(title: str | None, lang: str, n: int, where: str) -> list[dict]:
    out: list[dict] = []
    if not title:
        return out
    plain = richtext.strip_markup(title)
    words = richtext.word_count(plain)
    limit = 24 if lang == "en" else 22
    if words < 4:
        out.append(problem("warning", "title", f"the title reads as a label, not a message ('{plain}'). An action title is a full sentence that states the finding.", page=n, where=where))
    if words > limit + 6:
        out.append(problem("error", "title", f"the title has {words} words; it cannot fit two lines. Say the one message in at most {limit} words.", page=n, where=where))
    elif words > limit:
        out.append(problem("warning", "title", f"the title has {words} words; aim for at most {limit} so it fits two lines.", page=n, where=where))
    if plain.rstrip().endswith(":"):
        out.append(problem("warning", "title", "the title ends with a colon: it announces a topic instead of stating the message.", page=n, where=where))
    state = _language(plain, lang)
    if state == "missing":
        out.append(problem("error", "language", "this is an Arabic deliverable but the title has no Arabic. Write the title in Arabic (Latin fragments such as acronyms are fine).", page=n, where=where))
    elif state == "mixed":
        out.append(problem("warning", "language", "this is an English deliverable but the title is mostly Arabic.", page=n, where=where))
    return out


def _exhibit_sources(slide, n: int, where: str) -> list[dict]:
    out: list[dict] = []
    kind = slide.type
    slide_source = getattr(slide, "source", None)
    if kind == "exhibit":
        if not (slide_source or slide.exhibit.get("source")):
            out.append(problem("error", "source", "the exhibit has no source line. Add `source` to the exhibit (or to the slide).", page=n, where=where))
    elif kind == "two_exhibits":
        for i, ex in enumerate(slide.exhibits, 1):
            if not (ex.get("source") or slide_source):
                out.append(problem("error", "source", f"exhibit {i} has no source line. Add `source` to each exhibit.", page=n, where=where))
    elif kind == "stat_tiles":
        missing = [str(i) for i, t in enumerate(slide.tiles, 1) if not t.source]
        if missing and not slide_source:
            out.append(problem("error", "source", f"tile {', '.join(missing)} has no source. Give each figure its `source`, or one `source` for the slide.", page=n, where=where))
    elif kind in NEEDS_SOURCE and not slide_source:
        out.append(problem("error", "source", "this slide shows evidence and has no source line. Add `source` (for analysis of Horus's own, say so: for example 'Horus analysis of ...').", page=n, where=where))
    elif kind in SOURCE_ADVISED and not slide_source:
        out.append(problem("warning", "source", "no source line. Say where the assessment comes from.", page=n, where=where))
    return out


def _static_deck(spec: DeckSpec) -> list[dict]:
    out: list[dict] = []
    body = [(n, s) for n, s in enumerate(spec.slides, 1) if s.type not in STRUCTURAL_TYPES]
    for n, slide in body:
        where = _where(n, slide)
        out.extend(_title_checks(slide.title, spec.lang, n, where))
        out.extend(_exhibit_sources(slide, n, where))
        words = slide_words(slide)
        budget = word_budget(slide)
        if budget and words > budget * DENSITY_REFUSAL:
            out.append(problem("error", "density", f"{words} words in the content zone (budget {budget}). This is a page of prose, not a slide: cut to the message, move detail to an appendix slide or split it.", page=n, where=where))
        elif budget and words > budget:
            out.append(problem("warning", "density", f"{words} words in the content zone (budget {budget}). The slide is crowded.", page=n, where=where))
        for text in _strings(slide.model_dump(exclude={"notes"})):
            if _PLACEHOLDER.search(text):
                out.append(problem("error", "placeholder", f"placeholder or open evidence gap (GAP) left on the slide: '{text[:60]}'.", page=n, where=where))
                break
    # the storyline as a whole
    main = [(n, s) for n, s in body if not getattr(s, "backup", False) and s.type not in ("appendix", "sources")]
    if main:
        textual = [n for n, s in main if s.type in TEXTUAL_TYPES]
        if len(main) >= 6 and len(textual) / len(main) > 0.45:
            # the founder's rule: a deck of text on slides is not a Horus deck, so this refuses the render
            out.append(problem("error", "exhibits", f"{len(textual)} of {len(main)} body slides are text layouts (slides {', '.join(map(str, textual))}). A deck argues with exhibits: turn the evidence into charts, tables and diagrams."))
        run: list[int] = []
        for n, s in main:
            if s.type in TEXTUAL_TYPES:
                run.append(n)
                if len(run) == 3:
                    out.append(problem("warning", "exhibits", f"slides {run[0]} to {run[-1]} are three text layouts in a row. Put an exhibit between them."))
            else:
                run = []
        if len(main) >= 8 and not any(s.type == "executive_summary" for _, s in main[:4]):
            out.append(problem("warning", "storyline", "no executive summary in the first slides. A senior reader must get the answer on one page before the argument."))
    seen: dict[str, int] = {}
    for n, s in body:
        key = " ".join(richtext.strip_markup(s.title or "").split()).casefold()
        if key and key in seen:
            out.append(problem("error", "storyline", f"slide {n} repeats the title of slide {seen[key]}. Each slide makes its own claim.", page=n, where=_where(n, s)))
        seen.setdefault(key, n)
    unnoted = [n for n, s in enumerate(spec.slides, 1) if not (s.notes or "").strip()]
    if unnoted and len(unnoted) < len(spec.slides):
        out.append(problem("warning", "notes", f"no speaker notes on slide {', '.join(map(str, unnoted))}. A deck presented in a meeting is spoken from its notes."))
    if not spec.meta.date:
        out.append(problem("warning", "meta", "`meta.date` is empty: the cover will carry no date."))
    return out


def _doc_texts(spec) -> list[str]:
    return _strings(spec.model_dump(exclude={"meta", "storyline"}))


def _has_block(blocks, kind: str) -> bool:
    return any(b.type == kind or (b.type == "subsection" and _has_block(b.blocks, kind)) for b in blocks)


def _static_doc(spec: DocSpec) -> list[dict]:
    out: list[dict] = []
    if _language(spec.meta.title, spec.lang) == "missing":
        out.append(problem("error", "language", "this is an Arabic document but its title has no Arabic."))
    exhibits = 0

    def walk(blocks, where: str) -> None:
        nonlocal exhibits
        for block in blocks:
            if block.type == "exhibit":
                exhibits += 1
                if not block.exhibit.get("source"):
                    out.append(problem("error", "source", f"an exhibit has no source line ({block.exhibit.get('title') or block.exhibit.get('type')}). Add `source`.", where=where))
                if not block.exhibit.get("title"):
                    out.append(problem("error", "caption", "an exhibit has no title. In a document every exhibit carries a caption that states what it shows.", where=where))
            elif block.type == "subsection":
                walk(block.blocks, where)

    walk(spec.summary.blocks, "the executive summary")
    for i, section in enumerate(spec.sections, 1):
        before = exhibits
        walk(section.blocks, f"section {i} ({section.title})")
        if exhibits == before and not _has_block(section.blocks, "figures"):
            out.append(problem("warning", "exhibits", f"section {i} is prose alone. Show its evidence: an exhibit, a table or a figures strip.", where=f"section {i} ({section.title})"))
    for i, annex in enumerate(spec.annexes, 1):
        walk(annex.blocks, f"annex {i} ({annex.title})")
    if exhibits == 0:
        out.append(problem("error", "exhibits", "the document has no exhibit or table. A paper to this standard shows its evidence: add at least one exhibit in the body."))
    summary_words = sum(richtext.word_count(s) for s in _strings(spec.summary.model_dump()))
    if summary_words > 480:
        out.append(problem("warning", "density", f"the executive summary runs to {summary_words} words; it should stand alone on one page (about 350 words)."))
    for text in _doc_texts(spec):
        if _PLACEHOLDER.search(text):
            out.append(problem("error", "placeholder", f"placeholder or open evidence gap (GAP) left in the document: '{text[:60]}'."))
            break
    if not spec.references:
        out.append(problem("warning", "references", "the document lists no references."))
    return out


def _static_note(spec: NoteSpec) -> list[dict]:
    out: list[dict] = []
    title = richtext.strip_markup(spec.meta.title)
    if richtext.word_count(title) < 5:
        out.append(problem("warning", "title", f"the headline reads as a subject line ('{title}'). State the point in a sentence."))
    if _language(title, spec.lang) == "missing":
        out.append(problem("error", "language", "this is an Arabic note but its headline has no Arabic."))
    if not spec.exhibit.get("source"):
        out.append(problem("error", "source", "the exhibit has no source line. Add `source`."))
    if not any(item.by for item in spec.ask.items):
        out.append(problem("warning", "ask", "nothing asked of the reader carries a date (`by`). Say by when."))
    words = sum(richtext.word_count(s) for s in _strings(spec.model_dump(exclude={"meta", "storyline", "exhibit", "sources"})))
    if words > 1100:
        out.append(problem("warning", "density", f"the note runs to {words} words; a note is one to three pages."))
    for text in _strings(spec.model_dump(exclude={"meta", "storyline"})):
        if _PLACEHOLDER.search(text):
            out.append(problem("error", "placeholder", f"placeholder or open evidence gap (GAP) left in the note: '{text[:60]}'."))
            break
    return out


# ---- 2. the page as laid out ------------------------------------------------------------------

def slot_sizes(measurement: dict) -> dict[str, tuple[int, int]]:
    sizes: dict[str, tuple[int, int]] = {}
    for page in measurement.get("pages", []):
        for slot in page.get("slots", []):
            sizes[slot["slot"]] = (int(slot["w"]), int(slot["h"]))
    return sizes


def measured_checks(spec, measurement: dict) -> list[dict]:
    out: list[dict] = []
    if not measurement.get("ok"):
        out.append(problem("error", "measure", f"the page could not be measured in Chrome ({measurement.get('error', 'no report')})."))
        return out
    kind = spec.kind
    want_dir = "rtl" if spec.lang == "ar" else "ltr"
    slides = list(spec.slides) if isinstance(spec, DeckSpec) else []
    for page in measurement.get("pages", []):
        n = page.get("page") or None
        where = f"slide {n} ({page.get('type')})" if kind == "deck" else ""
        unit = "slide" if kind == "deck" else "page"
        if page.get("dir") != want_dir:
            out.append(problem("error", "direction", f"the {unit} is laid out {page.get('dir')} but the language is {'Arabic (right to left)' if want_dir == 'rtl' else 'English (left to right)'}.", page=n, where=where))
        lines = page.get("title_lines")
        if lines and lines > 2:
            out.append(problem("error", "title", f"the title runs to {lines} lines; two is the limit. Shorten it to the one message.", page=n, where=where))
        for item in page.get("overflow", []):
            by = item.get("by_v") or item.get("by_h")
            axis = "" if item.get("by_v") else " sideways"
            advice = ("Shorten the title or the subtitle: the cover holds about three lines of title and two of subtitle."
                      if item["what"] == "the cover" else f"Cut text, reduce the number of items or split the {unit}.")
            out.append(problem("error", "overflow", f"{item['what']} does not hold its content: it overflows{axis} by {int(by)} px and would be clipped. {advice}", page=n, where=where))
        seen: set[tuple[str, str]] = set()
        for item in page.get("outside", []):
            key = (item["what"], item["text"])
            if key in seen:
                continue
            seen.add(key)
            out.append(problem("error", "clipping", f"text falls outside {item['what']}: '{item['text']}'.", page=n, where=where))
        smalls = page.get("small", [])
        for item in smalls[:4]:
            level = "warning" if item.get("chart") else "error"
            what = "a chart label" if item.get("chart") else "text"
            out.append(problem(level, "type-size", f"{what} is set at {item['size']} px, under the floor of {item['floor']} px: '{item['text']}'.", page=n, where=where))
        if len(smalls) > 4:
            out.append(problem("warning", "type-size", f"{len(smalls) - 4} more pieces of text are under the type floor.", page=n, where=where))
        for item in page.get("collide", []):
            out.append(problem("error", "overlap", f"two labels sit on top of each other: '{item['a']}' and '{item['b']}'. Shorten them or move one.", page=n, where=where))
        for item in page.get("images", []):
            out.append(problem("error", "image", f"an image did not load ({item.get('alt') or item.get('cls') or 'no description'}).", page=n, where=where))
        for slot in page.get("slots", []):
            if slot.get("missing"):
                continue  # already reported by the build with its reason
            if not slot.get("filled"):
                out.append(problem("error", "exhibit", "a chart slot was left empty.", page=n, where=where))
            elif slot["w"] < 360 or slot["h"] < 220:
                out.append(problem("error", "exhibit", f"the chart has only {slot['w']} by {slot['h']} px; it cannot be read. Give it room (fewer panel points, a shorter takeaway).", page=n, where=where))
        if kind == "deck" and n and n <= len(slides):
            slide = slides[n - 1]
            budget = word_budget(slide)
            words = page.get("words") or 0
            if budget and words > budget * DENSITY_REFUSAL * 1.15:
                out.append(problem("error", "density", f"{words} words are drawn in the content zone (budget {budget}).", page=n, where=where))
    fonts = measurement.get("fonts") or {}
    for face in fonts.get("failed", []):
        out.append(problem("error", "fonts", f"a brand font failed to load: {face}."))
    for item in fonts.get("unbranded", []):
        out.append(problem("error", "fonts", f"some text is set without a brand font (font-family: {item.get('declared')}; text: '{item.get('sample')}')."))
    by_char: dict[str, dict] = {}
    for item in fonts.get("missing", []):
        entry = by_char.setdefault(item["ch"], {"code": item["code"], "pages": set()})
        entry["pages"].add(item.get("page") or 0)
    for ch, entry in by_char.items():
        pages = sorted(p for p in entry["pages"] if p)
        place = f" ({'slide' if kind == 'deck' else 'page'} {', '.join(map(str, pages))})" if pages and kind == "deck" else ""
        out.append(problem("error", "fonts", f"the character '{ch}' ({entry['code']}) is not in the brand fonts and would print in a fallback face{place}. Replace it with words or a character the brand fonts hold.", page=pages[0] if pages and kind == "deck" else None))
    if kind != "deck":
        layout = measurement.get("layout")
        if not layout:
            out.append(problem("error", "layout", "the pages were not laid out (the pagination script did not run)."))
        elif layout.get("error"):
            out.append(problem("error", "layout", f"the pagination script failed: {str(layout['error'])[:300]}"))
        elif layout.get("unplaced"):
            out.append(problem("error", "layout", f"{layout['unplaced']} blocks were not placed on any page: content would be lost."))
        if layout and layout.get("toolarge"):
            out.append(problem("error", "overflow", f"{layout['toolarge']} blocks are taller than a page and are cut. Shorten them, split a table, or give an exhibit a smaller `height`."))
    doc = measurement.get("doc") or {}
    if kind != "deck" and doc.get("scroll_width", 0) > doc.get("client_width", 0) + 2:
        out.append(problem("error", "overflow", f"something is wider than the page by {int(doc['scroll_width'] - doc['client_width'])} px (a table or a long unbroken string)."))
    return out


def density_table(spec, measurement: dict | None = None) -> list[dict]:
    """Words per slide against the budget of its type, for the report."""
    if not isinstance(spec, DeckSpec):
        return []
    drawn = {}
    if measurement and measurement.get("ok"):
        drawn = {p.get("page"): p.get("words") for p in measurement.get("pages", [])}
    rows = []
    for n, slide in enumerate(spec.slides, 1):
        if slide.type in STRUCTURAL_TYPES:
            continue
        budget = word_budget(slide)
        words = slide_words(slide)
        rows.append({"page": n, "type": slide.type, "words": words, "drawn": drawn.get(n), "budget": budget,
                     "load": round(words / budget, 2) if budget else None})
    return rows


# ---- 3. the PDF as written --------------------------------------------------------------------

def _font_ok(name: str) -> bool:
    bare = name.split("+", 1)[-1].replace("-", "").replace(" ", "").replace("_", "").lower()
    return any(bare.startswith(prefix) for prefix in BRAND_PDF_NAMES)


def pdf_checks(spec, pdf_path: Path, *, pages_expected: int | None = None, pages_max: int | None = None) -> list[dict]:
    import pymupdf

    out: list[dict] = []
    kind = spec.kind
    unit = "slide" if kind == "deck" else "page"
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:
        return [problem("error", "pdf", f"the PDF could not be opened ({exc}).")]
    with doc:
        count = doc.page_count
        if pages_expected is not None and count != pages_expected:
            what = "slides" if kind == "deck" else "pages laid out"
            out.append(problem("error", "pages", f"the PDF has {count} pages for {pages_expected} {what}: content ran over a page or a page was lost."))
        if pages_max is not None and count > pages_max:
            out.append(problem("error", "pages", f"the PDF has {count} pages; the limit is {pages_max}. Cut the text."))
        want_w, want_h = PAGE_SIZE[kind]
        foreign: dict[str, list[int]] = {}
        for index, page in enumerate(doc, 1):
            rect = page.rect
            if abs(rect.width - want_w) > 2 or abs(rect.height - want_h) > 2:
                out.append(problem("error", "pages", f"{unit} {index} is {rect.width:.0f} by {rect.height:.0f} pt, not {want_w:.0f} by {want_h:.0f}.", page=index))
            for font in page.get_fonts(full=True):
                kind_, name = str(font[2]), str(font[3] or "")
                if kind_ == "Type3" and (not name or name.lower().startswith("unnamed") or name.startswith("T3")):
                    continue  # Chrome embeds the variable brand fonts as nameless Type 3 outlines
                if not _font_ok(name):
                    foreign.setdefault(name.split("+", 1)[-1] or "(unnamed)", []).append(index)
            text = page.get_text().strip()
            if not text and not page.get_images():
                out.append(problem("error", "pdf", f"{unit} {index} is blank.", page=index))
        for name, pages in foreign.items():
            shown = ", ".join(map(str, sorted(set(pages))[:8]))
            out.append(problem("error", "fonts", f"a face outside the brand is embedded in the PDF: {name} ({unit} {shown}). Some character is not in the brand fonts.", page=sorted(set(pages))[0]))
    return out


def pdf_font_names(pdf_path: Path) -> list[str]:
    import pymupdf

    names: set[str] = set()
    with pymupdf.open(str(pdf_path)) as doc:
        for page in doc:
            for font in page.get_fonts(full=True):
                names.add(f"{font[2]}:{str(font[3] or '').split('+', 1)[-1]}")
    return sorted(names)
