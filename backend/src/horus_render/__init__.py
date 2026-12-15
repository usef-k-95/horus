"""Horus deliverables engine.

One rendering route for everything a client sees: a structured spec (the storyboard, made
machine-readable) goes through HTML templates and CSS built on the Horus brand kit, and headless
Chrome prints the PDF. Decks are 16:9 on a 1920 by 1080 px canvas (printed as 1440 by 810 pt);
documents and notes are A4. Arabic, right to left, is the default language.

This file stays light on purpose: importing `horus_render` or `horus_render.charts` must not pull
in the engine, Jinja, PyMuPDF or Chrome. The public API is loaded on first use.

    from horus_render import render_deck, render_doc, render_note, check_spec, load_spec
"""

from __future__ import annotations

__version__ = "2.0.0"

_API = {
    "render": "horus_render.engine",
    "render_deck": "horus_render.engine",
    "render_doc": "horus_render.engine",
    "render_note": "horus_render.engine",
    "check_spec": "horus_render.engine",
    "preview_pdf": "horus_render.preview",
    "load_spec": "horus_render.spec",
    "SpecError": "horus_render.spec",
    "sync_brand": "horus_render.brand",
}

__all__ = ["__version__", *_API]


def __getattr__(name: str):
    module = _API.get(name)
    if module is None:
        raise AttributeError(f"module 'horus_render' has no attribute {name!r}")
    import importlib

    return getattr(importlib.import_module(module), name)
