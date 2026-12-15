"""The exhibit theme: every colour and size an exhibit uses, derived from the brand tokens.

`build_theme` turns `brand/assets/tokens.css` into the theme (a plain dict). Brand tokens are used
as they are wherever one exists; the few colours the tokens do not name (steps of the neutral ramp,
a gold strong enough to fill a bar on white paper, the hues of the categorical set, the heat-map
ramps) are computed from tokens by the recipes below, so a token change flows through. The theme
is stored twice, byte for byte the same: inside this package (what the code reads) and in the
deliverables skill (`plugin/skills/horus-deliverables/assets/chart-theme.json`, what the producer
and the analyst read). A test rebuilds it from the tokens and fails if either copy has drifted.

    python -m horus_render.charts.theme --write      # rebuild both copies from brand/assets/tokens.css
    python -m horus_render.charts.theme --check      # print the contrast and colour-vision report
"""

from __future__ import annotations

import argparse
import json
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from . import color as C
from .text import FONT_STACKS

PACKAGED = Path(__file__).parent / "data" / "chart-theme.json"
_REPO = Path(__file__).resolve().parents[4]
TOKENS = _REPO / "brand" / "assets" / "tokens.css"
SKILL_COPY = _REPO / "plugin" / "skills" / "horus-deliverables" / "assets" / "chart-theme.json"

# The categorical set carries no hue of its own: gold is the only accent of the brand, so slot 1 is
# the gold and the other slots are neutrals taken from the brand tokens, chosen for clearly different
# lightness (obsidian: body, muted, label; paper: ink-2, ink-3, ink). Series are told apart by
# lightness, and in lines also by dash pattern and direct end labels, so they survive print.
_RAMP_STEPS = (0.08, 0.235, 0.39, 0.545, 0.70, 0.85, 1.0)

RULES = [
    "Gold marks the one thing the title is about; everything else is drawn in the neutral ramp.",
    "Labels sit on the data. A legend appears only when direct labels cannot carry the series names.",
    "Bars start at zero. Lines may start elsewhere; the axis then shows its first value.",
    "No gridlines when every mark carries its value; hairline gridlines when values must be read off an axis.",
    "Green and red mean gain and loss and nothing else, and always come with a sign or a direction.",
    "Gold is the only accent. Series of equal standing take gold, then neutrals of clearly different lightness, and lines also differ by dash pattern: at most four.",
    "Corners are square. No gradients, shadows, 3D, rotated text or dual axes.",
    "No label under 15 px on the 1920 by 1080 slide canvas.",
]


def parse_tokens(css: str) -> dict[str, str]:
    """`--h-name: #hex` declarations of the brand stylesheet, without the `--h-` prefix."""
    return {name: value.upper() for name, value in re.findall(r"--h-([a-z0-9-]+)\s*:\s*(#[0-9A-Fa-f]{6})\b", css)}


def _ramp(low: str, high: str) -> list[str]:
    return [C.mix(low, high, t) for t in _RAMP_STEPS]


