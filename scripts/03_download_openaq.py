"""Download hourly CPCB station data from OpenAQ, one file per station and year."""

import pandas as pd
import requests
from _common import parser, setup

from aqi_india.config import require_env
from aqi_india.data import openaq

cfg = setup(parser(__doc__).parse_args())
folder = cfg["paths"]["raw"] / "openaq"
folder.mkdir(parents=True, exist_ok=True)
stations = openaq.list_stations(require_env("OPENAQ_API_KEY"))
stations.to_parquet(folder / "stations.parquet")
first, last = (pd.Timestamp(cfg["period"][k]).year for k in ("start", "end"))
years = range(first, last + 1)
with requests.Session() as session:
    for station in stations["station_id"]:
        for year in years:
            path = folder / f"hourly_{station}_{year}.parquet"
            if not path.exists():
                openaq.download_station_year(session, station, year).to_parquet(path)
        print(station)
