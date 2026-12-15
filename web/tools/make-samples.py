#!/usr/bin/env python3
"""Turn rendered pages (PNG) into the web images of the samples: the "what you receive" exhibits and the two sample
pages in the demo (steps 02 and 04).

    python3 web/tools/make-samples.py --ffmpeg /path/to/ffmpeg --from /path/to/samples

For every entry of web/assets/samples/manifest.json ("items" and "stills"), reads <from>/<source.<lang>> and writes
the WebP named in file.<lang> next to the manifest, <width> px wide (1600 unless the entry says otherwise, never wider
than the source), quality 80. To swap a page: point its "source" at another PNG, or add an item and list its id
under "pages"; run this; check the title, caption and alt text in the manifest; rebuild (python3 web/build.py).
Any ffmpeg with libwebp works. The build itself never needs ffmpeg: it copies whatever images the manifest names
(PNG, JPEG or WebP), so a PNG dropped in by hand works too, only heavier."""
import argparse
import json
import struct
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent / "assets" / "samples"


def png_width(path):
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">I", head[16:20])[0] if head[:8] == b"\x89PNG\r\n\x1a\n" else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ffmpeg", required=True)
    ap.add_argument("--from", dest="src", required=True, help="folder that holds the source PNGs")
    a = ap.parse_args()
    m = json.loads((HERE / "manifest.json").read_text(encoding="utf-8"))
    entries = [(it["id"], it) for it in m["items"]] + list(m.get("stills", {}).items())
    for lang, ids in m["pages"].items():
        unknown = [i for i in ids if i not in {it["id"] for it in m["items"]}]
        if unknown:
            sys.exit("pages.%s lists %s, which is not an item" % (lang, ", ".join(unknown)))
    written = set()
    for key, it in entries:
        for lang, rel in it.get("source", {}).items():
            src = Path(a.src) / rel
            dst = HERE / it["file"][lang]
            if not src.exists():
                sys.exit("missing source for %s (%s): %s" % (key, lang, src))
            width = min(it.get("width", 1600), png_width(src) or 10 ** 6)
            subprocess.run([a.ffmpeg, "-v", "error", "-y", "-i", str(src), "-vf", "scale=%d:-2:flags=lanczos" % width,
                            "-c:v", "libwebp", "-quality", "80", "-compression_level", "6", str(dst)], check=True)
            written.add(dst.name)
            print("%-26s %5d px %7.1f KB  from %s" % (dst.name, width, dst.stat().st_size / 1024, rel))
    stale = sorted(p.name for p in HERE.iterdir() if p.suffix in (".webp", ".png", ".jpg") and p.name not in written)
    if stale:
        print("not named in the manifest (delete them): " + ", ".join(stale))


if __name__ == "__main__":
    main()
