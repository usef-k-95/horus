"""Input-output multipliers, for context only.

    x = (I - A)^-1 f;  output multiplier of sector j = column sum j of the Leontief inverse

Caveats that travel with every result (`CAVEATS`): multipliers measure gross activity, not welfare;
they assume spare capacity, fixed prices and fixed technology, and ignore displacement, crowding out
and the cost of the funds spent. HM Treasury's Green Book (2026) says Keynesian multiplier effects
are not counted as social benefits, so these numbers never enter a net present value; they answer
"how much activity moves where", not "is it worth it".
"""

from __future__ import annotations

import numpy as np

CAVEATS = ["Gross activity, not net benefit: never add multiplier effects to a net present value.",
           "Assumes spare capacity, fixed prices and fixed input shares; the larger the change, the less this holds.",
           "Ignores displacement of other activity, crowding out and the cost of the public funds that pay for the stimulus.",
           "Coefficients are from the last published input-output table; structural change since then is not reflected."]


def leontief(a) -> np.ndarray:
    A = np.asarray(a, float)
    if A.ndim != 2 or A.shape[0] != A.shape[1]:
        raise ValueError("the technical coefficients matrix must be square")
    if np.any(A < 0) or np.any(A.sum(axis=0) >= 1):
        raise ValueError("each column of technical coefficients must be non-negative and sum to less than 1")
    return np.linalg.inv(np.eye(A.shape[0]) - A)


def output_multipliers(a) -> np.ndarray:
    return leontief(a).sum(axis=0)


def impact(a, final_demand_change, sectors: list[str] | None = None) -> dict:
    L = leontief(a)
    f = np.asarray(final_demand_change, float)
    x = L @ f
    names = sectors or [f"sector {i + 1}" for i in range(len(f))]
    return {"output_change": {n: float(v) for n, v in zip(names, x)}, "total": float(x.sum()), "direct": float(f.sum()),
            "multiplier": float(x.sum() / f.sum()) if f.sum() else None, "caveats": CAVEATS, "counted_in_npv": False}
