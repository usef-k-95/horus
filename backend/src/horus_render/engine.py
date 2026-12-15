"""Render a spec to a deliverable: build, measure, check, print, preview.

    spec (YAML or JSON)  ->  one self-contained HTML page  ->  headless Chrome  ->  PDF
                                                                    |
                                               page images for the visual audit, deck.html for
                                               presenting, deck.notes.json, report.json

Checks run inside every render. When a check fails the PDF is written as `<name>.FAILED.pdf`
beside its page images and report, no canonical file is left in the folder, and the call reports
failure: a deliverable never silently loses content.
"""

from __future__ import annotations

import json
import shutil
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import __version__, checks, chrome
from .build import BuildResult, build, chart_types
from .spec import DeckSpec, NoteSpec, load_spec

DEFAULT_NAME = {"deck": "deck", "doc": "document", "note": "note"}


@dataclass
class RenderResult:
    ok: bool
    kind: str
    lang: str
    theme: str
    pages: int
    out_dir: Path | None
    errors: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)
    outputs: dict[str, str] = field(default_factory=dict)
    previews: list[Path] = field(default_factory=list)
    contact_sheets: list[Path] = field(default_factory=list)
    density: list[dict] = field(default_factory=list)
    fonts: list[str] = field(default_factory=list)
    measured: bool = True

    def as_dict(self) -> dict:
        return {
            "ok": self.ok, "kind": self.kind, "lang": self.lang, "theme": self.theme, "pages": self.pages,
            "engine": __version__, "measured": self.measured, "charts_available": bool(chart_types()),
            "errors": self.errors, "warnings": self.warnings, "outputs": self.outputs,
            "previews": [str(p) for p in self.previews], "contact_sheets": [str(p) for p in self.contact_sheets],
            "density": self.density, "fonts_in_pdf": self.fonts,
        }

    def summary(self) -> str:
        """The report a person reads in the terminal."""
        unit = "slides" if self.kind == "deck" else "pages"
        state = "OK" if self.ok else "FAILED"
        lines = [f"{self.kind} ({self.lang}, {self.theme}): {state}: {self.pages} {unit}, {len(self.errors)} errors, {len(self.warnings)} warnings"]
        if not self.measured:
            lines.append("  Chrome was not used: only the spec was checked (no overflow, font or page checks).")
        for level, items in (("ERROR", self.errors), ("warning", self.warnings)):
            for item in sorted(items, key=lambda p: (p.get("page") or 0)):
                where = item.get("where") or (f"page {item['page']}" if item.get("page") else self.kind)
                lines.append(f"  {level:<7} {where}: {item['message']}")
        crowded = [d for d in self.density if d.get("load") and d["load"] > 0.85]
        if crowded:
            lines.append("  Text density (words in the content zone against the budget of the slide type):")
            for d in crowded:
                lines.append(f"    slide {d['page']:>2} {d['type']:<18} {d['words']:>4} / {d['budget']}")
        for key in ("pdf", "failed_pdf", "html", "notes", "outline", "pptx", "report"):
            if self.outputs.get(key):
                lines.append(f"  {key:<10} {self.outputs[key]}")
        if self.previews:
            lines.append(f"  previews   {self.previews[0].parent} ({len(self.previews)} page images: open every one before this goes anywhere)")
        if not self.ok and self.out_dir is not None:
            lines.append("  Nothing was written under the deliverable's own name. Fix the errors and render again.")
        return "\n".join(lines)


@dataclass
class _Run:
    build: BuildResult
    problems: list[dict]
    measurement: dict | None
    html_path: Path
    pdf_path: Path | None


def _base_dir(source) -> Path:
    return Path(source).resolve().parent if not isinstance(source, dict) else Path.cwd()


def _pipeline(spec, base_dir: Path, work: Path, *, static_only: bool = False) -> _Run:
    problems = checks.static_checks(spec)
    built = build(spec, base_dir=base_dir)
    html_path = work / "page.html"
    html_path.write_text(built.html, encoding="utf-8")
    if static_only:
        problems.extend(built.problems)
        return _Run(built, problems, None, html_path, None)
    measurement = chrome.measure(html_path)
    if built.slots and measurement.get("ok"):
        sizes = {slot: (max(w, 240), max(h, 160)) for slot, (w, h) in checks.slot_sizes(measurement).items()}
        built = build(spec, base_dir=base_dir, sizes=sizes)
        html_path.write_text(built.html, encoding="utf-8")
        measurement = chrome.measure(html_path)
    problems.extend(built.problems)
    problems.extend(checks.measured_checks(spec, measurement))
    pdf_path = chrome.print_pdf(html_path, work / "page.pdf")
    if isinstance(spec, DeckSpec):
        expected = built.pages
    else:  # documents are paginated in the page; the PDF must hold exactly the sheets laid out
        expected = ((measurement or {}).get("layout") or {}).get("pages") or None
    limit = getattr(spec, "max_pages", None) if not isinstance(spec, DeckSpec) else None
    problems.extend(checks.pdf_checks(spec, pdf_path, pages_expected=expected, pages_max=limit))
    return _Run(built, problems, measurement, html_path, pdf_path)


def _page_count(pdf_path: Path) -> int:
    import pymupdf

    with pymupdf.open(str(pdf_path)) as doc:
        return doc.page_count


