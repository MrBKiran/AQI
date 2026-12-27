"""Fit, validate and apply the surface pollutant model."""

from __future__ import annotations

import copy
from dataclasses import dataclass

import numpy as np
import pandas as pd
import torch
from sklearn.ensemble import RandomForestRegressor

from .aqi import aqi_from_concentrations
from .features import Samples, gather, spatial_block_folds
from .metrics import regression_metrics
from .models.cnn_lstm import CNNLSTM


@dataclass
class Fitted:
    """A trained network with the scaling learnt from its own training samples."""

    net: CNNLSTM
    x_mean: np.ndarray
    x_std: np.ndarray
    y_mean: np.ndarray
    y_std: np.ndarray
    sequence_days: int
    patch: int
    history: list[float]

    def predict(self, cube, t, row, col, batch: int = 1024) -> np.ndarray:
        """Concentrations for the given cube positions."""
        self.net.eval()
        out = []
        with torch.no_grad():
            for i in range(0, len(t), batch):
                s = slice(i, i + batch)
                x = gather(cube, t[s], row[s], col[s], self.sequence_days, self.patch)
                x = (x - self.x_mean) / self.x_std
                out.append(self.net(torch.from_numpy(x)).numpy())
        z = np.concatenate(out) * self.y_std + self.y_mean
        return np.maximum(np.expm1(z), 0)


def _positions(info: pd.DataFrame, idx) -> tuple[np.ndarray, ...]:
    return tuple(info[c].to_numpy()[idx] for c in ("t", "row", "col"))


def _input_scaling(cube, info, idx, seq, patch, rng, limit=5000):
    pick = rng.choice(idx, min(limit, len(idx)), replace=False)
    x = gather(cube, *_positions(info, pick), seq, patch)
    observed = np.isfinite(x).any((0, 1, 3, 4))
    if not observed.all():
        raise ValueError(f"predictor channels without data: {np.flatnonzero(~observed).tolist()}")
    mean = np.nanmean(x, axis=(0, 1, 3, 4)).reshape(1, 1, -1, 1, 1)
    std = np.nanstd(x, axis=(0, 1, 3, 4)).reshape(1, 1, -1, 1, 1)
    return mean.astype("f4"), np.where(std > 0, std, 1).astype("f4")


def fit(cube: np.ndarray, samples: Samples, train_idx, val_idx, cfg: dict, seed: int) -> Fitted:
    """Train with a masked Huber loss on log concentrations, stopping early on ``val_idx``."""
    torch.manual_seed(seed)
    rng = np.random.default_rng(seed)
    seq, patch = cfg["sequence_days"], cfg["patch_cells"]
    x_mean, x_std = _input_scaling(cube, samples.info, train_idx, seq, patch, rng)
    z = np.log1p(samples.y)
    if not np.isfinite(z[train_idx]).any(0).all():
        raise ValueError("a target has no training data")
    y_mean = np.nanmean(z[train_idx], axis=0)
    y_std = np.nanstd(z[train_idx], axis=0)
    z = ((z - y_mean) / np.where(y_std > 0, y_std, 1)).astype("f4")
    net = CNNLSTM(cube.shape[0], z.shape[1], cfg["cnn_channels"], cfg["lstm_hidden"],
                  cfg["dropout"])
    optimiser = torch.optim.AdamW(net.parameters(), cfg["learning_rate"],
                                  weight_decay=cfg["weight_decay"])

    def loss(idx):
        x = gather(cube, *_positions(samples.info, idx), seq, patch)
        predicted = net(torch.from_numpy((x - x_mean) / x_std))
        target = torch.from_numpy(z[idx])
        seen = torch.isfinite(target)
        return torch.nn.functional.huber_loss(predicted[seen], target[seen]), int(seen.sum())

    best, best_state, wait, history = np.inf, None, 0, []
    for _ in range(cfg["epochs"]):
        net.train()
        order = rng.permutation(train_idx)
        for i in range(0, len(order), cfg["batch_size"]):
            optimiser.zero_grad()
            value, _n = loss(order[i : i + cfg["batch_size"]])
            value.backward()
            torch.nn.utils.clip_grad_norm_(net.parameters(), 1.0)
            optimiser.step()
        net.eval()
        with torch.no_grad():
            parts = [loss(val_idx[i : i + 1024]) for i in range(0, len(val_idx), 1024)]
        score = sum(v.item() * n for v, n in parts) / sum(n for _, n in parts)
        history.append(score)
        if score < best:
            best, best_state, wait = score, copy.deepcopy(net.state_dict()), 0
        else:
            wait += 1
            if wait >= cfg["patience"]:
                break
    if best_state is None:
        raise RuntimeError("training diverged: validation loss was never finite")
    net.load_state_dict(best_state)
    y_std = np.where(y_std > 0, y_std, 1)
    return Fitted(net, x_mean, x_std, y_mean, y_std, seq, patch, history)


