"""Map the predicted AQI over India for the given dates."""

import geopandas as gpd
import xarray as xr
from _common import parser, setup

from aqi_india.grid import inside_boundary
from aqi_india.pipeline import map_aqi
from aqi_india.train import load

p = parser(__doc__)
p.add_argument("dates", nargs="+", help="YYYY-MM-DD")
args = p.parse_args()
cfg = setup(args)
out = cfg["paths"]["outputs"] / "aqi"
fitted, variables, targets = load(out / "model.pt")
india = gpd.read_file(cfg["paths"]["raw"] / "india.geojson")
with xr.open_dataset(cfg["paths"]["processed"] / "predictors.nc") as ds:
    mask = inside_boundary(ds.lat.values, ds.lon.values, india)
    for date in args.dates:
        map_aqi(fitted, ds, variables, targets, date, out, mask, india)
        print(date)
