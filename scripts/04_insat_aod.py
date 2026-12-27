"""INSAT AOD: write settings for MOSDAC's mdapi.py, then grid the files it downloads.

    python scripts/04_insat_aod.py config --mdapi-dir path/to/mdapi
    (run mdapi.py from that folder, then delete its config.json, which holds your password)
    python scripts/04_insat_aod.py grid
"""

import argparse

import pandas as pd
from _common import bbox, parser, setup

from aqi_india.config import require_env
from aqi_india.data import insat
from aqi_india.grid import bin_points

p = parser(__doc__)
p.formatter_class = argparse.RawDescriptionHelpFormatter
p.add_argument("step", choices=["config", "grid"])
p.add_argument("--mdapi-dir", default=".", help="folder that holds mdapi.py")
args = p.parse_args()
cfg = setup(args)
folder = cfg["paths"]["raw"] / "insat"
folder.mkdir(parents=True, exist_ok=True)
if args.step == "config":
    print(insat.write_mdapi_config(
        f"{args.mdapi_dir}/config.json", require_env("MOSDAC_USERNAME"),
        require_env("MOSDAC_PASSWORD"), cfg["period"]["start"], cfg["period"]["end"],
        folder.resolve(), bbox(cfg)))
else:
    files = sorted(f for f in folder.rglob("*.h5") if insat.FILENAME.search(f.name))
    if not files:
        raise SystemExit(f"no L2G AOD files under {folder}")
    month_of = [insat.scan_time_ist(f.name).strftime("%Y-%m") for f in files]
    for month, group in pd.Series(files).groupby(month_of):
        days = pd.date_range(month, periods=pd.Period(month).days_in_month)
        pixels = pd.concat([insat.read_scan(f) for f in group])
        aod = bin_points(pixels, cfg["grid"], days, value="aod", how="mean").rename("aod")
        aod.attrs = {"units": "1", "source": "MOSDAC INSAT L2G AOD, daily mean of valid scans"}
        aod.to_netcdf(folder / f"aod_{month}.nc")
        print(folder / f"aod_{month}.nc")
