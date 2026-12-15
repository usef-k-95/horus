"""horus-render: the command line of the deliverables engine.

    horus-render deck  spec.yaml --out DIR [--lang ar|en] [--theme obsidian|paper] [--name NAME] [--pptx]
    horus-render doc   spec.yaml --out DIR
    horus-render note  spec.yaml --out DIR
    horus-render check spec.yaml [--previews DIR] [--static]
    horus-render preview file.pdf --out DIR
    horus-render brand sync | brand check
    horus-render types | examples

Exit status: 0 rendered and every check passed; 1 a check failed (the PDF is written as
<name>.FAILED.pdf); 2 the spec is not valid; 3 Chrome is missing or did not answer.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

import typer

app = typer.Typer(add_completion=False, no_args_is_help=True, help="Render Horus decks, documents and notes from a spec to PDF, and check them.")
brand_app = typer.Typer(add_completion=False, no_args_is_help=True, help="The copy of the brand kit inside the engine.")
app.add_typer(brand_app, name="brand")

_LANG = typer.Option(None, "--lang", help="ar or en. Overrides the spec.")
_THEME = typer.Option(None, "--theme", help="obsidian or paper. Overrides the spec.")
_OUT = typer.Option(..., "--out", "-o", help="Folder to write into (created when missing).")
_NAME = typer.Option(None, "--name", help="File name of the PDF without extension (default: deck, document or note).")
_JSON = typer.Option(False, "--json", help="Print the report as JSON instead of text.")


def _finish(result, as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(result.as_dict(), ensure_ascii=False, indent=1))
    else:
        typer.echo(result.summary())
    raise typer.Exit(0 if result.ok else 1)


def _run(kind: Optional[str], spec: Path, out: Path, lang, theme, name, pptx: bool, keep_html: bool, as_json: bool) -> None:
    from .chrome import ChromeError
    from .engine import render
    from .spec import SpecError

    try:
        result = render(spec, out, kind=kind, lang=lang, theme=theme, name=name, pptx=pptx, keep_html=keep_html)
    except SpecError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    except ChromeError as exc:
        typer.echo(f"Chrome: {exc}", err=True)
        raise typer.Exit(3) from exc
    _finish(result, as_json)


@app.command()
def deck(spec: Path = typer.Argument(..., help="The deck spec (YAML or JSON)."), out: Path = _OUT, lang: Optional[str] = _LANG, theme: Optional[str] = _THEME, name: Optional[str] = _NAME,
         pptx: bool = typer.Option(False, "--pptx", help="Also write an image-backed PowerPoint copy with the notes. The PDF stays the designed artefact."),
         keep_html: bool = typer.Option(False, "--keep-html", help="Keep the HTML even when a check fails, for debugging."), as_json: bool = _JSON) -> None:
    """Render a deck: PDF, deck.html for presenting, deck.notes.json, page images."""
    _run("deck", spec, out, lang, theme, name, pptx, keep_html, as_json)


@app.command()
def doc(spec: Path = typer.Argument(..., help="The document spec (YAML or JSON)."), out: Path = _OUT, lang: Optional[str] = _LANG, theme: Optional[str] = _THEME, name: Optional[str] = _NAME,
        keep_html: bool = typer.Option(False, "--keep-html", help="Also write the HTML source."), as_json: bool = _JSON) -> None:
    """Render a document on A4: policy paper, options paper, business case or report."""
    _run("doc", spec, out, lang, theme, name, False, keep_html, as_json)


@app.command()
def note(spec: Path = typer.Argument(..., help="The note spec (YAML or JSON)."), out: Path = _OUT, lang: Optional[str] = _LANG, theme: Optional[str] = _THEME, name: Optional[str] = _NAME,
         keep_html: bool = typer.Option(False, "--keep-html", help="Also write the HTML source."), as_json: bool = _JSON) -> None:
    """Render a note of one to three A4 pages, the minimum attachment of a substantive email."""
    _run("note", spec, out, lang, theme, name, False, keep_html, as_json)


@app.command()
def lint(spec: Path = typer.Argument(..., help="The render spec (the storyboard) to check before rendering."),
         workspace: Optional[Path] = typer.Option(None, "--workspace", help="The engagement folder, to check every cited id against the state."),
         titles: bool = typer.Option(False, "--titles", help="Print the titles alone, in order.")) -> None:
    """Check a spec before rendering: the engine's static checks plus traceability (every data slide cites evidence)."""
    from .lint import run

    status, lines = run(spec, workspace, titles)
    for line in lines:
        typer.echo(line)
    raise typer.Exit(status)


