"""Checks a spec before it is drawn and says what is wrong in plain language."""

from __future__ import annotations

import difflib
import math


class ChartSpecError(ValueError):
    """The spec cannot be drawn. `problems` lists why, one plain sentence each."""

    def __init__(self, problems: list[str]):
        self.problems = list(problems)
        super().__init__("This exhibit cannot be drawn: " + " ".join(self.problems))


def _num(value) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def validate(spec) -> list[str]:
    """Problems that stop the exhibit from being drawn; an empty list when it is drawable."""
    from . import ALIASES, TYPES

    if not isinstance(spec, dict):
        return ["The exhibit spec must be an object with a 'type'."]
    raw = str(spec.get("type", "") or "").lower()
    kind = ALIASES.get(raw, raw)
    if not raw:
        return ["The spec has no 'type'. Use one of: " + ", ".join(TYPES) + "."]
    if kind not in TYPES:
        return [f"'{spec.get('type')}' is not an exhibit type. Use one of: " + ", ".join(TYPES) + "."]
    problems: list[str] = _unknown_keys(spec)
    checker = _CHECKS.get(kind)
    if checker:
        checker(spec, problems)
    return problems


# Every top-level key an exhibit spec may carry: the ones the renderers read, plus `height`, which the
# slide and document engine passes through to size a chart in a flowing page. Anything else is a typo
# or a key nothing reads, and is reported (with the nearest valid key when there is one).
KNOWN_KEYS = frozenset("""
type title unit source notes categories series highlight marks value_format decimals exact sort labels axis
legend annotations palette height orientation normalize share mode total total_label measures totals steps
invert_colors time_axis base bands x zero forecast_from end_label dash difference difference_label values bins
threshold probability probability_label percentiles markers points x_title y_title size_title x_format y_format
x_zero y_zero rows cols columns scale midpoint reverse quadrants highlight_quadrant x_range y_range x_split
y_split x_low x_high y_low y_high phases tasks milestones milestones_label today start end range figure
""".split())


def _unknown_keys(spec: dict) -> list[str]:
    out = []
    for key in spec:
        if key in KNOWN_KEYS:
            continue
        near = difflib.get_close_matches(str(key), sorted(KNOWN_KEYS), n=1, cutoff=0.7)
        out.append(f"unknown key '{key}'; did you mean '{near[0]}'?" if near else f"unknown key '{key}'; it is not part of the exhibit spec and nothing reads it.")
    return out


def _categories_and_series(spec: dict, problems: list[str], *, min_series: int = 1, max_categories: int = 40) -> tuple[list, list]:
    cats = spec.get("categories")
    series = spec.get("series")
    if not isinstance(cats, list) or not cats:
        problems.append("The spec has no 'categories': list the labels the values belong to.")
        cats = []
    if not isinstance(series, list) or not series:
        problems.append("The spec has no 'series': give at least one {name, values}.")
        return cats, []
    if len(series) < min_series:
        problems.append(f"This exhibit needs {min_series} series and the spec has {len(series)}.")
    for i, item in enumerate(series):
        name = item.get("name") if isinstance(item, dict) else None
        label = f"Series '{name}'" if name else f"Series {i + 1}"
        if not isinstance(item, dict) or not isinstance(item.get("values"), list):
            problems.append(f"{label} has no 'values' list.")
            continue
        values = item["values"]
        if cats and len(values) != len(cats):
            problems.append(f"{label} has {len(values)} values for {len(cats)} categories: the two must be the same length.")
        bad = [v for v in values if v is not None and not _num(v)]
        if bad:
            problems.append(f"{label} has a value that is not a number ({bad[0]!r}). Use numbers, or null where there is no value.")
        if values and all(v is None for v in values):
            problems.append(f"{label} has no values at all.")
    if cats and len(set(map(str, cats))) != len(cats):
        problems.append("Two categories have the same label; each label must be unique.")
    if len(cats) > max_categories:
        problems.append(f"There are {len(cats)} categories, too many to label legibly (the limit is {max_categories}). Group the smallest into 'Other' or split the exhibit.")
    return cats, [s for s in series if isinstance(s, dict)]


def _highlight(spec: dict, cats: list, series: list, problems: list[str]) -> None:
    raw = spec.get("highlight")
    if raw in (None, False, ""):
        return
    known = {str(c) for c in cats} | {str(s.get("name")) for s in series}
    if isinstance(raw, dict):
        wanted = []
        for key in ("category", "categories", "series"):
            value = raw.get(key)
            wanted += value if isinstance(value, list) else ([value] if value else [])
    else:
        wanted = raw if isinstance(raw, list) else [raw]
    for name in wanted:
        if str(name) not in known:
            problems.append(f"'highlight' names '{name}', which is neither a category nor a series of this exhibit.")


def _check_bar(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems)
    _highlight(spec, cats, series, problems)
    if len(series) > 5:
        problems.append(f"{len(series)} series side by side cannot be told apart. Keep at most five, or stack them, or split the exhibit.")


def _check_stacked(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems)
    _highlight(spec, cats, series, problems)
    share = bool(spec.get("normalize") or spec.get("share") or str(spec.get("mode", "")).lower() in ("share", "percent", "100"))
    if len(series) > 8:
        problems.append(f"{len(series)} segments per bar cannot be told apart. Keep at most eight: fold the smallest into 'Other'.")
    if share:
        for item in series:
            if any(_num(v) and v < 0 for v in item.get("values", [])):
                problems.append(f"Series '{item.get('name')}' has a negative value, and shares of a whole cannot be negative. Use an absolute stacked bar or a waterfall.")
                break
        for j in range(len(cats)):
            column = [s["values"][j] for s in series if isinstance(s.get("values"), list) and j < len(s["values"])]
            if column and not any(_num(v) and v > 0 for v in column):
                problems.append(f"Category '{cats[j]}' adds up to nothing, so its shares cannot be drawn.")
                break


