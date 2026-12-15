"""Horus exhibits: every quantitative exhibit in a deck or a document, drawn as standalone SVG.

    from horus_render.charts import render_chart, validate, TYPES

    problems = validate(spec)             # [] when the spec can be drawn; plain-language problems otherwise
    svg = render_chart(spec, width=1100, height=560, theme="obsidian", lang="ar", numerals="latn", header=False)

The spec is data (the appraisal toolkit emits it); the schema, one example per type and the rules
the exhibits follow are in `plugin/skills/horus-deliverables/references/exhibits.md`. The SVG has
no script, no raster image and no external reference; it names the brand font families and the
host page loads them. The same spec always gives the same bytes. This package imports nothing
from the rendering engine and needs only the standard library.
"""

from __future__ import annotations

from .validate import ChartSpecError, validate

__all__ = ["render_chart", "validate", "TYPES", "ChartSpecError", "ALIASES"]

TYPES = ("bar", "stacked_bar", "waterfall", "tornado", "line", "histogram", "range", "scatter", "heatmap", "matrix", "gantt")
ALIASES = {
    "column": "bar", "bars": "bar", "grouped_bar": "bar", "stacked": "stacked_bar", "stack": "stacked_bar",
    "bridge": "waterfall", "sensitivity": "tornado", "fan": "line", "area": "line", "distribution": "histogram",
    "dumbbell": "range", "bubble": "scatter", "heat_map": "heatmap", "two_by_two": "matrix", "2x2": "matrix",
    "roadmap": "gantt", "timeline": "gantt",
}


def _renderer(kind: str):
    if kind == "bar":
        from .bars import render_bar as fn
    elif kind == "stacked_bar":
        from .bars import render_stacked as fn
    elif kind == "waterfall":
        from .waterfall import render_waterfall as fn
    elif kind == "tornado":
        from .tornado import render_tornado as fn
    elif kind == "line":
        from .lines import render_line as fn
    elif kind == "histogram":
        from .histogram import render_histogram as fn
    elif kind == "range":
        from .ranges import render_range as fn
    elif kind == "scatter":
        from .scatter import render_scatter as fn
    elif kind == "heatmap":
        from .heatmap import render_heatmap as fn
    elif kind == "matrix":
        from .scatter import render_matrix as fn
    elif kind == "gantt":
        from .gantt import render_gantt as fn
    else:  # pragma: no cover - validate() rejects unknown types first
        raise ChartSpecError([f"Unknown exhibit type '{kind}'."])
    return fn


def render_chart(spec: dict, width: float = 1100, height: float = 560, theme: str = "obsidian", lang: str = "ar",
                 numerals: str = "latn", header: bool = False, *, scale: float | None = None, surface: str = "page") -> str:
    """Draw one exhibit and return it as an SVG string.

    `width` and `height` are the CSS px of the box the exhibit fills on the page. `theme` is
    "obsidian" or "paper"; `lang` is "ar" (right to left) or "en"; `numerals` is "latn" or "arab"
    (Arabic-Indic digits, Arabic only). With `header=True` the title, unit, source and notes are
    drawn inside the SVG; slides draw them in HTML, so the default is False. Two optional extras:
    `scale` multiplies every type size and mark (leave it out on slides, where sizes follow the
    box and never go under 15 px; pass about 0.8 for an A4 page laid out at 96 px per inch), and
    `surface="panel"` says the exhibit sits on a panel rather than on the page ground.

    Raises `ChartSpecError` (a ValueError) listing the problems when the spec cannot be drawn.
    """
    from .canvas import Canvas
    from .common import frame
    from .theme import get_theme

    problems = validate(spec)
    if problems:
        raise ChartSpecError(problems)
    if theme not in ("obsidian", "paper"):
        raise ValueError(f"unknown theme {theme!r}: use 'obsidian' or 'paper'")
    if lang not in ("ar", "en"):
        raise ValueError(f"unknown language {lang!r}: use 'ar' or 'en'")
    if not (isinstance(width, (int, float)) and isinstance(height, (int, float)) and width >= 240 and height >= 160):
        raise ValueError("an exhibit needs a box of at least 240 by 160 px")
    kind = ALIASES.get(str(spec.get("type", "")).lower(), str(spec.get("type", "")).lower())
    cv = Canvas(width, height, get_theme(theme), lang, numerals, scale=scale, surface=surface, spec={**spec, "type": kind})
    box = frame(cv, spec, bool(header))
    _renderer(kind)(cv, spec, box)
    return cv.render()
