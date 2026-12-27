"""Download daily TROPOMI, ERA5 and MERRA-2 fields from Earth Engine as monthly NetCDF files."""

import pandas as pd
from _common import parser, setup

from aqi_india.config import require_env
from aqi_india.data import gee

p = parser(__doc__)
p.add_argument("--variables", nargs="+", default=list(gee.SOURCES), choices=list(gee.SOURCES))
args = p.parse_args()
cfg = setup(args)
gee.initialize(require_env("EE_PROJECT"))
for month in pd.period_range(cfg["period"]["start"], cfg["period"]["end"], freq="M"):
    for name in args.variables:
        print(gee.download_month(name, str(month), cfg["grid"], cfg["paths"]["raw"] / "gee"))
