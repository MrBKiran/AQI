import numpy as np
import pandas as pd
import pytest
import xarray as xr

from aqi_india import hcho
from aqi_india.data.synthetic import BURN_CENTRES
from aqi_india.pipeline import run_hcho

LAT, LON = np.arange(20, 30, 0.5), np.arange(70, 80, 0.5)


def grid_field(values):
    return xr.DataArray(values, coords={"lat": LAT, "lon": LON}, dims=("lat", "lon"))


def steady_wind(u, v, days=5):
    time = pd.date_range("2021-01-01", periods=days)
    return tuple(
        xr.DataArray(np.full((days, 20, 20), w), coords={"time": time, "lat": LAT, "lon": LON},
                     dims=("time", "lat", "lon")) for w in (u, v))


def test_clean_keeps_small_negatives():
    out = hcho.clean(xr.DataArray([-0.01, -1e-5, 1e-4]))
    assert out.isnull().values.tolist() == [True, False, False]


def test_composite_needs_enough_days():
    da = xr.DataArray([[1.0, 1.0], [np.nan, 3.0]], dims=("time", "x"))
    np.testing.assert_allclose(hcho.composite(da, 2), [np.nan, 2])


def test_burning_period_found():
    days = pd.date_range("2021-01-01", periods=100)
    fires = pd.Series(1.0, days)
    fires.iloc[40:60] = 50
    fires.iloc[5] = 60  # a single day is not a season
    found = hcho.burning_periods(fires, min_days=10)
    assert len(found) == 1
    assert abs((found["start"][0] - days[40]).days) <= 4
    assert abs((found["end"][0] - days[59]).days) <= 4


def test_getis_ord_matches_the_definition():
    values = np.random.default_rng(0).normal(size=(20, 20))
    values[3, 4] = np.nan
    z = hcho.getis_ord(grid_field(values), 1).values
    x = values[np.isfinite(values)]
    near = values[9:12, 9:12]
    n, w = x.size, 9
    expected = (near.sum() - x.mean() * w) / (x.std() * np.sqrt((n * w - w**2) / (n - 1)))
    assert z[10, 10] == pytest.approx(expected)
    assert np.isnan(z[3, 4])


def test_hotspot_found_and_noise_rejected():
    noise = np.random.default_rng(1).normal(size=(20, 20))
    planted = noise.copy()
    planted[8:12, 8:12] += 8
    args = dict(quantile=0.95, radius=1, alpha=0.05, min_cells=5)
    labels, _ = hcho.hotspots(grid_field(planted), **args)
    assert labels.max() == 1 and labels.values[9, 9] == 1
    assert (labels.values > 0).sum() <= 20
    assert hcho.hotspots(grid_field(noise), **args)[0].max() == 0


def test_lagged_correlation_finds_the_lag_and_ignores_a_shared_season():
    rng = np.random.default_rng(2)
    days = pd.date_range("2021-01-01", periods=300)
    season = 10 * np.sin(np.arange(300) / 50)
    fires = pd.Series(rng.lognormal(2, 1, 300), days)
    out = hcho.lagged_correlation(
        fires, np.log(fires).shift(2) + season + rng.normal(0, 0.3, 300), samples=50)
    assert out["rho"].idxmax() == 2 and out["low"][2] > 0.5
    unrelated = hcho.lagged_correlation(
        np.exp(pd.Series(season / 10 + rng.normal(0, 0.3, 300), days)),
        pd.Series(season + rng.normal(0, 0.3, 300), days), samples=50)
    assert unrelated["rho"].abs().max() < 0.25


def test_back_trajectory_comes_from_upwind():
    u, v = steady_wind(5.0, 0.0)
    path = hcho.trajectories(u, v, 25.0, 76.0, "2021-01-03 12:00", hours=-24)
    end = path.iloc[-1]
    assert end["hour"] == -24
    assert end["lat"] == pytest.approx(25.0)
    km = (76.0 - end["lon"]) * 111.195 * np.cos(np.radians(25))
    assert km == pytest.approx(5 * 86.4, rel=0.01)


def test_trajectory_stops_at_the_edge_and_before_the_data():
    u, v = steady_wind(50.0, 0.0)
    assert hcho.trajectories(u, v, 25, 76, "2021-01-03", -48)["hour"].min() > -48
    u, v = steady_wind(1.0, 0.0)
    assert hcho.trajectories(u, v, 25, 76, "2021-01-01 06:00", -48)["hour"].min() == -6


def test_upwind_fires_counted_on_the_day_the_air_passed():
    u, v = steady_wind(5.0, 0.0)
    path = hcho.trajectories(u, v, 25.0, 76.0, "2021-01-03 12:00", hours=-24)
    fires = xr.zeros_like(u)
    fires.loc[dict(time="2021-01-02", lat=25.0, lon=72.0)] = 7
    fires.loc[dict(time="2021-01-04", lat=25.0, lon=75.0)] = 100  # after the air had passed
    assert hcho.upwind_fires(path, fires, "2021-01-03 12:00") == 7


def test_cloudy_day_is_a_gap_not_an_extreme():
    days = pd.date_range("2021-01-01", periods=3)
    lat, lon = np.arange(4.0), np.arange(5.0)
    column = xr.DataArray(np.ones((3, 4, 5)), coords={"time": days, "lat": lat, "lon": lon},
                          dims=("time", "lat", "lon"))
    column[1] = np.nan
    column[1, 0, 0] = 9.0
    regions = xr.DataArray(np.full((4, 5), "a"), coords={"lat": lat, "lon": lon},
                           dims=("lat", "lon"))
    series = hcho.covered_mean(column, regions, "a", 0.3)
    assert np.isnan(series.iloc[1])
    assert series.iloc[[0, 2]].tolist() == [1.0, 1.0]


def test_hcho_pipeline_recovers_planted_sources(ds, cfg, tmp_path):
    result = run_hcho(ds, cfg, tmp_path)
    spots = result["hotspots"]
    for region, (lat, lon) in BURN_CENTRES.items():
        near = spots[(spots["burning_region"] == region) & (spots["region"] == region)]
        assert len(near), f"no hotspot found in {region}"
        assert np.hypot(near["lat"] - lat, near["lon"] - lon).min() < 2
        lags = result["fire_hcho_lags"].query("region == @region and days == 'burning'")
        assert lags["low"].max() > 0
    assert list(tmp_path.glob("hotspots_*.png")) and (tmp_path / "transport.csv").exists()
