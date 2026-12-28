"""Daily satellite and meteorology fields from Google Earth Engine, straight to NetCDF.

Requests go through ``ee.data.computePixels`` one variable and month at a time, so nothing passes
through Google Drive. Days follow Indian Standard Time, to match CPCB daily values.
"""

from __future__ import annotations

import base64
import json
import os
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pandas as pd
import xarray as xr

from ..grid import make_grid

FILL = -9999.0
IST_OFFSET_HOURS = 5.5


@dataclass(frozen=True)
class Source:
    collection: str
    band: str
    units: str
    coarse: bool = False  # coarser than the grid: interpolate instead of averaging
    reducer: str = "mean"
    native_degrees: float = 0.01


S5P = "COPERNICUS/S5P/OFFL/L3_"
ERA5 = "ECMWF/ERA5/HOURLY"


def _era5(band, units, reducer="mean"):
    return Source(ERA5, band, units, coarse=True, reducer=reducer, native_degrees=0.25)


SOURCES: dict[str, Source] = {
    "hcho_col": Source(S5P + "HCHO", "tropospheric_HCHO_column_number_density", "mol m-2"),
    "no2_col": Source(S5P + "NO2", "tropospheric_NO2_column_number_density", "mol m-2"),
    "so2_col": Source(S5P + "SO2", "SO2_column_number_density", "mol m-2"),
    "co_col": Source(S5P + "CO", "CO_column_number_density", "mol m-2"),
    "o3_col": Source(S5P + "O3", "O3_column_number_density", "mol m-2"),
    "t2m": _era5("temperature_2m", "K"),
    "d2m": _era5("dewpoint_temperature_2m", "K"),
    "u10": _era5("u_component_of_wind_10m", "m s-1"),
    "v10": _era5("v_component_of_wind_10m", "m s-1"),
    "u100": _era5("u_component_of_wind_100m", "m s-1"),
    "v100": _era5("v_component_of_wind_100m", "m s-1"),
    "sp": _era5("surface_pressure", "Pa"),
    "tp": _era5("total_precipitation", "m", reducer="sum"),
    "pblh": _era5("boundary_layer_height", "m"),
    "aod_merra2": Source("NASA/GSFC/MERRA/aer/2", "TOTEXTTAU", "1", coarse=True,
                         native_degrees=0.5),
}


KEY_VARIABLE = "EE_SERVICE_ACCOUNT_KEY"


def _service_account_key(text: str) -> str:
    """The key file's JSON, given as is or base64 encoded. Errors never repeat the value."""
    try:
        if not text.startswith("{"):
            text = base64.b64decode("".join(text.split()), validate=True).decode()
        if json.loads(text)["type"] != "service_account":
            raise ValueError
    except (ValueError, KeyError, TypeError):
        raise RuntimeError(f"{KEY_VARIABLE} is not a service account JSON key") from None
    return text


def initialize(project: str) -> None:
    """Start Earth Engine.

    With ``EE_SERVICE_ACCOUNT_KEY`` set it logs in as that service account, which suits servers
    and cloud sessions. Otherwise it uses your own login from ``earthengine authenticate``.
    """
    import ee

    key = os.environ.get(KEY_VARIABLE, "").strip()
    if key:
        credentials = ee.ServiceAccountCredentials(key_data=_service_account_key(key))
        ee.Initialize(credentials, project=project)
    else:
        ee.Initialize(project=project)


def daily_image(source: Source, day: pd.Timestamp):
    """One band holding the IST-day composite, with ``FILL`` where there is no valid pixel."""
    import ee

    start = pd.Timestamp(day) - pd.Timedelta(hours=IST_OFFSET_HOURS)
    end = start + pd.Timedelta(days=1)
    col = (
        ee.ImageCollection(source.collection)
        .select([source.band], ["v"])
        .filterDate(start.strftime("%Y-%m-%dT%H:%M:%S"), end.strftime("%Y-%m-%dT%H:%M:%S"))
    )
    if source.coarse:
        col = col.map(lambda image: ee.Image(image).resample("bilinear"))
    # A fully masked image keeps the band present on days without any overpass.
    empty = ee.Image.constant(0).toFloat().rename("v").updateMask(ee.Image.constant(0))
    col = col.map(lambda image: ee.Image(image).toFloat()).merge(ee.ImageCollection([empty]))
    image = col.sum() if source.reducer == "sum" else col.mean()
    if not source.coarse:
        # Composites lose their projection; restore the native one so that averaging to the
        # analysis grid uses every fine pixel instead of the nearest one.
        res = source.native_degrees
        image = image.setDefaultProjection("EPSG:4326", [res, 0, -180, 0, -res, 90])
        image = image.reduceResolution(ee.Reducer.mean(), bestEffort=False, maxPixels=1024)
    return image.unmask(FILL).toFloat().rename("d" + pd.Timestamp(day).strftime("%Y%m%d"))


def pixel_grid(grid: dict) -> dict:
    """The ``grid`` argument of computePixels (north-up) for a config grid."""
    lat, lon = make_grid(grid)
    res = grid["resolution"]
    return {
        "dimensions": {"width": len(lon), "height": len(lat)},
        "affineTransform": {
            "scaleX": res, "shearX": 0, "translateX": grid["west"],
            "shearY": 0, "scaleY": -res, "translateY": grid["north"],
        },
        "crsCode": "EPSG:4326",
    }


def to_dataarray(name: str, pixels: np.ndarray, days: pd.DatetimeIndex, grid: dict) -> xr.DataArray:
    """Turn a north-up structured array, one field per day, into a south-up DataArray."""
    lat, lon = make_grid(grid)
    cube = np.stack([pixels["d" + d.strftime("%Y%m%d")][::-1] for d in days]).astype("float32")
    cube[cube == FILL] = np.nan
    src = SOURCES[name]
    return xr.DataArray(
        cube, coords={"time": days, "lat": lat, "lon": lon}, dims=("time", "lat", "lon"),
        name=name,
        attrs={"units": src.units, "source": f"{src.collection}:{src.band}", "day": "IST"},
    )


def download_month(name: str, month: str, grid: dict, out_dir: str | Path) -> Path:
    """Fetch one variable for one ``YYYY-MM`` month; a month already on disk is kept."""
    import ee

    path = Path(out_dir) / name / f"{name}_{month}.nc"
    if path.exists():
        return path
    period = pd.Period(month, "M")
    days = pd.date_range(period.start_time, periods=period.days_in_month)
    image = ee.Image.cat([daily_image(SOURCES[name], d) for d in days])
    pixels = ee.data.computePixels(
        {"expression": image, "fileFormat": "NUMPY_NDARRAY", "grid": pixel_grid(grid)}
    )
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".part")
    to_dataarray(name, pixels, days, grid).to_netcdf(partial)
    partial.rename(path)
    return path