def check_spec(source, *, kind: str | None = None, lang: str | None = None, theme: str | None = None, static_only: bool = False, previews_to: Path | str | None = None) -> RenderResult:
    """Run every check and write no deliverable. `previews_to` keeps the page images for a look."""
    spec = load_spec(source, kind=kind, lang=lang, theme=theme)
    with tempfile.TemporaryDirectory(prefix="horus-render-") as tmp:
        run = _pipeline(spec, _base_dir(source), Path(tmp), static_only=static_only)
        errors, warnings = checks.split(run.problems)
        pages = _page_count(run.pdf_path) if run.pdf_path else (run.build.pages or 0)
        result = RenderResult(
            ok=not errors, kind=spec.kind, lang=spec.lang, theme=spec.theme, pages=pages, out_dir=None,
            errors=errors, warnings=warnings, density=checks.density_table(spec, run.measurement),
            fonts=checks.pdf_font_names(run.pdf_path) if run.pdf_path else [], measured=not static_only,
        )
        if previews_to and run.pdf_path:
            from .preview import preview_pdf

            made = preview_pdf(run.pdf_path, Path(previews_to))
            result.previews, result.contact_sheets = made["pages"], made["contact"]
    return result


def render(source, out: Path | str, *, kind: str | None = None, lang: str | None = None, theme: str | None = None, name: str | None = None, pptx: bool = False, keep_html: bool = False) -> RenderResult:
    """Render a spec file (or a spec as a dict) into the folder `out`.

    Writes `<name>.pdf`, `preview/page-NN.png`, `report.json`; for a deck also `deck.html`,
    `deck.notes.json`, `deck.outline.json` and, with `pptx=True`, an image-backed `<name>.pptx`.
    When a check fails, writes `<name>.FAILED.pdf` with the page images and the report instead.
    """
    from .preview import preview_pdf

    spec = load_spec(source, kind=kind, lang=lang, theme=theme)
    out = Path(out).resolve()
    out.mkdir(parents=True, exist_ok=True)
    name = name or DEFAULT_NAME[spec.kind]
    is_deck = isinstance(spec, DeckSpec)
    canonical = {
        "pdf": out / f"{name}.pdf",
        "html": out / ("deck.html" if is_deck else f"{name}.html"),
        "notes": out / "deck.notes.json",
        "outline": out / "deck.outline.json",
        "pptx": out / f"{name}.pptx",
    }
    failed_pdf = out / f"{name}.FAILED.pdf"
    report_path = out / "report.json"

    with tempfile.TemporaryDirectory(prefix="horus-render-") as tmp:
        run = _pipeline(spec, _base_dir(source), Path(tmp))
        errors, warnings = checks.split(run.problems)
        ok = not errors
        pages = _page_count(run.pdf_path)
        result = RenderResult(
            ok=ok, kind=spec.kind, lang=spec.lang, theme=spec.theme, pages=pages, out_dir=out,
            errors=errors, warnings=warnings, density=checks.density_table(spec, run.measurement),
            fonts=checks.pdf_font_names(run.pdf_path),
        )
        made = preview_pdf(run.pdf_path, out / "preview")
        result.previews, result.contact_sheets = made["pages"], made["contact"]
        # stale files from an earlier render must not survive under a deliverable's name
        for stale in list(canonical.values()) + [failed_pdf]:
            if stale.exists():
                stale.unlink()
        if ok:
            shutil.copyfile(run.pdf_path, canonical["pdf"])
            result.outputs["pdf"] = str(canonical["pdf"])
            if is_deck:
                canonical["html"].write_text(run.build.html, encoding="utf-8")
                canonical["notes"].write_text(json.dumps(run.build.notes, ensure_ascii=False, indent=1), encoding="utf-8")
                canonical["outline"].write_text(json.dumps(run.build.outline, ensure_ascii=False, indent=1), encoding="utf-8")
                result.outputs.update(html=str(canonical["html"]), notes=str(canonical["notes"]), outline=str(canonical["outline"]))
                if pptx:
                    from .pptx_export import export_pptx

                    export_pptx(result.previews, canonical["pptx"], notes=run.build.notes, title=spec.meta.title, rtl=spec.lang == "ar")
                    result.outputs["pptx"] = str(canonical["pptx"])
            elif keep_html:
                canonical["html"].write_text(run.build.html, encoding="utf-8")
                result.outputs["html"] = str(canonical["html"])
        else:
            shutil.copyfile(run.pdf_path, failed_pdf)
            result.outputs["failed_pdf"] = str(failed_pdf)
            if keep_html:
                debug = out / f"{name}.FAILED.html"
                debug.write_text(run.build.html, encoding="utf-8")
                result.outputs["failed_html"] = str(debug)
        result.outputs["report"] = str(report_path)
        report_path.write_text(json.dumps(result.as_dict(), ensure_ascii=False, indent=1), encoding="utf-8")
    return result


def render_deck(source, out, **options) -> RenderResult:
    return render(source, out, kind="deck", **options)


def render_doc(source, out, **options) -> RenderResult:
    return render(source, out, kind="doc", **options)


def render_note(source, out, **options) -> RenderResult:
    return render(source, out, kind="note", **options)
