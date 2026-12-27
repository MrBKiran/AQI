"""Run scripts 04 to 08 on made-up raw files, laid out as the download scripts write them."""

import json
import os
import subprocess
import sys
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import pytest
import yaml
from shapely.geometry import box, mapping

from aqi_india.data import gee, synthetic

ROOT = Path(__file__).parents[1]


def run(folder, script, *args):
    done = subprocess.run(
        [sys.executable, ROOT / "scripts" / script, "--config", folder / "config.yaml", *args],
        cwd=folder, capture_output=True, text=True, env={**os.environ, "MPLBACKEND": "Agg"})
    assert done.returncode == 0, done.stderr[-3000:]
    return done.stdout


@pytest.fixture
def workspace(tmp_path, ds, ground, cfg):
    raw = tmp_path / "data" / "raw"
    cfg["grid"] = synthetic.GRID
    cfg["period"] = {"start": "2020-09-15", "end": "2021-01-12"}
    cfg["model"]["epochs"] = 2
    cfg["fires"]["sources"] = ["VIIRS_SNPP_SP"]
    (tmp_path / "config.yaml").write_text(yaml.safe_dump(cfg))
    for folder in ("firms", "openaq", "insat"):
        (raw / folder).mkdir(parents=True)
    for name in [v for v in gee.SOURCES if v != "aod_merra2"]:
        (raw / "gee" / name).mkdir(parents=True)
        for month, part in ds[name].groupby("time.month"):
            part.to_netcdf(raw / "gee" / name / f"{name}_{month:02d}.nc")

    for day in ds.time.values:
        stamp = pd.Timestamp(day)
        path = raw / "insat" / f"3DIMG_{stamp:%d%b%Y}_0800_L2G_AOD_V02R00.h5".upper().replace(
            ".H5", ".h5")
        with h5py.File(path, "w") as f:
            f["latitude"], f["longitude"] = ds.lat.values, ds.lon.values
            f["AOD"] = ds["aod"].sel(time=day).values

    count = ds["fire_count"].to_series()
    count = count[count > 0].astype(int)
    rows = count.index.repeat(count).to_frame(index=False).rename(columns={"time": "date"})
    rows["time_ist"] = rows["date"] + pd.to_timedelta(rows.groupby("date").cumcount(), unit="s")
    rows = rows.assign(confidence="n", type=0, satellite="N")
    rows.to_parquet(raw / "firms" / "VIIRS_SNPP_SP_20200915_20210112.parquet")

    stations, daily = ground
    stations.to_parquet(raw / "openaq" / "stations.parquet")
    for station, part in daily.groupby("station_id"):
        hourly = part.loc[part.index.repeat(24)].reset_index(drop=True)
        hourly["time"] = hourly.pop("date") + pd.to_timedelta(np.tile(np.arange(24), len(part)),
                                                              unit="h")
        hourly.to_parquet(raw / "openaq" / f"hourly_{station}_2020.parquet")
    outline = {"type": "Feature", "properties": {}, "geometry": mapping(box(72, 20, 86, 33))}
    (raw / "india.geojson").write_text(
        json.dumps({"type": "FeatureCollection", "features": [outline]}))
    return tmp_path


def test_scripts_from_raw_files_to_maps(workspace, ds):
    import xarray as xr

    run(workspace, "04_insat_aod.py", "grid")
    run(workspace, "05_build_dataset.py")
    with xr.open_dataset(workspace / "data" / "processed" / "predictors.nc") as built:
        xr.testing.assert_allclose(built["aod"].drop_attrs(), ds["aod"], atol=1e-5)
        np.testing.assert_array_equal(built["fire_count"], ds["fire_count"])
    run(workspace, "06_train_aqi.py")
    run(workspace, "07_map_aqi.py", "2020-11-10")
    run(workspace, "08_hcho_hotspots.py")
    out = workspace / "outputs"
    assert (out / "aqi" / "scores.csv").exists() and (out / "aqi" / "aqi_20201110.png").exists()
    with xr.open_dataset(out / "aqi" / "aqi_20201110.nc") as maps:
        assert maps["aqi"].sel(lon=87.75).isnull().all()  # outside the outline
    assert len(pd.read_csv(out / "hcho" / "hotspots.csv"))
