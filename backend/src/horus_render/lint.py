"""Lint a render spec (the storyboard) before it is rendered: `horus-render lint <spec> [--workspace .] [--titles]`.

Runs the engine's static checks (the same as `horus-render check --static`) and adds the traceability checks that
need the engagement: every slide that shows data cites an evidence or analysis id, every id is well formed, and
with a workspace every id exists in the engagement state and no cited evidence is refuted, withdrawn or superseded.
Exit status: 0 clean (warnings allowed), 1 an error, 2 the spec is not valid.
"""

from __future__ import annotations

import re
from pathlib import Path

from .checks import static_checks
from .spec import STRUCTURAL_TYPES, TEXTUAL_TYPES, SpecError, load_spec

EVIDENCE_ID = re.compile(r"^EVD-\d{4}$")
RECORD_ID = re.compile(r"^(ANA|APL|ASM|OPT|DEC|RSK|ACT|MTG|STK|HYP|OQ|CIN|DOC|SRC)-\d{3,4}$")
DEAD = {"refuted", "withdrawn", "superseded"}


def state_index(workspace: Path) -> dict[str, Path] | None:
    """Every record id in the engagement state, with its file (.horus/<collection>/<id>.yaml)."""
    root = workspace / ".horus"
    if not root.is_dir():
        return None
    return {p.stem: p for p in root.glob("*/*.yaml") if p.parent.name != "history"}


def evidence_status(path: Path) -> str:
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("status:"):
            return line.split(":", 1)[1].strip().strip("'\"")
    return ""


def traceability(spec, index: dict[str, Path] | None) -> list[str]:
    errors: list[str] = []
    if spec.kind != "deck":
        return errors
    for n, slide in enumerate(spec.slides, 1):
        if slide.type in STRUCTURAL_TYPES:
            continue
        evidence = list(getattr(slide, "evidence", None) or [])
        draws_on = list(getattr(slide, "draws_on", None) or [])
        where = f"slide {n} ({slide.type})"
        if slide.type not in TEXTUAL_TYPES and not (evidence or draws_on):
            errors.append(f"{where}: shows data but cites no `evidence` or `draws_on` id")
        for ref in evidence:
            if not EVIDENCE_ID.match(ref):
                errors.append(f"{where}: '{ref}' in `evidence` is not an evidence id (EVD-nnnn)")
        for ref in draws_on:
            if not RECORD_ID.match(ref):
                errors.append(f"{where}: '{ref}' in `draws_on` is not a record id (ANA, APL, ASM, OPT, DEC, ...)")
        if index is None:
            continue
        for ref in evidence + draws_on:
            if ref not in index:
                errors.append(f"{where}: {ref} is not in the engagement state")
            elif ref.startswith("EVD-") and evidence_status(index[ref]) in DEAD:
                errors.append(f"{where}: {ref} is {evidence_status(index[ref])}; cite current evidence")
    return errors



def run(spec_path: Path, workspace: Path | None = None, titles: bool = False) -> tuple[int, list[str]]:
    """Lint one spec. Returns (exit status, the lines to print)."""
    from .cli import title_lines

    out: list[str] = []
    try:
        spec = load_spec(Path(spec_path))
    except SpecError as exc:
        return 2, [f"INVALID {exc}"]
    index = None
    if workspace is not None:
        index = state_index(Path(workspace))
        if index is None:
            return 1, [f"ERROR no engagement state under {workspace}/.horus"]
    errors: list[str] = []
    warnings: list[str] = []
    for p in static_checks(spec):
        place = p.get("where") or (f"page {p['page']}" if p.get("page") else "")
        line = f"{place}: {p['message']}" if place else p["message"]
        (errors if p["level"] == "error" else warnings).append(line)
    errors += traceability(spec, index)
    if titles:
        out.append("Titles alone, in order:")
        out += [f"  {line}" for line in title_lines(spec)]
    out += [f"ERROR {line}" for line in errors]
    out += [f"WARN  {line}" for line in warnings]
    out.append(f"{len(errors)} error(s), {len(warnings)} warning(s)")
    return (1 if errors else 0), out
