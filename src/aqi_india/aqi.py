"""India's National Air Quality Index (CPCB, 2014).

Units are ug/m3, except CO in mg/m3. CO and O3 use the daily maximum 8 h mean, the rest the
24 h mean. Category breakpoints are from CPCB (2014); see docs/methods.md for sources.
"""

from __future__ import annotations

import numpy as np
import pandas as pd

INDEX_KNOTS = np.array([0, 50, 100, 200, 300, 400, 500], float)

# Concentrations at each index knot. The published table leaves "Severe" open-ended. The last
# value in each row is the closing point commonly used to interpolate 401-500; it is a convention
# and not part of the published table, and it never changes the category.
BREAKPOINTS: dict[str, list[float]] = {
    "pm25": [0, 30, 60, 90, 120, 250, 380],
    "pm10": [0, 50, 100, 250, 350, 430, 510],
    "no2": [0, 40, 80, 180, 280, 400, 520],
    "so2": [0, 40, 80, 380, 800, 1600, 2400],
    "co": [0, 1, 2, 10, 17, 34, 51],
    "o3": [0, 50, 100, 168, 208, 748, 1287],
    "nh3": [0, 200, 400, 800, 1200, 1800, 2400],
}
CATEGORIES = ["Good", "Satisfactory", "Moderate", "Poor", "Very Poor", "Severe"]
CATEGORY_EDGES = [0, 50, 100, 200, 300, 400, 500]
EIGHT_HOUR = ("co", "o3")
MIN_HOURS_24H = 16
MIN_HOURS_8H = 6  # our choice (75 %), CPCB's own 8 h completeness rule was not found
MIN_POLLUTANTS = 3


def sub_index(pollutant: str, concentration):
    """Piecewise-linear sub-index, capped at 500. Negative or missing input gives NaN."""
    c = np.asarray(concentration, float)
    out = np.interp(c, BREAKPOINTS[pollutant], INDEX_KNOTS)
    return np.where(np.isfinite(c) & (c >= 0), out, np.nan)


def aqi_from_concentrations(conc: dict, require_minimum: bool = True):
    """AQI as the worst sub-index over pollutants, for arrays of any shared shape.

    With ``require_minimum``, AQI needs three pollutants including PM2.5 or PM10, as CPCB does.
    """
    subs = {p: sub_index(p, v) for p, v in conc.items() if p in BREAKPOINTS}
    if not subs:
        raise ValueError("no AQI pollutants given")
    stack = np.stack(np.broadcast_arrays(*subs.values()))
    valid = np.isfinite(stack)
    out = np.where(valid.any(0), np.where(valid, stack, -np.inf).max(0), np.nan)
    if require_minimum:
        names = list(subs)
        pm = [valid[names.index(p)] for p in ("pm25", "pm10") if p in names]
        has_pm = np.any(pm, axis=0) if pm else np.zeros(out.shape, bool)
        out = np.where((valid.sum(0) >= MIN_POLLUTANTS) & has_pm, out, np.nan)
    return out


def category(aqi) -> np.ndarray:
    """Category names for AQI values, rounded to integers first as CPCB reports them."""
    a = np.round(np.asarray(aqi, float))
    idx = np.searchsorted(CATEGORY_EDGES[1:-1], a, side="left")
    names = np.array(CATEGORIES, dtype=object)[idx]
    return np.where(np.isfinite(a), names, None)


def daily_from_hourly(hourly: pd.DataFrame) -> pd.DataFrame:
    """Daily AQI-ready concentrations from hourly station data.

    ``hourly`` has ``station_id``, ``time`` (naive IST, start of the hour) and pollutant columns.
    An 8 h window belongs to the day on which it ends.
    """
    pollutants = [p for p in BREAKPOINTS if p in hourly.columns]
    frames = []
    for station, group in hourly.groupby("station_id"):
        g = group.groupby("time")[pollutants].mean()
        g = g.reindex(pd.date_range(g.index.min().normalize(),
                                    g.index.max().normalize() + pd.Timedelta(hours=23), freq="h"))
        day = g.index.normalize()
        out = {}
        for p in pollutants:
            if p in EIGHT_HOUR:
                out[p] = g[p].rolling(8, min_periods=MIN_HOURS_8H).mean().groupby(day).max()
            else:
                n = g[p].groupby(day).count()
                out[p] = g[p].groupby(day).mean().where(n >= MIN_HOURS_24H)
        frame = pd.DataFrame(out).rename_axis("date").reset_index()
        frame.insert(0, "station_id", station)
        frames.append(frame)
    if not frames:
        return pd.DataFrame(columns=["station_id", "date", *pollutants])
    daily = pd.concat(frames, ignore_index=True)
    return daily.dropna(subset=pollutants, how="all").reset_index(drop=True)
