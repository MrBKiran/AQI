"""Validate the CNN-LSTM against CPCB stations and save the mapping model."""

import pandas as pd
import xarray as xr
from _common import parser, setup

from aqi_india.pipeline import run_aqi

cfg = setup(parser(__doc__).parse_args())
folder = cfg["paths"]["processed"]
with xr.open_dataset(folder / "predictors.nc") as ds:
    ds = ds.sel(time=slice(cfg["period"]["start"], cfg["period"]["end"]))
    scores = run_aqi(ds, pd.read_parquet(folder / "stations.parquet"),
                     pd.read_parquet(folder / "daily.parquet"), cfg["grid"], cfg,
                     cfg["paths"]["outputs"] / "aqi")
print(scores.to_string(index=False))