@app.command()
def check(spec: Path = typer.Argument(..., help="A deck, document or note spec."), lang: Optional[str] = _LANG, theme: Optional[str] = _THEME,
          previews: Optional[Path] = typer.Option(None, "--previews", help="Keep the page images in this folder."),
          static: bool = typer.Option(False, "--static", help="Check the spec only, without Chrome (no overflow, font or page checks)."),
          titles: bool = typer.Option(False, "--titles", help="Also print the titles alone, in order: the horizontal read of the storyline."),
          as_json: bool = _JSON) -> None:
    """Run every check and write no deliverable."""
    from .chrome import ChromeError
    from .engine import check_spec
    from .spec import SpecError, load_spec

    try:
        result = check_spec(spec, lang=lang, theme=theme, static_only=static, previews_to=previews)
    except SpecError as exc:
        typer.echo(str(exc), err=True)
        raise typer.Exit(2) from exc
    except ChromeError as exc:
        typer.echo(f"Chrome: {exc}", err=True)
        raise typer.Exit(3) from exc
    if titles and not as_json:
        typer.echo("Titles alone, in order:")
        for line in title_lines(load_spec(spec)):
            typer.echo(f"  {line}")
    _finish(result, as_json)


def title_lines(spec) -> list[str]:
    """The titles of a deliverable in reading order, for the titles-only read-through (logic audit L1)."""
    from .richtext import strip_markup

    if spec.kind == "deck":
        return [f"{n:>2} {s.type:<18} {strip_markup(getattr(s, 'title', None) or '')}" for n, s in enumerate(spec.slides, 1)]
    if spec.kind == "doc":
        lines = [f"summary: {strip_markup(spec.summary.headline)}"]
        lines += [f"{n:>2} {strip_markup(sec.title)}" for n, sec in enumerate(spec.sections, 1)]
        lines += [f"annex {n}: {strip_markup(sec.title)}" for n, sec in enumerate(spec.annexes, 1)]
        return lines
    return [f"title: {strip_markup(spec.meta.title)}", *(f"- {strip_markup(b.heading)}" for b in spec.blocks)]


@app.command()
def preview(pdf: Path = typer.Argument(..., help="Any PDF."), out: Path = _OUT,
            width: Optional[int] = typer.Option(None, "--width", help="Pixel width of each page image (default 1920 for slides, 1240 for A4)."),
            contact: bool = typer.Option(True, "--contact/--no-contact", help="Also write contact sheets of the whole file.")) -> None:
    """Write a PNG of every page of a PDF, for looking at."""
    from .preview import preview_pdf

    if not pdf.is_file():
        typer.echo(f"no such file: {pdf}", err=True)
        raise typer.Exit(2)
    made = preview_pdf(pdf, out, width=width, contact=contact)
    typer.echo(f"{len(made['pages'])} page images in {out}")
    for sheet in made["contact"]:
        typer.echo(f"  {sheet}")


@app.command()
def types() -> None:
    """List the slide types, the block types of documents and the exhibit types."""
    from .build import chart_types
    from .spec import EXHIBIT_TYPES, SLIDE_TYPES, STRUCTURAL_TYPES, TEXTUAL_TYPES

    typer.echo("Slide types")
    for name in SLIDE_TYPES:
        group = "structure" if name in STRUCTURAL_TYPES else "text layout" if name in TEXTUAL_TYPES else "data exhibit" if name in EXHIBIT_TYPES else "structured visual"
        typer.echo(f"  {name:<20} {group}")
    typer.echo("Document blocks\n  text, bullets, exhibit, callout, figures, quote, subsection, page_break")
    charts = chart_types()
    typer.echo("Exhibit types\n  table, image" + (", " + ", ".join(charts) if charts else " (the chart module is not available)"))


@app.command()
def examples() -> None:
    """List the example specs that ship with the engine."""
    folder = Path(__file__).resolve().parent / "examples"
    for path in sorted(folder.glob("*.yaml")):
        typer.echo(str(path))


@brand_app.command("sync")
def brand_sync(source: Optional[Path] = typer.Option(None, "--from", help="The brand kit folder (default: brand/ at the root of the repository).")) -> None:
    """Copy the brand kit into the engine (tokens, fonts, marks)."""
    from . import brand

    done = brand.sync_brand(source)
    typer.echo(f"brand kit copied: {done.get('files', 0)} files from {done.get('source', '')}")


@brand_app.command("check")
def brand_check(source: Optional[Path] = typer.Option(None, "--from", help="The brand kit folder (default: brand/ at the root of the repository).")) -> None:
    """Say whether the engine's copy of the brand kit matches the kit."""
    from . import brand

    drift = brand.brand_drift(source)
    if drift:
        typer.echo("the engine's copy of the brand kit has drifted:")
        for line in drift:
            typer.echo(f"  {line}")
        typer.echo("run: horus-render brand sync")
        raise typer.Exit(1)
    typer.echo("the engine's copy of the brand kit matches brand/")
