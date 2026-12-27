"""Validation statistics."""

from __future__ import annotations

import numpy as np


def regression_metrics(observed, predicted) -> dict[str, float]:
    """n, RMSE, MAE, mean bias, Pearson R and R2 over pairs where both values are finite."""
    o, p = np.asarray(observed, float).ravel(), np.asarray(predicted, float).ravel()
    ok = np.isfinite(o) & np.isfinite(p)
    o, p = o[ok], p[ok]
    if len(o) == 0:
        return {"n": 0, **{k: np.nan for k in ("rmse", "mae", "bias", "r", "r2")}}
    err = p - o
    varies = len(o) > 1 and o.std() > 0
    return {
        "n": len(o),
        "rmse": float(np.sqrt(np.mean(err**2))),
        "mae": float(np.mean(np.abs(err))),
        "bias": float(err.mean()),
        "r": float(np.corrcoef(o, p)[0, 1]) if varies and p.std() > 0 else np.nan,
        "r2": float(1 - np.sum(err**2) / np.sum((o - o.mean()) ** 2)) if varies else np.nan,
    }
