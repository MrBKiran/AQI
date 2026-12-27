"""Combine downloads into predictors.nc, stations.parquet and daily.parquet."""

import pandas as pd
import xarray as xr
from _common import parser, setup

from aqi_india.aqi import daily_from_hourly
from aqi_india.data import firms
from aqi_india.grid import bin_points

p = parser(__doc__)
p.add_argument("--aod", choices=["insat", "merra2"], default="insat",
               help="merra2 lets work start before MOSDAC access is approved")
args = p.parse_args()
cfg = setup(args)
raw, out = cfg["paths"]["raw"], cfg["paths"]["processed"]
out.mkdir(parents=True, exist_ok=True)
days = pd.date_range(cfg["period"]["start"], cfg["period"]["end"])

parts = {}
for folder in sorted((raw / "gee").iterdir()):
    da = xr.open_mfdataset(sorted(folder.glob("*.nc")), combine="by_coords")[folder.name]
    parts[folder.name] = da.reindex(time=days)
if args.aod == "insat":
    insat = xr.open_mfdataset(sorted((raw / "insat").glob("aod_*.nc")), combine="by_coords")
    parts["aod"] = insat["aod"].reindex(time=days)
else:
    parts["aod"] = parts["aod_merra2"].rename("aod")

for source in cfg["fires"]["sources"]:
    files = sorted((raw / "firms").glob(f"{source}_*.parquet"))
    if not files:
        continue
    table = pd.concat([pd.read_parquet(f) for f in files]).drop_duplicates(
        ["lat", "lon", "time_ist", "satellite"])
    table = firms.filter_vegetation_fires(table, cfg["fires"]["min_modis_confidence"])
    count = bin_points(table, cfg["grid"], days)
    parts[f"fire_{source.lower()}"] = count
    if source == cfg["fires"]["primary"]:
        parts["fire_count"] = count
ds = xr.Dataset(parts)
ds.attrs["aod_source"] = args.aod
ds.to_netcdf(out / "predictors.nc")

files = sorted((raw / "openaq").glob("hourly_*.parquet"))
hourly = pd.concat([d for d in map(pd.read_parquet, files) if len(d)], ignore_index=True)
daily = daily_from_hourly(hourly)
daily[daily["date"].isin(days)].to_parquet(out / "daily.parquet")
pd.read_parquet(raw / "openaq" / "stations.parquet").to_parquet(out / "stations.parquet")
print(ds)
print(f"{len(daily):,} station-days")
