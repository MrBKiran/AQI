"""Find burning periods and HCHO hotspots, and relate them to fires and winds."""

import geopandas as gpd
import xarray as xr
from _common import parser, setup

from aqi_india.grid import inside_boundary
from aqi_india.pipeline import run_hcho

cfg = setup(parser(__doc__).parse_args())
india = gpd.read_file(cfg["paths"]["raw"] / "india.geojson")
with xr.open_dataset(cfg["paths"]["processed"] / "predictors.nc") as ds:
    ds = ds.sel(time=slice(cfg["period"]["start"], cfg["period"]["end"]))
    ds = ds[["hcho_col", "fire_count", "u100", "v100"]].load()
    # HCHO is limited to India; fires and winds keep the neighbours, which smoke crosses.
    ds["hcho_col"] = ds["hcho_col"].where(inside_boundary(ds.lat.values, ds.lon.values, india))
    result = run_hcho(ds, cfg, cfg["paths"]["outputs"] / "hcho", india)
print(result["hotspots"].to_string(index=False))
