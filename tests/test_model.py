import numpy as np
import pandas as pd
import pytest
import torch

from aqi_india.data.synthetic import GRID
from aqi_india.features import build_cube, build_samples, gather, spatial_block_folds
from aqi_india.models.cnn_lstm import CNNLSTM
from aqi_india.pipeline import map_aqi, run_aqi
from aqi_india.train import load


def test_gather_centres_on_the_station_and_ends_on_the_target_day():
    cube = np.arange(2 * 5 * 4 * 4, dtype="f4").reshape(2, 5, 4, 4)
    x = gather(cube, np.array([4]), np.array([0]), np.array([2]), sequence_days=3, patch=3)
    assert x.shape == (1, 3, 2, 3, 3)
    np.testing.assert_array_equal(x[0, :, 1, 1, 1], cube[1, 2:5, 0, 2])
    assert np.isnan(x[0, :, :, 0]).all()  # row -1 is off the grid


def test_samples_need_full_history(ds, ground):
    samples = build_samples(ds, *ground, ["pm25"], GRID, sequence_days=7)
    assert samples.info["t"].min() == 6
    first = samples.info.iloc[0]
    assert abs(ds.lat.values[first["row"]] - first["lat"]) <= 0.25


def test_samples_reject_gaps_in_time(ds, ground):
    with pytest.raises(ValueError, match="consecutive"):
        build_samples(ds.isel(time=[0, 1, 3]), *ground, ["pm25"], GRID, 1)


def test_blocks_never_straddle_folds():
    rng = np.random.default_rng(0)
    lat, lon = rng.uniform(20, 26, 300), rng.uniform(70, 76, 300)
    fold = spatial_block_folds(lat, lon, 1.0, 5, seed=1)
    block = pd.Series(list(zip(np.floor(lat), np.floor(lon), strict=True)))
    assert pd.Series(fold).groupby(block).nunique().max() == 1
    assert np.bincount(fold).min() > 40


def test_network_handles_missing_input():
    net = CNNLSTM(3, 2, (8,), 8).eval()
    x = torch.randn(4, 5, 3, 3, 3)
    x[:, :, 1] = torch.nan
    assert net(x).shape == (4, 2) and torch.isfinite(net(x)).all()


def test_aqi_pipeline(ds, ground, cfg, tmp_path):
    scores = run_aqi(ds, *ground, GRID, cfg, tmp_path)
    s = scores.set_index(["split", "model", "target"])
    # PM2.5 depends on AOD and boundary layer height here, so the network must find that.
    assert s.loc[("spatial_block_cv", "cnn_lstm", "pm25"), "r"] > 0.6
    assert (s.loc[("spatial_block_cv", "cnn_lstm", "pm25"), "rmse"]
            < s.loc[("spatial_block_cv", "training_mean", "pm25"), "rmse"])
    assert set(scores["split"]) == {"spatial_block_cv", "temporal_holdout"}

    fitted, variables, targets = load(tmp_path / "model.pt")
    assert targets == cfg["targets"]
    maps = map_aqi(fitted, ds, variables, targets, "2020-11-10", tmp_path)
    assert maps["aqi"].notnull().all() and float(maps["aqi"].max()) <= 500
    assert (tmp_path / "aqi_20201110.png").exists()
    # A map cell must equal the prediction for a station in that cell.
    cube = build_cube(ds, variables)
    t = ds.indexes["time"].get_loc("2020-11-10")
    one = fitted.predict(cube, np.array([t]), np.array([5]), np.array([7]))
    np.testing.assert_allclose(maps["pm25"].values[5, 7], one[0, 0], rtol=1e-4)
    with pytest.raises(ValueError, match="history"):
        map_aqi(fitted, ds, variables, targets, ds.time.values[0], tmp_path)
