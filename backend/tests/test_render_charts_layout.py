"""Label collision and bounds checks: no two labels overlap and none leaves the box, for every example."""

from __future__ import annotations

import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from horus_render.charts import render_chart, text as T

EXAMPLES = sorted((Path(T.__file__).parent / "examples").glob("*.json"))
NS = "{http://www.w3.org/2000/svg}"


def _family(attr: str) -> str:
    return "mono" if "Plex Mono" in attr else ("display" if attr.startswith("Archivo, Alexandria") or attr.startswith("Alexandria") else "sans")


def _boxes(svg: str) -> tuple[list[tuple[float, float, float, float, str]], tuple[float, float]]:
    root = ET.fromstring(svg)
    w, h = float(root.get("width")), float(root.get("height"))
    out = []
    for el in root.iter(NS + "text"):
        content = "".join(el.itertext()).strip()
        if not content or el.get("data-decor"):
            continue
        size = float(el.get("font-size", 20))
        spacing = el.get("letter-spacing", "0") or "0"
        tracking = float(spacing[:-2]) if spacing.endswith("em") else float(spacing.replace("px", "")) / size
        width = T.measure(content, size, _family(el.get("font-family", "")), int(el.get("font-weight", 500) or 500), tracking=tracking)
        x, y = float(el.get("x", 0)), float(el.get("y", 0))
        anchor, rtl = el.get("text-anchor", "start"), el.get("direction") == "rtl"
        if anchor == "middle":
            x0 = x - width / 2
        elif (anchor == "start") != rtl:
            x0 = x
        else:
            x0 = x - width
        out.append((x0, y - size * 0.72, x0 + width, y + size * 0.2, content))
    return out, (w, h)


def _overlaps(boxes):
    found = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            ox = min(a[2], b[2]) - max(a[0], b[0])
            oy = min(a[3], b[3]) - max(a[1], b[1])
            if ox > 3 and oy > 3:
                found.append((a[4], b[4]))
    return found


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_no_label_leaves_the_box(path, lang):
    spec = json.loads(path.read_text(encoding="utf-8"))[lang]
    svg = render_chart(spec, width=1100, height=640, lang=lang)
    boxes, (w, h) = _boxes(svg)
    outside = [b[4] for b in boxes if b[0] < -4 or b[2] > w + 4 or b[1] < -4 or b[3] > h + 4]
    assert not outside, outside


@pytest.mark.parametrize("path", EXAMPLES, ids=lambda p: p.stem)
@pytest.mark.parametrize("lang", ["en", "ar"])
def test_labels_do_not_collide(path, lang):
    spec = json.loads(path.read_text(encoding="utf-8"))[lang]
    boxes, _ = _boxes(render_chart(spec, width=1100, height=640, lang=lang))
    assert not _overlaps(boxes)


def test_dense_line_thins_its_labels():
    cats = [str(2000 + i) for i in range(40)]
    spec = {"type": "line", "categories": cats, "series": [{"name": "A", "values": [i * 1.5 for i in range(40)]}, {"name": "B", "values": [60 - i for i in range(40)]}]}
    boxes, _ = _boxes(render_chart(spec, width=900, height=500, lang="en"))
    assert not _overlaps(boxes)


def test_many_long_category_labels_do_not_collide():
    cats = [f"Long category name number {i} with extra words" for i in range(14)]
    spec = {"type": "bar", "categories": cats, "series": [{"name": "V", "values": [14 - i for i in range(14)]}]}
    for lang in ("en", "ar"):
        boxes, _ = _boxes(render_chart(spec, width=900, height=620, lang=lang))
        assert not _overlaps(boxes)


def test_no_text_under_the_floor_on_slides():
    for path in EXAMPLES:
        spec = json.loads(path.read_text(encoding="utf-8"))["en"]
        root = ET.fromstring(render_chart(spec, width=1100, height=640, lang="en"))
        sizes = [float(el.get("font-size")) for el in root.iter(NS + "text") if el.get("font-size")]
        assert min(sizes) >= 15, (path.stem, min(sizes))