def _check_waterfall(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems, max_categories=24)
    if series and len(series) > 1:
        problems.append("A waterfall draws one series of steps; the spec has several. Give one series, with null for each subtotal or total.")
    _highlight(spec, cats, series, problems)


def _check_tornado(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems, min_series=2, max_categories=16)
    if len(series) > 2:
        problems.append("A tornado compares the low and the high value of each assumption: give exactly two series, low first.")
    if "base" in spec and not _num(spec.get("base")):
        problems.append("'base' must be a number: the result in the central case.")


def _check_line(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems, max_categories=60)
    if len(cats) == 1:
        problems.append("A line needs at least two points along its axis; the spec has one category.")
    if len(series) > 8:
        problems.append(f"{len(series)} lines cannot be told apart. Keep at most eight, or highlight one and group the rest.")
    for band in spec.get("bands") or []:
        if not isinstance(band, dict) or not isinstance(band.get("low"), list) or not isinstance(band.get("high"), list):
            problems.append("Each band needs 'low' and 'high' lists, one value per category.")
        elif cats and (len(band["low"]) != len(cats) or len(band["high"]) != len(cats)):
            problems.append(f"Band '{band.get('name', '')}' must have one low and one high value for each of the {len(cats)} categories.")
    _highlight(spec, cats, series, problems)


def _check_histogram(spec: dict, problems: list[str]) -> None:
    values = spec.get("values")
    bins = spec.get("bins")
    if isinstance(bins, dict):
        edges, counts = bins.get("edges"), bins.get("counts")
        if not (isinstance(edges, list) and isinstance(counts, list) and len(edges) == len(counts) + 1 and len(counts) >= 2
                and all(_num(v) for v in edges + counts)):
            problems.append("'bins' needs numeric 'edges' (one more than 'counts') and at least two 'counts'.")
        return
    if not isinstance(values, list) or sum(1 for v in values if _num(v)) < 5:
        problems.append("A histogram needs 'values' with at least five numbers (the simulated outcomes), or 'bins' with edges and counts.")
    elif len({v for v in values if _num(v)}) < 2:
        problems.append("Every value in the histogram is the same, so there is no distribution to draw.")


def _check_range(spec: dict, problems: list[str]) -> None:
    cats, series = _categories_and_series(spec, problems, min_series=2, max_categories=30)
    if len(series) > 3:
        problems.append("A range exhibit compares two values per category (before and after, or low and high), with an optional third series for the central value: give two or three series.")


def _check_points(spec: dict, problems: list[str], *, minimum: int) -> None:
    from .scatter import points

    pts = points(spec)
    if len(pts) < minimum:
        problems.append(f"This exhibit needs at least {minimum} points with numeric 'x' and 'y' (in 'points', or as the first two series); the spec has {len(pts)}.")
    if len(pts) > 60:
        problems.append(f"{len(pts)} points cannot be labelled legibly (the limit is 60). Label the few that matter and group or drop the rest.")


def _check_scatter(spec: dict, problems: list[str]) -> None:
    _check_points(spec, problems, minimum=3)


def _check_matrix(spec: dict, problems: list[str]) -> None:
    _check_points(spec, problems, minimum=2)
    if isinstance(spec.get("points"), list) and any(isinstance(p, dict) and not str(p.get("label") or "").strip() for p in spec["points"]):
        problems.append("Every point on a matrix needs a 'label'.")


def _check_heatmap(spec: dict, problems: list[str]) -> None:
    from .heatmap import table

    rows, cols, grid = table(spec)
    if not rows or not cols:
        problems.append("A heatmap needs 'rows', 'cols' and 'values' (a list of rows), or series over categories.")
        return
    if len(grid) != len(rows) or any(len(r) != len(cols) for r in grid):
        problems.append(f"The heatmap has {len(rows)} rows and {len(cols)} columns, so 'values' must be {len(rows)} lists of {len(cols)} numbers.")
    if not any(v is not None for r in grid for v in r):
        problems.append("The heatmap has no numeric values.")
    if len(rows) > 24 or len(cols) > 14:
        problems.append("A heatmap with more than 24 rows or 14 columns cannot show its values legibly. Group rows or columns.")


def _check_gantt(spec: dict, problems: list[str]) -> None:
    from .gantt import milestones, phases, tasks, when

    for key in ("tasks", "phases"):
        for item in spec.get(key) or []:
            if not isinstance(item, dict):
                continue
            a, b = when(item.get("start")), when(item.get("end"), end=True)
            label = item.get("label") or key[:-1]
            if a is None or b is None:
                problems.append(f"'{label}' needs a 'start' and an 'end' as a year, quarter or month (for example 2027-Q3 or 2027-09).")
            elif b <= a:
                problems.append(f"'{label}' ends before it starts.")
    if not (tasks(spec) or phases(spec) or milestones(spec)):
        problems.append("The roadmap has nothing to draw: give 'tasks', 'phases' or 'milestones' with dates (for example 2027-Q3 or 2027-09).")
    if len(spec.get("tasks") or []) > 24:
        problems.append("More than 24 tasks cannot be read on one roadmap. Show the critical ones, or split by workstream.")


_CHECKS = {"bar": _check_bar, "stacked_bar": _check_stacked, "waterfall": _check_waterfall, "tornado": _check_tornado,
           "line": _check_line, "histogram": _check_histogram, "range": _check_range, "scatter": _check_scatter,
           "matrix": _check_matrix, "heatmap": _check_heatmap, "gantt": _check_gantt}
