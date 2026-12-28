"""Download hourly CPCB station data from OpenAQ, one file per station and year."""

from concurrent.futures import ThreadPoolExecutor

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
start, end = (pd.Timestamp(cfg["period"][k]) for k in ("start", "end"))


def fetch(station: int) -> int:
    """Save one station's years that are not on disk yet; return the rows downloaded."""
    rows = 0
    with requests.Session() as session:
        for year in range(start.year, end.year + 1):
            first = max(start, pd.Timestamp(year, 1, 1))
            last = min(end, pd.Timestamp(year, 12, 31))
            path = folder / f"hourly_{station}_{first:%Y%m%d}_{last:%Y%m%d}.parquet"
            if not path.exists():
                data = openaq.download_station(session, station, first, last)
                data.to_parquet(path)
                rows += len(data)
    return rows


with ThreadPoolExecutor(16) as pool:
    total = sum(pool.map(fetch, stations["station_id"]))
print(f"{len(stations)} stations, {total:,} station-hours downloaded")