def save(fitted: Fitted, path, variables: list[str], targets: list[str], cfg: dict) -> None:
    """Save weights, scaling and the settings needed to rebuild the network."""
    arrays = {k: torch.from_numpy(np.asarray(getattr(fitted, k)))
              for k in ("x_mean", "x_std", "y_mean", "y_std")}
    torch.save({"state": fitted.net.state_dict(), "variables": variables, "targets": targets,
                "model": cfg, **arrays}, path)


def load(path) -> tuple[Fitted, list[str], list[str]]:
    """Load a model saved by :func:`save`; returns it with its variables and targets."""
    d = torch.load(path, weights_only=True)
    cfg = d["model"]
    net = CNNLSTM(len(d["variables"]), len(d["targets"]), cfg["cnn_channels"],
                  cfg["lstm_hidden"], cfg["dropout"])
    net.load_state_dict(d["state"])
    arrays = [d[k].numpy() for k in ("x_mean", "x_std", "y_mean", "y_std")]
    fitted = Fitted(net, *arrays, cfg["sequence_days"], cfg["patch_cells"], [])
    return fitted, d["variables"], d["targets"]


def forest_baseline(cube, samples: Samples, train_idx, test_idx, seed: int) -> np.ndarray:
    """Random forest on the target day's values in the station's own cell."""
    t, row, col = _positions(samples.info, slice(None))
    x = cube[:, t, row, col].T
    median = np.nanmedian(x[train_idx], axis=0)
    x = np.where(np.isfinite(x), x, np.nan_to_num(median))
    out = np.full((len(test_idx), samples.y.shape[1]), np.nan)
    for j in range(samples.y.shape[1]):
        use = train_idx[np.isfinite(samples.y[train_idx, j])]
        model = RandomForestRegressor(200, min_samples_leaf=3, max_features=0.5, n_jobs=-1,
                                      random_state=seed)
        out[:, j] = model.fit(x[use], samples.y[use, j]).predict(x[test_idx])
    return out


def score_table(samples: Samples, idx, predictions: dict[str, np.ndarray]) -> pd.DataFrame:
    """Metrics by model for each pollutant and for the AQI built from them."""
    rows = []
    observed = samples.y[idx]
    obs_aqi = aqi_from_concentrations(dict(zip(samples.targets, observed.T, strict=True)))
    for model, pred in predictions.items():
        for j, target in enumerate(samples.targets):
            rows.append({"model": model, "target": target,
                         **regression_metrics(observed[:, j], pred[:, j])})
        # Use the same pollutants as the observation, so both AQIs answer the same question.
        matched = np.where(np.isfinite(observed), pred, np.nan)
        pred_aqi = aqi_from_concentrations(dict(zip(samples.targets, matched.T, strict=True)))
        rows.append({"model": model, "target": "aqi", **regression_metrics(obs_aqi, pred_aqi)})
    return pd.DataFrame(rows)


def cross_validate(cube, samples: Samples, cfg: dict, seed: int, last_date=None):
    """Spatial-block cross-validation. Returns (scores, out-of-fold predictions, indices).

    Each test fold is unseen: early stopping uses the next fold, and scaling uses training data.
    ``last_date`` excludes that day and later, keeping the temporal hold-out untouched.
    """
    val = cfg["validation"]
    stations = samples.info.drop_duplicates("station_id")
    fold_of = pd.Series(
        spatial_block_folds(stations.lat, stations.lon, val["block_degrees"], val["folds"], seed),
        index=stations.station_id,
    )
    fold = samples.info["station_id"].map(fold_of).to_numpy()
    allowed = np.ones(len(fold), bool)
    if last_date is not None:
        allowed = (samples.info["date"] < pd.Timestamp(last_date)).to_numpy()
    names = ("cnn_lstm", "random_forest", "training_mean")
    pred = {n: np.full(samples.y.shape, np.nan) for n in names}
    for k in range(val["folds"]):
        test = np.flatnonzero(allowed & (fold == k))
        stop = np.flatnonzero(allowed & (fold == (k + 1) % val["folds"]))
        train = np.flatnonzero(allowed & (fold != k) & (fold != (k + 1) % val["folds"]))
        fitted = fit(cube, samples, train, stop, cfg["model"], seed + k)
        pred["cnn_lstm"][test] = fitted.predict(cube, *_positions(samples.info, test))
        pred["random_forest"][test] = forest_baseline(cube, samples, train, test, seed)
        pred["training_mean"][test] = np.nanmean(samples.y[train], axis=0)
    idx = np.flatnonzero(allowed)
    return score_table(samples, idx, {n: p[idx] for n, p in pred.items()}), pred, idx


def predict_map(fitted: Fitted, cube: np.ndarray, t: int) -> np.ndarray:
    """Concentrations on the whole grid for day index ``t``: (targets, lat, lon)."""
    nlat, nlon = cube.shape[2:]
    row, col = (a.ravel() for a in np.meshgrid(np.arange(nlat), np.arange(nlon), indexing="ij"))
    out = fitted.predict(cube, np.full(row.size, t), row, col)
    return out.T.reshape(-1, nlat, nlon)
