"""Multi-criteria analysis with weight sensitivity.

Scores are put on a common 0 to 1 scale per criterion (with a fixed `scale` when one is agreed, which
avoids rank reversal when an option is added or dropped; otherwise min-max over the options), weighted
and summed. The Green Book (2026) recommends multi-criteria decision analysis at the long-list stage
with a facilitator and recommends against simple weighting and scoring as a substitute for valuing
costs and benefits: use this to compare what cannot be monetised, next to the cost-benefit analysis,
with weights the decision maker has confirmed, and always show how the ranking moves with the weights.
"""

from __future__ import annotations

import random
from dataclasses import dataclass, field

import numpy as np


@dataclass
class Criterion:
    name: str
    weight: float
    higher_is_better: bool = True
    scale: tuple | None = None     # fixed (worst, best) scale; None means min-max over the options


@dataclass
class MCAResult:
    scores: dict[str, float]
    ranking: list[str]
    normalised: dict[str, dict[str, float]] = field(default_factory=dict)
    robustness: dict[str, float] = field(default_factory=dict)  # probability of ranking first

    def as_dict(self) -> dict:
        return {"scores": {k: round(v, 4) for k, v in self.scores.items()}, "ranking": self.ranking, "robustness": {k: round(v, 3) for k, v in self.robustness.items()}}


def normalise(raw: dict[str, dict[str, float]], criteria: list[Criterion]) -> dict[str, dict[str, float]]:
    out: dict[str, dict[str, float]] = {o: {} for o in raw}
    for c in criteria:
        values = [raw[o][c.name] for o in raw]
        if c.scale is not None:
            lo, hi = float(c.scale[0]), float(c.scale[1])
        else:
            lo, hi = min(values), max(values)
        for o in raw:
            v = raw[o][c.name]
            n = 0.5 if hi == lo else (v - lo) / (hi - lo)
            n = min(1.0, max(0.0, n))
            out[o][c.name] = n if c.higher_is_better else 1 - n
    return out


def weighted_scores(normalised: dict[str, dict[str, float]], criteria: list[Criterion]) -> dict[str, float]:
    total_w = sum(c.weight for c in criteria) or 1.0
    return {o: sum(normalised[o][c.name] * c.weight for c in criteria) / total_w for o in normalised}


def mca(raw: dict[str, dict[str, float]], criteria: list[Criterion], robustness_runs: int = 2000, perturbation: float = 0.2, seed: int = 7) -> MCAResult:
    norm = normalise(raw, criteria)
    scores = weighted_scores(norm, criteria)
    ranking = sorted(scores, key=lambda o: -scores[o])
    rng = random.Random(seed)
    firsts = {o: 0 for o in raw}
    for _ in range(robustness_runs):
        perturbed = [Criterion(c.name, max(0.0, c.weight * (1 + rng.uniform(-perturbation, perturbation))), c.higher_is_better, c.scale) for c in criteria]
        s = weighted_scores(norm, perturbed)
        firsts[max(s, key=s.get)] += 1
    return MCAResult(scores, ranking, norm, {o: n / robustness_runs for o, n in firsts.items()})


def weight_sensitivity(raw: dict[str, dict[str, float]], criteria: list[Criterion], steps: int = 101) -> list[dict]:
    """For each criterion, sweep its share of the total weight from 0 to 1, keeping the others in
    proportion, and report where the leading option changes."""
    norm = normalise(raw, criteria)
    total = sum(c.weight for c in criteria) or 1.0
    out = []
    for c in criteria:
        others = [x for x in criteria if x.name != c.name]
        other_total = sum(x.weight for x in others) or 1.0
        leaders = []
        for share in np.linspace(0.0, 1.0, steps):
            ws = [Criterion(c.name, share, c.higher_is_better, c.scale)] + [Criterion(x.name, (1 - share) * x.weight / other_total, x.higher_is_better, x.scale) for x in others]
            s = weighted_scores(norm, ws)
            leaders.append((float(share), max(s, key=s.get)))
        switches = [{"share": round(leaders[i][0], 3), "from": leaders[i - 1][1], "to": leaders[i][1]} for i in range(1, len(leaders)) if leaders[i][1] != leaders[i - 1][1]]
        out.append({"criterion": c.name, "stated_share": round(c.weight / total, 3), "switches": switches,
                    "leader_at_stated": max(weighted_scores(norm, criteria), key=weighted_scores(norm, criteria).get)})
    return out


def rank_acceptability(raw: dict[str, dict[str, float]], criteria: list[Criterion], runs: int = 4000, concentration: float = 20.0, seed: int = 11) -> dict:
    """Probability of each rank for each option when the weights are drawn from a Dirichlet centred on
    the stated weights (larger `concentration` keeps them closer)."""
    norm = normalise(raw, criteria)
    names = list(raw)
    w = np.array([c.weight for c in criteria], float)
    w = w / w.sum()
    rng = np.random.default_rng(seed)
    draws = rng.dirichlet(np.maximum(w * concentration, 1e-3), size=runs)
    matrix = np.array([[norm[o][c.name] for c in criteria] for o in names])
    scores = draws @ matrix.T
    order = np.argsort(-scores, axis=1)
    counts = np.zeros((len(names), len(names)))
    for rank in range(len(names)):
        for i in range(len(names)):
            counts[i, rank] = np.mean(order[:, rank] == i)
    return {"options": names, "rank_probabilities": {names[i]: [round(float(x), 4) for x in counts[i]] for i in range(len(names))},
            "runs": runs, "concentration": concentration, "seed": seed}
