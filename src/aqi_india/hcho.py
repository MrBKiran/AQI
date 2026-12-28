"""HCHO hotspots, burning periods, fire-HCHO association and transport."""

from __future__ import annotations

import numpy as np
import pandas as pd
import xarray as xr
from scipy import ndimage, stats

MOL_M2_TO_MOLEC_CM2 = 6.02214076e19
METRES_PER_DEGREE = 111_195.0


def clean(column: xr.DataArray, min_valid: float = -0.001) -> xr.DataArray:
    """Drop extreme negatives only: small negatives are noise, and removing them biases means."""
    return column.where(column >= min_valid)


def composite(column: xr.DataArray, min_valid_days: int) -> xr.DataArray:
    """Time mean where a cell has enough valid days."""
    return column.mean("time").where(column.notnull().sum("time") >= min_valid_days)


def burning_periods(
    daily_fires: pd.Series, quantile: float = 0.75, smooth_days: int = 7, min_days: int = 10,
) -> pd.DataFrame:
    """Runs of days whose smoothed fire count is above ``quantile`` of the whole series."""
    smooth = daily_fires.rolling(smooth_days, center=True, min_periods=1).mean()
    active = (smooth > smooth.quantile(quantile)) & (smooth > 0)
    run = (active != active.shift()).cumsum()
    rows = [
        {"start": g.index[0], "end": g.index[-1], "days": len(g),
         "fires": daily_fires[g.index].sum()}
        for _, g in active.groupby(run) if g.iloc[0] and len(g) >= min_days
    ]
    return pd.DataFrame(rows, columns=["start", "end", "days", "fires"])


def getis_ord(field: xr.DataArray, radius: int) -> xr.DataArray:
    """Getis-Ord Gi* z-score with binary weights in a (2 radius + 1) square, ignoring NaN."""
    x = field.values.astype(float)
    ok = np.isfinite(x)
    n = ok.sum()
    if n < 3 or np.nanstd(x) == 0:
        return xr.full_like(field, np.nan, dtype=float)
    mean, std = x[ok].mean(), x[ok].std()
    kernel = np.ones((2 * radius + 1,) * 2)
    w = ndimage.convolve(ok.astype(float), kernel, mode="constant")
    total = ndimage.convolve(np.where(ok, x, 0.0), kernel, mode="constant")
    spread = std * np.sqrt(np.maximum(n * w - w**2, 0) / (n - 1))
    with np.errstate(divide="ignore", invalid="ignore"):
        z = (total - mean * w) / spread
    return field.copy(data=np.where(ok & (spread > 0), z, np.nan))


def fdr_threshold(p: np.ndarray, alpha: float) -> float:
    """Benjamini-Hochberg cut-off: the largest p-value to accept, or 0 for none."""
    p = np.sort(p[np.isfinite(p)])
    passed = p <= alpha * np.arange(1, len(p) + 1) / max(len(p), 1)
    return float(p[passed].max()) if passed.any() else 0.0


def hotspots(
    field: xr.DataArray, quantile: float, radius: int, alpha: float, min_cells: int,
) -> tuple[xr.DataArray, xr.DataArray]:
    """Clusters that are both high (above ``quantile``) and spatially significant (Gi*, FDR).

    Returns integer labels (0 = none) and the Gi* z-scores.
    """
    z = getis_ord(field, radius)
    p = stats.norm.sf(z.values)
    mask = (field.values >= np.nanquantile(field.values, quantile)) & (p <= fdr_threshold(p, alpha))
    labels, count = ndimage.label(mask, structure=np.ones((3, 3)))
    size = np.bincount(labels.ravel(), minlength=count + 1)
    keep = size >= min_cells
    keep[0] = False
    renumber = np.where(keep, np.cumsum(keep), 0)
    return field.copy(data=renumber[labels]), z


def hotspot_table(
    labels: xr.DataArray, field: xr.DataArray, fires: xr.DataArray, regions: xr.DataArray,
) -> pd.DataFrame:
    """One row per hotspot: place, size, strength, fires inside and dominant region."""
    lon2, lat2 = np.meshgrid(labels.lon, labels.lat)
    res = float(labels.lat[1] - labels.lat[0])
    area = (res * METRES_PER_DEGREE / 1000) ** 2 * np.cos(np.radians(lat2))
    rows = []
    for k in range(1, int(labels.max()) + 1):
        m = labels.values == k
        names = pd.Series(regions.values[m]).replace("", "other")
        rows.append({
            "hotspot": k, "lat": lat2[m].mean(), "lon": lon2[m].mean(), "area_km2": area[m].sum(),
            "mean": float(field.values[m].mean()), "max": float(field.values[m].max()),
            "fires": float(fires.values[m].sum()), "region": names.mode()[0],
        })
    columns = ["hotspot", "lat", "lon", "area_km2", "mean", "max", "fires", "region"]
    return pd.DataFrame(rows, columns=columns)


def region_series(ds: xr.DataArray, regions: xr.DataArray, name: str, how: str) -> pd.Series:
    """Daily regional ``mean`` or ``sum``."""
    return getattr(ds.where(regions == name), how)(("lat", "lon")).to_series()


