"""Station samples for the model, and leakage-safe data splits."""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd
import xarray as xr

from .grid import cell_index


@dataclass
class Samples:
    """Targets by station-day, with the location of each sample in the predictor cube."""

    y: np.ndarray          # (n, targets), NaN where not measured
    info: pd.DataFrame     # station_id, date, lat, lon, t, row, col
    targets: list[str]


def build_cube(ds: xr.Dataset, variables: list[str]) -> np.ndarray:
    """Predictors as (channel, time, lat, lon) float32."""
    missing = [v for v in variables if v not in ds]
    if missing:
        raise KeyError(f"predictors missing from dataset: {missing}")
    return np.stack([ds[v].transpose("time", "lat", "lon").values for v in variables]).astype("f4")


def build_samples(
    ds: xr.Dataset, stations: pd.DataFrame, daily: pd.DataFrame, targets: list[str], grid: dict,
    sequence_days: int,
) -> Samples:
    """Match station-days to grid cells, keeping days with a full history in ``ds``."""
    times = pd.DatetimeIndex(ds.time.values)
    if len(times) > 1 and not (np.diff(times.values) == np.timedelta64(1, "D")).all():
        raise ValueError("dataset days must be consecutive")
    info = daily.merge(stations[["station_id", "lat", "lon"]], on="station_id", validate="m:1")
    info["t"] = times.get_indexer(pd.DatetimeIndex(info["date"]))
    info["row"], info["col"], inside = cell_index(info["lat"], info["lon"], grid)
    keep = inside & (info["t"] >= sequence_days - 1) & info[targets].notna().any(axis=1)
    info = info[keep].reset_index(drop=True)
    y = info[targets].to_numpy("f4")
    return Samples(y, info[["station_id", "date", "lat", "lon", "t", "row", "col"]], list(targets))


def gather(cube: np.ndarray, t, row, col, sequence_days: int, patch: int) -> np.ndarray:
    """Predictor sequences (n, days, channels, patch, patch); cells off the grid are NaN."""
    half = patch // 2
    t, row, col = (np.asarray(a)[:, None, None, None] for a in (t, row, col))
    days = np.arange(-sequence_days + 1, 1)[None, :, None, None]
    offset = np.arange(-half, half + 1)
    r, c = row + offset[None, None, :, None], col + offset[None, None, None, :]
    ok = (r >= 0) & (r < cube.shape[2]) & (c >= 0) & (c < cube.shape[3])
    out = cube[:, t + days, np.clip(r, 0, cube.shape[2] - 1), np.clip(c, 0, cube.shape[3] - 1)]
    return np.moveaxis(np.where(ok, out, np.nan), 0, 2).astype("f4")


def spatial_block_folds(lat, lon, block_degrees: float, folds: int, seed: int) -> np.ndarray:
    """Fold number for each point; points in one block always share a fold."""
    keys = np.stack([np.floor(np.asarray(a, float) / block_degrees) for a in (lat, lon)], axis=1)
    blocks, member, size = np.unique(keys, axis=0, return_inverse=True, return_counts=True)
    if len(blocks) < folds:
        raise ValueError(f"only {len(blocks)} spatial blocks for {folds} folds")
    order = np.random.default_rng(seed).permutation(len(blocks))
    order = order[np.argsort(-size[order], kind="stable")]
    load, fold_of = np.zeros(folds), np.empty(len(blocks), int)
    for block in order:  # largest block first, into the emptiest fold
        fold_of[block] = load.argmin()
        load[fold_of[block]] += size[block]
    return fold_of[member.ravel()]