def build_theme(tokens: dict[str, str]) -> dict:
    t = tokens
    gold_paper = C.mix(t["gold"], t["gold-deep"], 0.5)
    obsidian = {
        "surface": t["obsidian"],
        "panel": t["basalt"],
        "ink": {"title": t["white"], "body": t["text"], "label": t["label"], "muted": t["muted"]},
        "rule": t["rule"],
        "rule_strong": t["rule-strong"],
        "accent": t["gold"],
        "accent_text": t["gold"],
        "on_accent": t["obsidian"],
        "accent_wash": {"color": t["gold"], "opacity": 0.10},
        "neutral": [
            C.mix(t["rule-strong"], t["text"], 0.83),
            t["label"],
            C.mix(t["muted"], t["label"], 0.5),
            t["muted"],
            C.mix(t["rule-strong"], t["muted"], 0.5),
        ],
        "context": t["muted"],
        "track": t["rule"],
        "positive": t["positive"],
        "negative": t["negative"],
        "caution": t["caution"],
        "categorical": [t["gold"], t["text"], t["muted"], t["label"]],
        "sequential": _ramp(t["graphite"], t["gold"]),
        "diverging": {
            "negative": [C.mix(t["graphite"], t["negative"], x) for x in (1.0, 0.62, 0.30)],
            "mid": t["graphite"],
            "positive": [C.mix(t["graphite"], t["positive"], x) for x in (0.30, 0.62, 1.0)],
        },
    }
    paper = {
        "surface": t["paper"],
        "panel": t["paper-panel"],
        "ink": {"title": t["ink"], "body": t["ink-2"], "label": t["ink-3"], "muted": t["ink-4"]},
        "rule": t["rule-paper"],
        "rule_strong": t["rule-paper-strong"],
        "accent": gold_paper,
        "accent_text": t["gold-deep"],
        "on_accent": t["ink"],
        "accent_wash": {"color": t["gold"], "opacity": 0.16},
        "neutral": [
            C.mix(t["ink-2"], t["ink-3"], 0.45),
            t["ink-3"],
            C.mix(t["ink-3"], t["ink-4"], 0.5),
            t["ink-4"],
            C.mix(t["ink-4"], t["rule-paper-strong"], 0.6),
        ],
        "context": C.mix(t["ink-4"], t["rule-paper-strong"], 0.6),
        "track": t["rule-paper"],
        "positive": t["positive-paper"],
        "negative": t["negative-paper"],
        "caution": C.mix(t["caution"], t["gold-deep"], 0.55),
        "categorical": [gold_paper, t["ink-2"], t["ink-3"], t["ink"]],
        "sequential": _ramp(t["paper-panel"], t["gold-deep"]),
        "diverging": {
            "negative": [C.mix(t["paper-panel"], t["negative-paper"], x) for x in (1.0, 0.62, 0.30)],
            "mid": t["paper-panel"],
            "positive": [C.mix(t["paper-panel"], t["positive-paper"], x) for x in (0.30, 0.62, 1.0)],
        },
    }
    theme = {
        "name": "horus-exhibits-v2",
        "derived_from": "brand/assets/tokens.css",
        "built_by": "python -m horus_render.charts.theme --write",
        "fonts": dict(FONT_STACKS),
        "type_px": {
            "about": "Sizes on the 1920 by 1080 slide canvas for an exhibit about 1100 px wide; they scale gently with the box and never go under the floor.",
            "value": 20, "label": 20, "tick": 16, "legend": 18, "annotation": 18,
            "title": 24, "unit": 16, "source": 15, "figure": 54, "floor": 15,
        },
        "themes": {"obsidian": obsidian, "paper": paper},
        "rules": RULES,
    }
    theme["checks"] = check_theme(theme)
    return theme


def check_theme(theme: dict) -> dict:
    """Contrast and colour-vision figures for the palette, stored beside it so nobody has to take them on trust."""
    out = {}
    for name, th in theme["themes"].items():
        surface = th["surface"]
        cat = th["categorical"]
        pairs3 = [(a, b) for i, a in enumerate(cat[:3]) for b in cat[i + 1 : 3]]
        pairs = [(a, b) for i, a in enumerate(cat) for b in cat[i + 1 :]]
        seq = [C.to_oklch(c)[0] for c in th["sequential"]]
        neutral = th["neutral"]
        lightness = [C.to_oklch(c)[0] for c in neutral]
        out[name] = {
            "text_contrast": {k: round(C.contrast(v, surface), 2) for k, v in th["ink"].items()},
            "accent_contrast": round(C.contrast(th["accent"], surface), 2),
            "accent_text_contrast": round(C.contrast(th["accent_text"], surface), 2),
            "on_accent_contrast": round(C.contrast(th["on_accent"], th["accent"]), 2),
            "neutral_contrast": [round(C.contrast(c, surface), 2) for c in neutral],
            "neutral_min_lightness_step": round(min(abs(a - b) for a, b in zip(lightness, lightness[1:])), 3),
            "accent_vs_neutral_min": round(min(C.delta_e(th["accent"], c) for c in neutral), 1),
            "accent_vs_neutral_min_cvd": round(min(C.cvd_delta(th["accent"], c) for c in neutral), 1),
            "sign_contrast": [round(C.contrast(th[k], surface), 2) for k in ("positive", "negative")],
            "sign_pair": round(C.delta_e(th["positive"], th["negative"]), 1),
            "sign_pair_cvd": round(C.cvd_delta(th["positive"], th["negative"]), 1),
            "categorical_contrast": [round(C.contrast(c, surface), 2) for c in cat],
            "categorical_all_pairs_min": round(min(C.delta_e(a, b) for a, b in pairs), 1),
            "categorical_all_pairs_min_cvd": round(min(C.cvd_delta(a, b) for a, b in pairs), 1),
            "categorical_lightness_step_min": round(min(abs(C.to_oklch(a)[0] - C.to_oklch(b)[0]) for a, b in pairs), 3),
            "categorical_max_chroma_non_gold": round(max(C.to_oklch(c)[1] for c in cat[1:]), 3),
            "categorical_first_three_min": round(min(C.delta_e(a, b) for a, b in pairs3), 1),
            "categorical_first_three_min_cvd": round(min(C.cvd_delta(a, b) for a, b in pairs3), 1),
            "categorical_vs_sign_min": round(min(C.delta_e(a, th[k]) for a in cat[1:] for k in ("positive", "negative")), 1),
            "sequential_lightness_steps_min": round(min(abs(a - b) for a, b in zip(seq, seq[1:])), 3),
            "sequential_monotone": all(b > a for a, b in zip(seq, seq[1:])) or all(b < a for a, b in zip(seq, seq[1:])),
        }
    return out


