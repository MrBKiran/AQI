"""Download MODIS and VIIRS active fires from NASA FIRMS, one file per source and year."""

import pandas as pd
from _common import bbox, parser, setup

from aqi_india.config import require_env
from aqi_india.data import firms

cfg = setup(parser(__doc__).parse_args())
key = require_env("FIRMS_MAP_KEY")
start, end = (pd.Timestamp(cfg["period"][k]) for k in ("start", "end"))
folder = cfg["paths"]["raw"] / "firms"
folder.mkdir(parents=True, exist_ok=True)
for source in cfg["fires"]["sources"]:
    for year in range(start.year, end.year + 1):
        first = max(start, pd.Timestamp(year, 1, 1))
        last = min(end, pd.Timestamp(year, 12, 31))
        path = folder / f"{source}_{first:%Y%m%d}_{last:%Y%m%d}.parquet"
        if not path.exists():
            firms.download(key, source, bbox(cfg), first, last).to_parquet(path)
        print(path)
