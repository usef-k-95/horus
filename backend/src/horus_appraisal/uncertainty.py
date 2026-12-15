"""Uncertainty: input distributions, correlated draws, summaries and a convergence check.

Distributions, read from an assumption's value, low and high:
- point: the value.
- uniform(low, high).
- triangular(low, mode=value, high).
- pert(low, mode=value, high): a beta distribution with shape lambda 4 (Malcolm, Roseboom, Clark and
  Fazar 1959), smoother in the tails than the triangular for the same three points.
- normal(mean=value): low and high are read as the central 90 per cent interval unless `interval`
  says otherwise; `sd` may be given instead.
- lognormal(median=value): low and high read the same way on the log scale; for positive skewed
  quantities such as costs and durations.
- discrete: `values` with `probabilities` that sum to one.

Correlation is imposed on ranks by the Iman and Conover (1982) method: each input is drawn from its
own distribution, then the draws are re-ordered so their rank correlation matches the target. The
marginals are never distorted. Each input has its own random stream derived from the seed and its
name, so adding an input to a model does not change the draws of the others.
"""

from __future__ import annotations

import hashlib
import math
from dataclasses import dataclass, field

import numpy as np

KINDS = ("point", "uniform", "triangular", "pert", "normal", "lognormal", "discrete")


def norm_ppf(p):
    """Inverse standard normal CDF (Acklam's rational approximation, relative error below 1.2e-9)."""
    p = np.asarray(p, dtype=float)
    if np.any((p <= 0) | (p >= 1)):
        raise ValueError("norm_ppf needs probabilities strictly between 0 and 1")
    a = [-3.969683028665376e01, 2.209460984245205e02, -2.759285104469687e02, 1.383577518672690e02, -3.066479806614716e01, 2.506628277459239e00]
    b = [-5.447609879822406e01, 1.615858368580409e02, -1.556989798598866e02, 6.680131188771972e01, -1.328068155288572e01]
    c = [-7.784894002430293e-03, -3.223964580411365e-01, -2.400758277161838e00, -2.549732539343734e00, 4.374664141464968e00, 2.938163982698783e00]
    d = [7.784695709041462e-03, 3.224671290700398e-01, 2.445134137142996e00, 3.754408661907416e00]
    lo, hi = 0.02425, 1 - 0.02425
    out = np.empty_like(p)
    m = p < lo
    if np.any(m):
        q = np.sqrt(-2 * np.log(p[m]))
        out[m] = (((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    m = (p >= lo) & (p <= hi)
    if np.any(m):
        q = p[m] - 0.5
        r = q * q
        out[m] = (((((a[0] * r + a[1]) * r + a[2]) * r + a[3]) * r + a[4]) * r + a[5]) * q / (((((b[0] * r + b[1]) * r + b[2]) * r + b[3]) * r + b[4]) * r + 1)
    m = p > hi
    if np.any(m):
        q = np.sqrt(-2 * np.log(1 - p[m]))
        out[m] = -(((((c[0] * q + c[1]) * q + c[2]) * q + c[3]) * q + c[4]) * q + c[5]) / ((((d[0] * q + d[1]) * q + d[2]) * q + d[3]) * q + 1)
    return out if out.shape else float(out)


@dataclass
class Dist:
    kind: str = "point"
    value: object = 0.0                 # mode, mean or median by kind; may be an array (one per group)
    low: object = None
    high: object = None
    sd: object = None
    interval: float = 0.90
    values: list | None = None          # discrete
    probabilities: list | None = None   # discrete
    lam: float = 4.0                    # PERT shape
    bounds: tuple | None = None         # physical limits; draws outside are clipped and reported

    def problems(self, name: str = "assumption") -> list[str]:
        out = []
        if self.kind not in KINDS:
            return [f"{name}: distribution '{self.kind}' is not one of {', '.join(KINDS)}."]
        v = np.atleast_1d(np.asarray(self.value, dtype=float))
        lo = None if self.low is None else np.atleast_1d(np.asarray(self.low, dtype=float))
        hi = None if self.high is None else np.atleast_1d(np.asarray(self.high, dtype=float))
        if self.kind in ("uniform", "triangular", "pert"):
            if lo is None or hi is None:
                return [f"{name}: a {self.kind} distribution needs low and high."]
            if np.any(lo > hi):
                out.append(f"{name}: low is above high.")
            if self.kind != "uniform" and (np.any(v < lo) or np.any(v > hi)):
                out.append(f"{name}: the value (the most likely value) must lie between low and high.")
            if np.any(lo == hi) and self.kind != "uniform":
                out.append(f"{name}: low equals high, so there is no uncertainty; use 'point'.")
        if self.kind in ("normal", "lognormal"):
            if self.sd is None and (lo is None or hi is None):
                out.append(f"{name}: a {self.kind} distribution needs low and high (read as the central {self.interval:.0%} interval) or sd.")
            if not 0 < self.interval < 1:
                out.append(f"{name}: interval must be between 0 and 1.")
            if lo is not None and hi is not None and np.any(lo >= hi):
                out.append(f"{name}: low must be below high.")
            if self.kind == "lognormal":
                if np.any(v <= 0) or (lo is not None and np.any(lo <= 0)):
                    out.append(f"{name}: a lognormal needs a positive value and a positive low.")
                elif lo is not None and hi is not None and np.any(np.abs(np.log(v) - (np.log(lo) + np.log(hi)) / 2) > 0.25 * (np.log(hi) - np.log(lo))):
                    out.append(f"{name}: the value should be near the geometric middle of low and high for a lognormal (the value is the median); the interval looks lopsided, so check it or use PERT.")
            elif lo is not None and hi is not None and np.any(np.abs(v - (lo + hi) / 2) > 0.25 * (hi - lo)):
                out.append(f"{name}: a normal is symmetric, but the value is far from the middle of low and high; use PERT or triangular for a skewed range.")
        if self.kind == "discrete":
            if not self.values or not self.probabilities or len(self.values) != len(self.probabilities):
                out.append(f"{name}: a discrete distribution needs 'values' and 'probabilities' of the same length.")
            elif abs(sum(self.probabilities) - 1.0) > 1e-6 or any(p < 0 for p in self.probabilities):
                out.append(f"{name}: discrete probabilities must be non-negative and sum to 1 (they sum to {sum(self.probabilities):.4f}).")
        return out

    # ---------------------------------------------------------------- sampling (independent)
    def sample(self, n: int, rng: np.random.Generator) -> np.ndarray:
        """n independent draws; shape (n,) or (n, G) when value is a vector. Groups are drawn
        independently here; correlate() makes them comonotonic."""
        v = np.asarray(self.value, dtype=float)
        shape = (n,) + v.shape
        lo = None if self.low is None else np.asarray(self.low, dtype=float)
        hi = None if self.high is None else np.asarray(self.high, dtype=float)
        k = self.kind
        if k == "point":
            return np.broadcast_to(v, shape).astype(float).copy()
        if k == "uniform":
            return rng.uniform(lo, hi, size=shape)
        if k == "triangular":
            lo_b, v_b, hi_b = np.broadcast_arrays(lo, v, hi)
            out = np.empty(shape)
            flat_lo, flat_v, flat_hi = lo_b.reshape(-1), v_b.reshape(-1), hi_b.reshape(-1)
            res = out.reshape(n, -1)
            for j in range(res.shape[1]):
                res[:, j] = rng.triangular(flat_lo[j], flat_v[j], flat_hi[j], size=n) if flat_hi[j] > flat_lo[j] else flat_v[j]
            return out
        if k == "pert":
            span = hi - lo
            alpha = 1.0 + self.lam * (v - lo) / span
            beta = 1.0 + self.lam * (hi - v) / span
            return lo + span * rng.beta(np.broadcast_to(alpha, v.shape) if v.shape else alpha, beta, size=shape)
        if k == "normal":
            sd = self._sd(v, lo, hi, log=False)
            return rng.normal(v, sd, size=shape)
        if k == "lognormal":
            sd = self._sd(v, lo, hi, log=True)
            return np.exp(rng.normal(np.log(v), sd, size=shape))
        if k == "discrete":
            vals = np.asarray(self.values, dtype=float)
            idx = rng.choice(len(vals), size=n, p=np.asarray(self.probabilities, dtype=float))
            out = vals[idx]
            return np.broadcast_to(out.reshape((n,) + (1,) * v.ndim), shape).copy() if v.ndim else out
        raise ValueError(f"unknown distribution {k}")

    def _sd(self, v, lo, hi, log: bool):
        if self.sd is not None:
            return np.asarray(self.sd, dtype=float)
        z = float(norm_ppf(0.5 + self.interval / 2))
        if log:
            return (np.log(hi) - np.log(lo)) / (2 * z)
        return (hi - lo) / (2 * z)

    def central(self):
        """The value used in the central case: the stated value (mode, mean or median)."""
        if self.kind == "discrete" and self.values:
            return float(np.dot(self.values, self.probabilities))
        return self.value

    def mean(self):
        v = np.asarray(self.value, dtype=float)
        lo = None if self.low is None else np.asarray(self.low, dtype=float)
        hi = None if self.high is None else np.asarray(self.high, dtype=float)
        if self.kind == "uniform":
            return (lo + hi) / 2
        if self.kind == "triangular":
            return (lo + v + hi) / 3
        if self.kind == "pert":
            return (lo + self.lam * v + hi) / (self.lam + 2)
        if self.kind == "lognormal":
            return v * np.exp(self._sd(v, lo, hi, True) ** 2 / 2)
        if self.kind == "discrete":
            return float(np.dot(self.values, self.probabilities))
        return v


def stream(seed: int, name: str) -> np.random.Generator:
    """A random generator for one named input: stable across processes and model composition."""
    digest = int.from_bytes(hashlib.sha256(name.encode("utf-8")).digest()[:8], "little")
    return np.random.default_rng([int(seed) & 0xFFFFFFFF, digest & 0xFFFFFFFF, digest >> 32])


def spearman_to_pearson(rho):
    return 2.0 * np.sin(np.pi * np.asarray(rho, dtype=float) / 6.0)


def check_correlation(matrix: np.ndarray, names: list[str]) -> list[str]:
    problems = []
    m = np.asarray(matrix, dtype=float)
    if m.shape != (len(names), len(names)):
        return [f"The correlation matrix is {m.shape[0]} by {m.shape[1]} for {len(names)} inputs."]
    if not np.allclose(m, m.T, atol=1e-12):
        problems.append("The correlation matrix is not symmetric.")
    if not np.allclose(np.diag(m), 1.0):
        problems.append("The correlation matrix must have 1 on its diagonal.")
    if np.any(np.abs(m) > 1):
        problems.append("A correlation is outside -1 to 1.")
    if not problems:
        eig = np.linalg.eigvalsh(spearman_to_pearson(m))
        if eig.min() < -1e-10:
            problems.append("The correlations cannot all hold at once (the matrix is not positive semi-definite): loosen the strongest ones.")
    return problems


def correlated_scores(n: int, target_rank_corr: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Normal scores (n, k) whose correlation equals the Pearson equivalent of the target rank
    correlation exactly in the sample (Iman and Conover 1982, with the sample-correlation correction)."""
    k = target_rank_corr.shape[0]
    target = spearman_to_pearson(target_rank_corr)
    np.fill_diagonal(target, 1.0)
    jitter = 0.0
    for _ in range(6):
        try:
            L = np.linalg.cholesky(target + jitter * np.eye(k))
            break
        except np.linalg.LinAlgError:
            jitter = 1e-10 if jitter == 0 else jitter * 100
    else:  # pragma: no cover - check_correlation rejects these first
        raise ValueError("correlation matrix is not positive semi-definite")
    # van der Waerden scores, shuffled independently per column
    base = norm_ppf((np.arange(1, n + 1)) / (n + 1))
    z = np.column_stack([rng.permutation(base) for _ in range(k)])
    sample = np.corrcoef(z, rowvar=False)
    try:
        q = np.linalg.cholesky(sample)
        z = z @ np.linalg.inv(q).T
    except np.linalg.LinAlgError:
        pass
    return z @ L.T


def arrange(draws: np.ndarray, scores: np.ndarray) -> np.ndarray:
    """Re-order independent draws (n,) or (n, G) so their ranks follow `scores` (n,)."""
    order = np.argsort(np.argsort(scores, kind="stable"), kind="stable")
    if draws.ndim == 1:
        return np.sort(draws)[order]
    return np.sort(draws, axis=0)[order]


def draw_inputs(dists: dict[str, Dist], n: int, seed: int, correlations: dict | None = None) -> tuple[dict[str, np.ndarray], dict]:
    """Draw every uncertain input. Returns ({name: draws (n,) or (n, G)}, report).

    `correlations` is {"names": [...], "matrix": [[...]]} with target rank correlations. Inputs with
    several groups are comonotonic across their groups (one rank order for all groups), which is
    stated in the report.
    """
    out: dict[str, np.ndarray] = {}
    report: dict = {"seed": seed, "runs": n, "method": "independent streams per input; Iman-Conover rank correlation", "clipped": {}, "achieved_rank_correlation": None}
    corr_names = list((correlations or {}).get("names") or [])
    scores: dict[str, np.ndarray] = {}
    if corr_names:
        matrix = np.asarray(correlations["matrix"], dtype=float)
        z = correlated_scores(n, matrix, stream(seed, "corr:" + "|".join(sorted(corr_names))))
        for j, nm in enumerate(corr_names):
            scores[nm] = z[:, j]
    for name in sorted(dists):
        d = dists[name]
        if d.kind == "point":
            continue
        rng = stream(seed, name)
        raw = d.sample(n, rng)
        sc = scores.get(name)
        if sc is None and raw.ndim > 1:
            sc = rng.permutation(n).astype(float)
        if sc is not None:
            raw = arrange(raw, sc)
        if d.bounds is not None:
            lo, hi = d.bounds
            below = raw < lo if lo is not None else np.zeros(raw.shape, bool)
            above = raw > hi if hi is not None else np.zeros(raw.shape, bool)
            share = float((below | above).mean())
            if share > 0:
                report["clipped"][name] = share
                raw = np.clip(raw, lo if lo is not None else -np.inf, hi if hi is not None else np.inf)
        out[name] = raw
    if corr_names and all(nm in out for nm in corr_names):
        cols = []
        for nm in corr_names:
            x = out[nm]
            cols.append(x if x.ndim == 1 else x[:, 0])
        ranks = np.column_stack([np.argsort(np.argsort(c)) for c in cols]).astype(float)
        report["achieved_rank_correlation"] = np.round(np.corrcoef(ranks, rowvar=False), 4).tolist()
        report["target_rank_correlation"] = np.asarray(correlations["matrix"], dtype=float).tolist()
        report["correlated"] = corr_names
    return out, report


# ------------------------------------------------------------------------------------------------
# summaries
# ------------------------------------------------------------------------------------------------

PERCENTILES = (5, 10, 25, 50, 75, 90, 95)


def summarise(y: np.ndarray, threshold: float = 0.0) -> dict:
    y = np.asarray(y, dtype=float)
    pct = np.percentile(y, PERCENTILES)
    out = {"runs": int(y.size), "mean": float(y.mean()), "sd": float(y.std(ddof=1)) if y.size > 1 else 0.0,
           "min": float(y.min()), "max": float(y.max())}
    out.update({f"p{p}": float(v) for p, v in zip(PERCENTILES, pct)})
    out["probability_positive"] = float((y > threshold).mean())
    return out


def convergence(y: np.ndarray, batches: int = 10, tolerance: float = 0.01) -> dict:
    """Batch-means check: the standard error of each statistic against 1 per cent of the P10 to P90
    width (and one percentage point for the probability of a positive result)."""
    y = np.asarray(y, dtype=float)
    n = y.size
    if n < batches * 50:
        return {"converged": False, "reason": f"{n} runs are too few to check convergence; use at least {batches * 50}.", "runs": n}
    parts = np.array_split(y, batches)
    width = float(np.percentile(y, 90) - np.percentile(y, 10)) or max(abs(float(y.mean())), 1e-12)
    stats = {
        "mean": [p.mean() for p in parts],
        "p10": [np.percentile(p, 10) for p in parts],
        "p50": [np.percentile(p, 50) for p in parts],
        "p90": [np.percentile(p, 90) for p in parts],
        "probability_positive": [(p > 0).mean() for p in parts],
    }
    se = {k: float(np.std(v, ddof=1) / math.sqrt(batches)) for k, v in stats.items()}
    limits = {k: tolerance * width for k in ("mean", "p10", "p50", "p90")}
    limits["probability_positive"] = 0.01
    ok = {k: se[k] <= limits[k] for k in se}
    suggested = n
    worst = max(se[k] / limits[k] for k in se if limits[k] > 0)
    if worst > 1:
        suggested = int(math.ceil(n * worst ** 2 / 1000.0) * 1000)
    return {"converged": all(ok.values()), "runs": n, "batches": batches, "standard_errors": se, "limits": limits,
            "passed": ok, "suggested_runs": suggested,
            "rule": "standard error of the mean and of P10, P50, P90 within 1 per cent of the P10 to P90 width; of the probability within one percentage point"}