def covered_mean(column: xr.DataArray, regions: xr.DataArray, name: str,
                 min_coverage: float) -> pd.Series:
    """Daily regional mean, missing on days when cloud leaves too few cells to stand for the region.

    Coverage is the share of the region's cells with data on at least one day.
    """
    inside = column.where(regions == name)
    count = inside.notnull().sum(("lat", "lon"))
    usable = int(inside.notnull().any("time").sum())
    return inside.mean(("lat", "lon")).where(count >= min_coverage * max(usable, 1)).to_series()


def lagged_correlation(
    fires: pd.Series, hcho: pd.Series, max_lag: int = 5, detrend_days: int = 31,
    block_days: int = 10, samples: int = 500, seed: int = 0, days: pd.DatetimeIndex | None = None,
) -> pd.DataFrame:
    """Spearman correlation of fire and HCHO anomalies, HCHO following by 0..max_lag days.

    Both series lose their running mean first, as a shared seasonal cycle alone would correlate.
    ``days`` limits the comparison to those fire days, normally the burning periods: in the rest
    of the year fires are near zero and only add HCHO noise. The 95 % interval is from a circular
    block bootstrap, which respects autocorrelation; it is rough for a single 30-day season.
    """
    rng = np.random.default_rng(seed)

    def anomaly(s):
        return s - s.rolling(detrend_days, center=True, min_periods=detrend_days // 2).mean()

    a, b = anomaly(np.log1p(fires)), anomaly(hcho)
    rows = []
    for lag in range(max_lag + 1):
        pair = pd.concat([a, b.shift(-lag)], axis=1).dropna()
        if days is not None:
            pair = pair[pair.index.isin(days)]
        pair = pair.to_numpy()
        row = {"lag_days": lag, "n": len(pair), "rho": np.nan, "low": np.nan, "high": np.nan}
        if len(pair) >= 2 * block_days:
            row["rho"] = stats.spearmanr(*pair.T).statistic
            starts = rng.integers(0, len(pair), (samples, int(np.ceil(len(pair) / block_days))))
            boot = [
                stats.spearmanr(
                    *pair[(s[:, None] + np.arange(block_days)).ravel() % len(pair)].T).statistic
                for s in starts
            ]
            row["low"], row["high"] = np.nanquantile(boot, [0.025, 0.975])
        rows.append(row)
    return pd.DataFrame(rows)


def trajectories(
    u: xr.DataArray, v: xr.DataArray, lat, lon, start, hours: int, step_hours: float = 1.0,
) -> pd.DataFrame:
    """Horizontal trajectories on one wind level; negative ``hours`` run backwards.

    Second-order steps with bilinear winds, held constant within a day. There is no vertical
    motion, mixing or chemistry, so these show direction and reach, not source strength.
    A particle stops when it leaves the wind field.
    """
    winds = [w.transpose("time", "lat", "lon") for w in (u, v)]
    t0 = pd.Timestamp(u.time.values[0])
    lat0, lon0 = float(u.lat[0]), float(u.lon[0])
    dlat, dlon = float(u.lat[1] - u.lat[0]), float(u.lon[1] - u.lon[0])

    def wind(la, lo, day):
        if not 0 <= day < u.sizes["time"]:
            return np.full((2, len(la)), np.nan)
        at = [(la - lat0) / dlat, (lo - lon0) / dlon]
        return np.array([
            ndimage.map_coordinates(w.values[day].astype(float), at, order=1, cval=np.nan)
            for w in winds
        ])

    def move(la, lo, uv, seconds):
        return (la + uv[1] * seconds / METRES_PER_DEGREE,
                lo + uv[0] * seconds / (METRES_PER_DEGREE * np.cos(np.radians(la))))

    la, lo = np.atleast_1d(lat).astype(float), np.atleast_1d(lon).astype(float)
    sign = np.sign(hours)
    seconds = sign * step_hours * 3600
    begin = pd.Timestamp(start)
    records = [pd.DataFrame({"particle": np.arange(len(la)), "hour": 0.0, "lat": la, "lon": lo})]
    for i in range(int(abs(hours) / step_hours)):
        mid = begin + pd.Timedelta(hours=float(sign * (i + 0.5) * step_hours))
        day = (mid.normalize() - t0).days
        half = move(la, lo, wind(la, lo, day), seconds / 2)
        la, lo = move(la, lo, wind(*half, day), seconds)
        records.append(pd.DataFrame({"particle": np.arange(len(la)),
                                     "hour": float(sign * (i + 1) * step_hours),
                                     "lat": la, "lon": lo}))
    return pd.concat(records, ignore_index=True).dropna().reset_index(drop=True)


def upwind_fires(path: pd.DataFrame, fires: xr.DataArray, start, radius_deg: float = 0.5) -> float:
    """Fires met along a back-trajectory: detections near the path on the day it passed."""
    begin, total = pd.Timestamp(start), 0.0
    day = [(begin + pd.Timedelta(hours=float(h))).normalize() for h in path["hour"]]
    for date, part in path.groupby(day):
        if date not in fires.indexes["time"]:
            continue
        lat2, lon2 = fires.lat.values[:, None, None], fires.lon.values[None, :, None]
        near = ((lat2 - part.lat.values) ** 2 + (lon2 - part.lon.values) ** 2) <= radius_deg**2
        total += float(fires.sel(time=date).values[near.any(-1)].sum())
    return total
