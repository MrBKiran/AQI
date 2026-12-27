"""The common analysis grid and lookups on it."""

from __future__ import annotations

import numpy as np
import pandas as pd
import xarray as xr

EARTH_RADIUS_KM = 6371.0


def make_grid(grid: dict) -> tuple[np.ndarray, np.ndarray]:
    """Return ascending (lat, lon) cell centres for a config ``grid`` block."""
    res = grid["resolution"]
    nlat = round((grid["north"] - grid["south"]) / res)
    nlon = round((grid["east"] - grid["west"]) / res)
    lat = grid["south"] + res * (np.arange(nlat) + 0.5)
    lon = grid["west"] + res * (np.arange(nlon) + 0.5)
    return np.round(lat, 6), np.round(lon, 6)


def cell_index(lat, lon, grid: dict) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Return (row, col, inside) for points; row and col are only valid where inside is True."""
    lat, lon = np.asarray(lat, float), np.asarray(lon, float)
    nlat, nlon = (len(a) for a in make_grid(grid))
    # The small offset keeps points that sit on a cell edge from slipping a cell to rounding.
    row = np.floor((lat - grid["south"]) / grid["resolution"] + 1e-9)
    col = np.floor((lon - grid["west"]) / grid["resolution"] + 1e-9)
    inside = (row >= 0) & (row < nlat) & (col >= 0) & (col < nlon)
    return np.where(inside, row, -1).astype(int), np.where(inside, col, -1).astype(int), inside


def bin_points(
    df: pd.DataFrame, grid: dict, dates: pd.DatetimeIndex, value: str | None = None,
    how: str = "sum",
) -> xr.DataArray:
    """Bin points with ``date``, ``lat``, ``lon`` columns to a daily grid.

    ``how="sum"`` gives counts (or sums of ``value``) with 0 in empty cells.
    ``how="mean"`` gives means with NaN in empty cells.
    """
    lat, lon = make_grid(grid)
    shape = (len(dates), len(lat), len(lon))
    row, col, inside = cell_index(df["lat"], df["lon"], grid)
    day = dates.get_indexer(pd.DatetimeIndex(df["date"]))
    weights = np.ones(len(df)) if value is None else df[value].to_numpy(float)
    keep = inside & (day >= 0) & np.isfinite(weights)
    flat = np.ravel_multi_index((day[keep], row[keep], col[keep]), shape)
    size = int(np.prod(shape))
    out = np.bincount(flat, weights[keep], minlength=size)
    if how == "mean":
        n = np.bincount(flat, minlength=size)
        out = np.where(n > 0, out / np.maximum(n, 1), np.nan)
    elif how != "sum":
        raise ValueError(f"unknown how={how!r}")
    return xr.DataArray(
        out.reshape(shape).astype("float32"),
        coords={"time": dates, "lat": lat, "lon": lon}, dims=("time", "lat", "lon"),
    )


def haversine_km(lat1, lon1, lat2, lon2) -> np.ndarray:
    """Great-circle distance in km."""
    lat1, lon1, lat2, lon2 = (np.radians(np.asarray(a, float)) for a in (lat1, lon1, lat2, lon2))
    a = (
        np.sin((lat2 - lat1) / 2) ** 2
        + np.cos(lat1) * np.cos(lat2) * np.sin((lon2 - lon1) / 2) ** 2
    )
    return 2 * EARTH_RADIUS_KM * np.arcsin(np.sqrt(np.clip(a, 0, 1)))


def region_mask(lat: np.ndarray, lon: np.ndarray, regions: dict) -> xr.DataArray:
    """Label each cell with its region name ('' outside); the first matching box wins."""
    lon2, lat2 = np.meshgrid(lon, lat)
    out = np.full(lat2.shape, "", dtype=object)
    for name, (west, south, east, north) in regions.items():
        box = (lon2 >= west) & (lon2 < east) & (lat2 >= south) & (lat2 < north)
        out[box & (out == "")] = name
    return xr.DataArray(out.astype(str), coords={"lat": lat, "lon": lon}, dims=("lat", "lon"))


def inside_boundary(lat: np.ndarray, lon: np.ndarray, boundary) -> xr.DataArray:
    """True where a cell centre lies within a GeoDataFrame's polygons."""
    import shapely

    lon2, lat2 = np.meshgrid(lon, lat)
    shape = boundary.to_crs(4326).union_all()
    shapely.prepare(shape)
    return xr.DataArray(shapely.contains_xy(shape, lon2, lat2), coords={"lat": lat, "lon": lon},
                        dims=("lat", "lon"))