def dumps(theme: dict) -> str:
    return json.dumps(theme, ensure_ascii=False, indent=2) + "\n"


@dataclass(frozen=True)
class Theme:
    """One ground (obsidian or paper) of the exhibit theme, as attributes."""

    name: str
    surface: str
    panel: str
    title: str
    body: str
    label: str
    muted: str
    rule: str
    rule_strong: str
    accent: str
    accent_text: str
    on_accent: str
    wash: str
    wash_opacity: float
    neutral: tuple
    context: str
    track: str
    positive: str
    negative: str
    caution: str
    categorical: tuple
    sequential: tuple
    diverging_negative: tuple
    diverging_mid: str
    diverging_positive: tuple
    sizes: dict

    def ink_on(self, fill: str) -> str:
        """Text colour for a label printed inside `fill`."""
        dark = self.on_accent if self.name == "obsidian" else self.title
        light = self.title if self.name == "obsidian" else self.surface
        return C.ink_on(fill, dark, light)

    def context_ramp(self, count: int) -> list[str]:
        """`count` neutral fills, spread as far apart along the ramp as the count allows."""
        picks = {1: (3,), 2: (1, 3), 3: (1, 3, 4), 4: (0, 1, 3, 4), 5: (0, 1, 2, 3, 4)}
        if count <= 0:
            return []
        if count in picks:
            order = picks[count]
            if self.name == "paper" and count == 1:
                return [self.context]
            return [self.neutral[i] for i in order]
        return [self.neutral[i % len(self.neutral)] for i in range(count)]


@lru_cache(maxsize=1)
def load_theme() -> dict:
    return json.loads(PACKAGED.read_text(encoding="utf-8"))


@lru_cache(maxsize=4)
def get_theme(name: str) -> Theme:
    data = load_theme()
    if name not in data["themes"]:
        raise ValueError(f"unknown theme {name!r}: use 'obsidian' or 'paper'")
    th = data["themes"][name]
    return Theme(
        name=name,
        surface=th["surface"],
        panel=th["panel"],
        title=th["ink"]["title"],
        body=th["ink"]["body"],
        label=th["ink"]["label"],
        muted=th["ink"]["muted"],
        rule=th["rule"],
        rule_strong=th["rule_strong"],
        accent=th["accent"],
        accent_text=th["accent_text"],
        on_accent=th["on_accent"],
        wash=th["accent_wash"]["color"],
        wash_opacity=float(th["accent_wash"]["opacity"]),
        neutral=tuple(th["neutral"]),
        context=th["context"],
        track=th["track"],
        positive=th["positive"],
        negative=th["negative"],
        caution=th["caution"],
        categorical=tuple(th["categorical"]),
        sequential=tuple(th["sequential"]),
        diverging_negative=tuple(th["diverging"]["negative"]),
        diverging_mid=th["diverging"]["mid"],
        diverging_positive=tuple(th["diverging"]["positive"]),
        sizes={k: v for k, v in data["type_px"].items() if k != "about"},
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build or check the exhibit theme from the brand tokens.")
    parser.add_argument("--tokens", type=Path, default=TOKENS)
    parser.add_argument("--write", action="store_true", help="write the packaged copy and the skill copy")
    parser.add_argument("--check", action="store_true", help="print the contrast and colour-vision report")
    args = parser.parse_args(argv)
    theme = build_theme(parse_tokens(args.tokens.read_text(encoding="utf-8")))
    if args.write:
        for path in (PACKAGED, SKILL_COPY):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dumps(theme), encoding="utf-8")
            print(f"wrote {path}")
    if args.check or not args.write:
        print(json.dumps(theme["checks"], indent=2))
        for name, th in theme["themes"].items():
            print(name, "neutral", th["neutral"], "categorical", th["categorical"], "accent", th["accent"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
