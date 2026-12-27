"""SYNTHETIC data for tests and demonstrations. Never report results from it as findings.

The fields are random but physically plausible, with known answers planted in them: PM2.5 rises
with AOD and falls with boundary layer height, and HCHO rises on and after fire days downwind of
two burning areas. That lets the pipeline be checked end to end without any account.
"""

from __future__ import annotations

import numpy as np
import pandas as pd
import xarray as xr
from scipy.ndimage import gaussian_filter, shift

from ..grid import make_grid

GRID = {"west": 72.0, "east": 88.0, "south": 20.0, "north": 33.0, "resolution": 0.5}
BURN_CENTRES = {"igp_northwest": (30.5, 75.5), "central_forest": (22.0, 80.0)}


def fields(days: int = 120, seed: int = 0, grid: dict | None = None) -> xr.Dataset:
    """Daily gridded predictors, HCHO and fire counts."""
    rng = np.random.default_rng(seed)
    grid = grid or GRID
    lat, lon = make_grid(grid)
    time = pd.date_range("2020-09-15", periods=days)
    shape = (days, len(lat), len(lon))

    def smooth(sigma=(1.5, 2, 2)):
        noise = gaussian_filter(rng.standard_normal(shape), sigma)
        return noise / noise.std()

    season = np.linspace(0, 1, days)[:, None, None]
    burning = np.exp(-(((np.arange(days) - days * 0.45) / (days * 0.1)) ** 2))[:, None, None]
    lat2, lon2 = lat[None, :, None], lon[None, None, :]
    rate = sum(
        # Burning comes in episodes, so each day at each centre gets its own strength.
        10 * rng.lognormal(0, 0.8, (days, 1, 1))
        * np.exp(-((lat2 - la) ** 2 + (lon2 - lo) ** 2) / 1.5)
        for la, lo in BURN_CENTRES.values()
    ) * burning
    fire = rng.poisson(rate).astype(float)
    u10, v10 = 2.5 + 0.8 * smooth(), -1.5 + 0.8 * smooth()
    # Smoke: today's emissions plus half of yesterday's plume, moved downwind (south-east).
    smoke, plume = np.zeros(shape), np.zeros(shape[1:])
    for t in range(days):
        plume = 0.5 * shift(plume, (-1, 1.5), order=1) + gaussian_filter(fire[t], 0.8)
        smoke[t] = plume
    ds = {
        "aod": 0.45 + 0.12 * smooth() + 0.04 * smoke + 0.2 * season,
        "no2_col": 6e-5 * np.exp(0.4 * smooth()),
        "so2_col": 8e-5 * np.exp(0.5 * smooth()),
        "co_col": 0.035 + 0.004 * smooth() + 0.001 * smoke,
        "o3_col": 0.122 + 0.004 * smooth(),
        "t2m": 302 - 12 * season + 2 * smooth(),
        "d2m": 293 - 10 * season + 2 * smooth(),
        "u10": u10, "v10": v10, "u100": 1.6 * u10, "v100": 1.6 * v10,
        "sp": 97000 + 400 * smooth(),
        "tp": np.maximum(0, 0.002 * smooth() - 0.002),
        "pblh": np.clip(1100 - 600 * season + 200 * smooth(), 150, None),
        "hcho_col": 1.2e-4 + 1.5e-5 * smooth() + 1.2e-5 * smoke + 2e-5 * rng.standard_normal(shape),
        "fire_count": fire,
    }
    # Clouds hide satellite retrievals but not reanalysis.
    cloudy = smooth((0.5, 1.5, 1.5)) > 0.9
    for name in ("aod", "no2_col", "so2_col", "co_col", "o3_col", "hcho_col"):
        ds[name] = np.where(cloudy, np.nan, np.maximum(ds[name], 0.0))
    out = xr.Dataset(
        {k: (("time", "lat", "lon"), v.astype("float32")) for k, v in ds.items()},
        coords={"time": time, "lat": lat, "lon": lon}, attrs={"synthetic": "true"},
    )
    return out


def stations(ds: xr.Dataset, n: int = 60, seed: int = 0) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Station metadata and daily concentrations consistent with ``fields``."""
    rng = np.random.default_rng(seed + 1)
    meta = pd.DataFrame({
        "station_id": np.arange(n),
        "lat": rng.uniform(ds.lat.min() + 1, ds.lat.max() - 1, n),
        "lon": rng.uniform(ds.lon.min() + 1, ds.lon.max() - 1, n),
    })
    at = ds.interpolate_na("time", fill_value="extrapolate").sel(
        lat=xr.DataArray(meta.lat, dims="station"), lon=xr.DataArray(meta.lon, dims="station"),
        method="nearest",
    )
    pm25 = 130 * at.aod * (700 / at.pblh) ** 0.5
    truth = {
        "pm25": pm25, "pm10": 1.7 * pm25 + 15, "no2": 5e5 * at.no2_col,
        "so2": 1.5e5 * at.so2_col, "co": 30 * at.co_col, "o3": 3 * (at.t2m - 280),
    }
    noisy = {
        k: (("time", "station"),
            np.maximum(v.values * np.exp(0.12 * rng.standard_normal(v.shape)), 0))
        for k, v in truth.items()
    }
    daily = xr.Dataset(noisy, coords={"time": ds.time.values, "station": meta.station_id})
    frame = daily.to_dataframe().reset_index()
    frame = frame.rename(columns={"time": "date", "station": "station_id"})
    keep = rng.random(len(frame)) > 0.1  # stations drop out
    return meta, frame[keep].reset_index(drop=True)
