"""Headless Chrome: print a page to PDF and run the in-page measurement script.

Only command-line flags are used (no DevTools connection), so there is nothing to keep alive and
nothing to install. Every run gets a fresh profile folder and cannot resolve any host name: the
pages are self-contained, and a deliverable must never fetch from the network.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

MAC_CHROME = "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
CANDIDATES = (
    MAC_CHROME,
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
)
NAMES = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "chrome", "microsoft-edge")


class ChromeError(RuntimeError):
    """Chrome is missing or did not produce the expected output."""


def find_chrome() -> str | None:
    """Path of a Chrome-family browser, or None. `HORUS_CHROME` overrides the search."""
    override = os.environ.get("HORUS_CHROME")
    if override:
        return override if Path(override).exists() else None
    for path in CANDIDATES:
        if Path(path).exists():
            return path
    for name in NAMES:
        found = shutil.which(name)
        if found:
            return found
    return None


def require_chrome() -> str:
    chrome = find_chrome()
    if not chrome:
        raise ChromeError(
            "Google Chrome was not found. Install Chrome, or set HORUS_CHROME to the path of a "
            "Chrome or Chromium binary. Nothing was rendered."
        )
    return chrome


def _env() -> dict[str, str]:
    env = dict(os.environ)
    # A child process must never inherit the Horus Python environment (see SPEC, known defect).
    env.pop("UV_PROJECT_ENVIRONMENT", None)
    env.pop("VIRTUAL_ENV", None)
    return env


def _run(args: list[str], *, timeout: float) -> subprocess.CompletedProcess:
    chrome = require_chrome()
    profile = tempfile.mkdtemp(prefix="horus-render-chrome-")
    base = [
        chrome,
        "--headless=new",
        "--disable-gpu",
        "--hide-scrollbars",
        "--no-first-run",
        "--no-default-browser-check",
        "--disable-extensions",
        "--disable-background-networking",
        "--disable-sync",
        "--disable-component-update",
        "--host-resolver-rules=MAP * ~NOTFOUND",
        "--allow-file-access-from-files",
        "--force-color-profile=srgb",
        f"--user-data-dir={profile}",
    ]
    try:
        return subprocess.run(base + args, capture_output=True, timeout=timeout, env=_env(), check=False)
    except subprocess.TimeoutExpired as exc:
        raise ChromeError(f"Chrome did not finish within {int(timeout)} seconds") from exc
    finally:
        shutil.rmtree(profile, ignore_errors=True)


def print_pdf(html_path: Path, pdf_path: Path, *, query: str = "", timeout: float = 120) -> Path:
    """Print a local HTML file to PDF. Page size and margins come from the page's own @page rules."""
    html_path, pdf_path = Path(html_path).resolve(), Path(pdf_path).resolve()
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    if pdf_path.exists():
        pdf_path.unlink()
    url = html_path.as_uri() + (f"?{query}" if query else "")
    tail = ""
    for _attempt in range(ATTEMPTS):
        result = _run(
            ["--no-pdf-header-footer", "--virtual-time-budget=15000", f"--print-to-pdf={pdf_path}", url],
            timeout=timeout,
        )
        if pdf_path.exists() and pdf_path.stat().st_size >= 1000:
            return pdf_path
        tail = result.stderr.decode("utf-8", "replace")[-600:]
    raise ChromeError(f"Chrome did not write the PDF ({pdf_path.name}) in {ATTEMPTS} attempts. Last output: {tail}")


# Headless Chrome now and then exits without output when several instances start at once on the
# same machine (seen with Chrome 158 on macOS: "Trying to load the allocator multiple times").
# A fresh profile on the next attempt has always worked; a page that really fails, fails every time.
ATTEMPTS = 3

_MEASURE = re.compile(r'<pre id="horus-measure" data-report="1"[^>]*>(.*?)</pre>', re.S)


def measure(html_path: Path, *, query: str = "measure=1", width: int = 1920, height: int = 1080, timeout: float = 120) -> dict:
    """Load the page in measure mode and return what its measurement script reports."""
    html_path = Path(html_path).resolve()
    url = html_path.as_uri() + (f"?{query}" if query else "")
    tail = ""
    for _attempt in range(ATTEMPTS):
        result = _run(
            [f"--window-size={width},{height}", "--virtual-time-budget=15000", "--dump-dom", url],
            timeout=timeout,
        )
        match = _MEASURE.search(result.stdout.decode("utf-8", "replace"))
        if match:
            import html as _html

            return json.loads(_html.unescape(match.group(1)))
        tail = result.stderr.decode("utf-8", "replace")[-600:]
    raise ChromeError(f"the measurement script did not report for {html_path.name} in {ATTEMPTS} attempts. Last output: {tail}")
