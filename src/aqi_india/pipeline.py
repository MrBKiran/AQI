"""The two analyses, from prepared data to tables and figures."""

from __future__ import annotations

from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr

from . import hcho, plots
from .aqi import aqi_from_concentrations
from .features import build_cube, build_samples
from .grid import region_mask
from .metrics import regression_metrics
from .train import (
    Fitted,
    _positions,
    cross_validate,
    fit,
    forest_baseline,
    predict_map,
    save,
    score_table,
)


def _save(fig, path: Path) -> None:
    fig.savefig(path)
    plt.close(fig)


def _aqi(samples, values):
    return aqi_from_concentrations(dict(zip(samples.targets, values.T, strict=True)))


def run_aqi(ds, stations, daily, grid: dict, cfg: dict, out: str | Path) -> pd.DataFrame:
    """Cross-validate, test on the hold-out period, then fit and save the mapping model.

    Writes ``scores.csv``, ``model.pt`` and a validation figure. Returns the scores.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    synthetic = ds.attrs.get("synthetic") == "true"
    variables = cfg["features"]["satellite"] + cfg["features"]["meteorology"]
    model_cfg, seed = cfg["model"], cfg["seed"]
    cube = build_cube(ds, variables)
    samples = build_samples(ds, stations, daily, cfg["targets"], grid, model_cfg["sequence_days"])
    dates = samples.info["date"]
    holdout = pd.Timestamp(cfg["validation"]["holdout_start"])

    cv, pred, idx = cross_validate(cube, samples, cfg, seed, last_date=holdout)
    tables = [cv.assign(split="spatial_block_cv")]
    observed, predicted = _aqi(samples, samples.y[idx]), _aqi(
        samples, np.where(np.isfinite(samples.y[idx]), pred["cnn_lstm"][idx], np.nan))
    _save(plots.validation_scatter(observed, predicted, regression_metrics(observed, predicted),
                                   "AQI", synthetic), out / "validation_aqi.png")

    # Early stopping uses the last tenth of the days before the hold-out.
    before = np.flatnonzero(dates < holdout)
    days = np.sort(dates.iloc[before].unique())
    cut = days[int(0.9 * len(days))]
    train, stop = before[dates.iloc[before] < cut], before[dates.iloc[before] >= cut]
    test = np.flatnonzero(dates >= holdout)
    fitted = fit(cube, samples, train, stop, model_cfg, seed)
    if len(test):
        tables.append(score_table(samples, test, {
            "cnn_lstm": fitted.predict(cube, *_positions(samples.info, test)),
            "random_forest": forest_baseline(cube, samples, train, test, seed),
            "training_mean": np.tile(np.nanmean(samples.y[train], axis=0), (len(test), 1)),
        }).assign(split="temporal_holdout"))
    save(fitted, out / "model.pt", variables, samples.targets, model_cfg)
    scores = pd.concat(tables, ignore_index=True)
    scores = scores[["split", "model", "target", "n", "rmse", "mae", "bias", "r", "r2"]]
    scores.to_csv(out / "scores.csv", index=False)
    return scores


def map_aqi(fitted: Fitted, ds, variables, targets, date, out, mask=None, boundary=None):
    """Predict one day everywhere and write the AQI map as NetCDF and PNG."""
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    date = pd.Timestamp(date)
    t = ds.indexes["time"].get_loc(date)
    if t < fitted.sequence_days - 1:
        raise ValueError(f"{date:%F} has less than {fitted.sequence_days} days of history")
    window = ds.isel(time=slice(t - fitted.sequence_days + 1, t + 1))
    conc = predict_map(fitted, build_cube(window, variables), fitted.sequence_days - 1)
    dims, coords = ("lat", "lon"), {"lat": ds.lat, "lon": ds.lon}
    maps = xr.Dataset({p: (dims, c) for p, c in zip(targets, conc, strict=True)}, coords=coords)
    maps["aqi"] = (dims, aqi_from_concentrations({p: maps[p].values for p in targets}))
    if mask is not None:
        maps = maps.where(mask)
    maps.attrs.update(date=f"{date:%F}", **{k: v for k, v in ds.attrs.items() if k == "synthetic"})
    maps.to_netcdf(out / f"aqi_{date:%Y%m%d}.nc")
    synthetic = ds.attrs.get("synthetic") == "true"
    _save(plots.aqi_map(maps["aqi"], f"Surface AQI, {date:%-d %B %Y}", boundary, synthetic),
          out / f"aqi_{date:%Y%m%d}.png")
    return maps


def run_hcho(ds, cfg: dict, out: str | Path, boundary=None) -> dict[str, pd.DataFrame]:
    """HCHO analysis for each region: periods, fire association, hotspots and transport.

    ``ds`` needs ``hcho_col``, ``fire_count``, ``u100`` and ``v100``.
    """
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    synthetic = ds.attrs.get("synthetic") == "true"
    h = cfg["hcho"]
    column = hcho.clean(ds["hcho_col"], h["min_valid_mol_m2"]) * hcho.MOL_M2_TO_MOLEC_CM2 / 1e15
    regions = region_mask(ds.lat.values, ds.lon.values, cfg["regions"])
    periods, links, spots, transport = [], [], [], []
    for name in cfg["regions"]:
        fires = hcho.region_series(ds["fire_count"], regions, name, "sum")
        if fires.sum() == 0:
            continue
        found = hcho.burning_periods(fires, cfg["fires"]["season_quantile"],
                                     cfg["fires"]["season_smooth_days"],
                                     cfg["fires"]["season_min_days"])
        series = hcho.covered_mean(column, regions, name, h["min_region_coverage"])
        periods.append(found.assign(region=name))
        if len(found):
            burning = pd.DatetimeIndex(np.concatenate(
                [pd.date_range(p.start, p.end) for p in found.itertuples()]))
            # The burning periods are the main test. All days are a second look, and the only one
            # possible when a single season is too short for the first.
            for label, days in (("burning", burning), ("all", None)):
                links.append(hcho.lagged_correlation(fires, series, days=days, seed=cfg["seed"])
                             .assign(region=name, days=label))
            title = f"Fires and HCHO, {plots.region_label(name)}"
            _save(plots.fire_hcho_series(fires, series, found, title, synthetic),
                  out / f"series_{name}.png")
    if not links:
        raise ValueError("no burning period in any configured region")
    periods = pd.concat(periods, ignore_index=True)

    for p in periods.itertuples():
        window = dict(time=slice(p.start, p.end))
        field = hcho.composite(column.sel(window), h["min_valid_days"])
        if not field.notnull().any():
            continue
        labels, _ = hcho.hotspots(field, h["hotspot_quantile"], h["gi_radius_cells"],
                                  h["fdr_alpha"], h["min_cluster_cells"])
        fires = ds["fire_count"].sel(window).sum("time")
        table = hcho.hotspot_table(labels, field, fires, regions)
        tag = {"burning_region": p.region, "start": p.start, "end": p.end}
        spots.append(table.assign(**tag))
        # Where did the air over each hotspot come from? One 48 h path per day at 13:30 IST,
        # the satellite's overpass time.
        paths = []
        for s in table.itertuples():
            for day in pd.date_range(p.start, p.end):
                start = day + pd.Timedelta(hours=13.5)
                path = hcho.trajectories(ds["u100"], ds["v100"], s.lat, s.lon, start, hours=-48)
                path["particle"] = len(paths)
                paths.append(path)
                transport.append({"hotspot": s.hotspot, "date": day, **tag,
                                  "upwind_fires": hcho.upwind_fires(path, ds["fire_count"], start)})
        wind = tuple(ds[c].sel(window).mean("time") for c in ("u100", "v100"))
        shown = pd.concat(paths[:: max(1, len(paths) // 12)]) if paths else None
        title = f"HCHO, {p.start:%-d %b} to {p.end:%-d %b %Y} ({plots.region_label(p.region)})"
        _save(plots.field_map(field, title, "Tropospheric HCHO (10¹⁵ molec/cm²)", boundary, labels,
                              wind, shown, synthetic),
              out / f"hotspots_{p.region}_{p.start:%Y%m%d}.png")
    result = {
        "periods": periods, "fire_hcho_lags": pd.concat(links, ignore_index=True),
        "hotspots": pd.concat(spots, ignore_index=True) if spots else pd.DataFrame(),
        "transport": pd.DataFrame(transport),
    }
    for name, table in result.items():
        table.to_csv(out / f"{name}.csv", index=False)
    return result
