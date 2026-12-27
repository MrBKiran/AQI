"""Run both analyses on SYNTHETIC data, with no accounts or downloads. Takes about a minute."""

from pathlib import Path

import pandas as pd

from aqi_india.config import load_config
from aqi_india.data import synthetic
from aqi_india.pipeline import map_aqi, run_aqi, run_hcho
from aqi_india.train import load

cfg = load_config()
cfg["model"].update(patch_cells=3, epochs=15, cnn_channels=[16, 32], lstm_hidden=32)
cfg["validation"].update(holdout_start="2020-12-20", folds=3)
cfg["hcho"].update(gi_radius_cells=1)
out = Path("outputs/demo")
ds = synthetic.fields()
stations, daily = synthetic.stations(ds)
print("SYNTHETIC DATA: these numbers test the code and say nothing about India's air.\n")
scores = run_aqi(ds, stations, daily, synthetic.GRID, cfg, out / "aqi")
print(scores.round(2).to_string(index=False))
fitted, variables, targets = load(out / "aqi" / "model.pt")
map_aqi(fitted, ds, variables, targets, pd.Timestamp("2020-11-10"), out / "aqi")
result = run_hcho(ds, cfg, out / "hcho")
print("\n", result["hotspots"].to_string(index=False, float_format="%.2f"))
print("\n", result["fire_hcho_lags"].to_string(index=False, float_format="%.2f"))
