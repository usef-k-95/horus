"""The vendored brand kit.

The source of truth is `brand/` at the repository root (owned by the coordinator). The engine must
work from an installed package with no repository around it, so a copy lives in
`horus_render/assets/brand/`. `sync_brand()` refreshes the copy; `brand_drift()` reports any
difference, and a test fails when the copy drifts.
"""

from __future__ import annotations

import base64
import hashlib
import json
import re
import shutil
from functools import lru_cache
from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
VENDORED = PACKAGE_DIR / "assets" / "brand"
MANIFEST = VENDORED / "MANIFEST.json"

# What the engine needs from the kit, relative to brand/.
PATTERNS = ("assets/tokens.css", "assets/*.svg", "fonts/fonts.css", "fonts/*.woff2", "fonts/OFL-*.txt")

BRAND_FAMILIES = ("Archivo", "Alexandria", "IBM Plex Sans Arabic", "IBM Plex Mono")


def repo_brand_dir() -> Path | None:
    """`brand/` in the repository this package sits in, or None when installed elsewhere."""
    for parent in PACKAGE_DIR.parents:
        candidate = parent / "brand"
        if (candidate / "assets" / "tokens.css").is_file() and (candidate / "fonts" / "fonts.css").is_file():
            return candidate
    return None


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _kit_files(root: Path) -> dict[str, Path]:
    found: dict[str, Path] = {}
    for pattern in PATTERNS:
        for path in sorted(root.glob(pattern)):
            if path.is_file():
                found[path.relative_to(root).as_posix()] = path
    return found


def sync_brand(source: Path | str | None = None) -> dict:
    """Copy the kit into the package. Returns {"copied": [...], "removed": [...], "unchanged": n}."""
    src = Path(source) if source else repo_brand_dir()
    if src is None or not src.is_dir():
        raise FileNotFoundError("brand kit not found: pass the path of the repository's brand/ folder")
    wanted = _kit_files(src)
    if not wanted:
        raise FileNotFoundError(f"no brand files under {src}")
    copied, removed, unchanged = [], [], 0
    for rel, path in wanted.items():
        target = VENDORED / rel
        if target.is_file() and _sha(target) == _sha(path):
            unchanged += 1
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, target)
        copied.append(rel)
    for rel, path in _kit_files(VENDORED).items():
        if rel not in wanted:
            path.unlink()
            removed.append(rel)
    manifest = {rel: _sha(VENDORED / rel) for rel in sorted(wanted)}
    MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    _clear_caches()
    return {"source": str(src), "copied": copied, "removed": removed, "unchanged": unchanged, "files": len(wanted)}


def brand_drift(source: Path | str | None = None) -> list[str]:
    """Plain-language differences between brand/ and the vendored copy. Empty when in sync."""
    problems: list[str] = []
    vendored = _kit_files(VENDORED)
    if not vendored:
        return ["the vendored brand kit is empty: run `horus-render brand sync`"]
    if MANIFEST.is_file():
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
        for rel, digest in manifest.items():
            path = VENDORED / rel
            if not path.is_file():
                problems.append(f"{rel}: listed in the manifest but missing from the package copy")
            elif _sha(path) != digest:
                problems.append(f"{rel}: the package copy was edited by hand (differs from its manifest)")
        for rel in vendored:
            if rel not in manifest:
                problems.append(f"{rel}: in the package copy but not in the manifest")
    else:
        problems.append("MANIFEST.json is missing from the vendored brand kit")
    src = Path(source) if source else repo_brand_dir()
    if src is not None and src.is_dir():
        wanted = _kit_files(src)
        for rel, path in wanted.items():
            target = VENDORED / rel
            if not target.is_file():
                problems.append(f"{rel}: in brand/ but not in the package copy")
            elif _sha(target) != _sha(path):
                problems.append(f"{rel}: differs from brand/")
        for rel in vendored:
            if rel not in wanted:
                problems.append(f"{rel}: in the package copy but no longer in brand/")
    return problems


# ---- reading the vendored kit ---------------------------------------------------------------

def _clear_caches() -> None:
    for fn in (tokens_css, fonts_css_inline, svg_text, svg_data_uri, tokens):
        fn.cache_clear()


@lru_cache(maxsize=None)
def tokens_css() -> str:
    return (VENDORED / "assets" / "tokens.css").read_text(encoding="utf-8")


@lru_cache(maxsize=None)
def tokens() -> dict[str, str]:
    """The colour and type tokens of the :root block, as {"--h-gold": "#D4AE5A", ...}."""
    root = re.search(r":root\s*\{(.*?)\n\}", tokens_css(), re.S)
    out: dict[str, str] = {}
    if root:
        body = re.sub(r"/\*.*?\*/", "", root.group(1), flags=re.S)
        for name, value in re.findall(r"(--[a-z0-9-]+)\s*:\s*([^;]+);", body):
            out[name] = value.strip()
    return out


@lru_cache(maxsize=None)
def fonts_css_inline() -> str:
    """fonts.css with every font file inlined as a data URI, so one HTML file carries the type."""
    css = (VENDORED / "fonts" / "fonts.css").read_text(encoding="utf-8")

    def inline(match: re.Match) -> str:
        name = match.group(1)
        data = (VENDORED / "fonts" / name).read_bytes()
        return 'url("data:font/woff2;base64,' + base64.b64encode(data).decode("ascii") + '")'

    css = re.sub(r'url\("([^"]+\.woff2)"\)', inline, css)
    # A deliverable must never render while a font is still loading and never swap to a system face.
    return css.replace("font-display:swap", "font-display:block")


@lru_cache(maxsize=None)
def svg_text(name: str) -> str:
    """An SVG of the kit as text, for inline use (for example the mark in currentColor)."""
    path = VENDORED / "assets" / name
    if not path.is_file():
        raise FileNotFoundError(f"brand asset not found: {name}")
    return path.read_text(encoding="utf-8").strip()


@lru_cache(maxsize=None)
def svg_data_uri(name: str) -> str:
    return "data:image/svg+xml;base64," + base64.b64encode(svg_text(name).encode("utf-8")).decode("ascii")


def lockup(lang: str, theme: str, *, bilingual: bool = False) -> str:
    """File name of the lockup for a language and ground. Arabic layouts take the -rtl arrangement."""
    ground = "on-light" if theme == "paper" else "on-dark"
    if bilingual:
        return f"horus-lockup-bilingual-{ground}{'-rtl' if lang == 'ar' else ''}.svg"
    if lang == "ar":
        return f"horus-lockup-ar-{ground}-rtl.svg"
    return f"horus-lockup-en-{ground}.svg"
