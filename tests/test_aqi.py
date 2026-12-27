import numpy as np
import pandas as pd
import pytest

from aqi_india import aqi
from aqi_india.metrics import regression_metrics


@pytest.mark.parametrize(
    "pollutant, value, expected",
    [("pm25", 30, 50), ("pm25", 45, 75), ("pm25", 90, 200), ("pm25", 185, 350), ("pm10", 430, 400),
     ("no2", 80, 100), ("so2", 1600, 400), ("co", 6, 150), ("o3", 208, 300), ("nh3", 1000, 250),
     ("pm25", 5000, 500)],
)
def test_sub_index(pollutant, value, expected):
    assert aqi.sub_index(pollutant, value) == pytest.approx(expected)


def test_sub_index_rejects_bad_values():
    assert np.isnan(aqi.sub_index("pm25", [-1, np.nan])).all()


def test_aqi_is_worst_sub_index_and_needs_three_pollutants_with_pm():
    conc = {"pm25": [90, 90, np.nan], "no2": [40, 40, 40], "so2": [40, np.nan, 40],
            "co": [np.nan, np.nan, 1]}
    np.testing.assert_allclose(aqi.aqi_from_concentrations(conc), [200, np.nan, np.nan])
    np.testing.assert_allclose(aqi.aqi_from_concentrations(conc, False), [200, 200, 50])


def test_categories_at_the_edges():
    got = aqi.category([0, 50, 50.6, 100, 200.4, 201, 401, np.nan])
    assert list(got) == ["Good", "Good", "Satisfactory", "Satisfactory", "Moderate", "Poor",
                         "Severe", None]


def test_daily_from_hourly():
    time = pd.date_range("2021-01-01", periods=48, freq="h")
    pm25 = np.r_[np.full(24, 10.0), np.full(15, 20.0), np.full(9, np.nan)]
    o3 = np.zeros(48)
    o3[10:18] = 80  # exactly one full 8 h window at 80
    daily = aqi.daily_from_hourly(pd.DataFrame(
        {"station_id": 1, "time": time, "pm25": pm25, "o3": o3}))
    assert daily["pm25"].iloc[0] == 10
    assert np.isnan(daily["pm25"].iloc[1])  # 15 h is below CPCB's 16 h minimum
    assert daily["o3"].iloc[0] == 80


def test_metrics_known_values():
    m = regression_metrics([1, 2, 3, np.nan], [2, 3, 4, 5])
    assert (m["n"], m["rmse"], m["mae"], m["bias"]) == (3, 1, 1, 1)
    assert m["r"] == pytest.approx(1)
    assert m["r2"] == pytest.approx(-0.5)
