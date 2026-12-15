"""Cut the brand fonts down to the words the meeting bot's own pages show (horus_voice.botpage.TILE_TEXT), for
embedding in those pages. Run it after changing those words:

    backend/uvw run --no-sync python brand/tools/build_voice_fonts.py
"""
import pathlib
import sys

from fontTools import subset
from fontTools.ttLib import TTFont
from fontTools.varLib import instancer

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend" / "src"))
from horus_voice.botpage import ASSETS, FONTS, font_text  # noqa: E402

for name, spec in FONTS.items():
    font = TTFont(str(ROOT / "brand" / "fonts" / spec["source"]))
    if "fvar" in font:
        axes = {axis.axisTag: axis.defaultValue for axis in font["fvar"].axes}
        if spec["weight"]:
            axes["wght"] = spec["weight"]
        font = instancer.instantiateVariableFont(font, axes)
    options = subset.Options()
    options.flavor = "woff2"
    options.layout_features = ["*"]  # the Arabic joining forms and ligatures
    options.notdef_outline = True
    options.name_IDs = [0, 1, 2, 3, 4, 5, 6, 13, 14]  # the copyright and the licence travel with the subset
    subsetter = subset.Subsetter(options)
    text = font_text(name)
    subsetter.populate(text=text)
    subsetter.subset(font)
    font.flavor = "woff2"
    out = ASSETS / spec["file"]
    font.save(str(out))
    print(f"{out.name}: {len(text)} characters, {out.stat().st_size} bytes")
