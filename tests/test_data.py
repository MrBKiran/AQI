import base64
import json
import stat
from pathlib import Path

import h5py
import numpy as np
import pandas as pd
import pytest

from aqi_india.data import firms, gee, insat, openaq

GRID = {"west": 70.0, "east": 71.0, "south": 10.0, "north": 11.0, "resolution": 0.5}
FIRMS_CSV = """latitude,longitude,bright_ti4,acq_date,acq_time,satellite,confidence,frp,type
30.1,75.2,330,2021-11-05,2015,N,n,5.0,0
30.2,75.3,330,2021-11-05,801,N,l,5.0,0
30.3,75.4,330,2021-11-05,802,N,h,5.0,2
"""


def test_firms_chunks_cover_the_range_once():
    parts = firms.chunks("2021-01-01", "2021-01-12", 5)
    assert [n for _, n in parts] == [5, 5, 2]
    assert parts[-1][0] == pd.Timestamp("2021-01-11")


def test_firms_parse_and_filter():
    df = firms.parse(FIRMS_CSV, "VIIRS_SNPP_SP")
    assert df["date"].iloc[0] == pd.Timestamp("2021-11-06")  # 20:15 UTC is the next day in IST
    assert df["time_ist"].iloc[1] == pd.Timestamp("2021-11-05 13:31")
    assert firms.filter_vegetation_fires(df)["lat"].tolist() == [30.1]
    modis = df.assign(confidence=["80", "10", "95"], type=0)
    assert len(firms.filter_vegetation_fires(modis, 30)) == 2


def test_firms_error_text_raises():
    with pytest.raises(RuntimeError, match="Invalid MAP_KEY"):
        firms.parse("Invalid MAP_KEY.", "MODIS_SP")


def test_firms_failure_does_not_print_the_key(monkeypatch):
    class Reply:
        ok, status_code = False, 500

    monkeypatch.setattr("requests.Session.get", lambda *a, **k: Reply())
    with pytest.raises(RuntimeError) as error:
        firms.download("SECRET", "MODIS_SP", (68, 6, 98, 38), "2021-01-01", "2021-01-02")
    assert "SECRET" not in str(error.value)


def test_openaq_units_and_hours():
    # Column layout and stamp format as in the public archive.
    raw = pd.DataFrame({
        "location_id": 17, "datetime": ["2021-01-01T01:00:00+05:30"] * 5,
        "parameter": ["pm25", "co", "no2", "so2", "o3"],
        "units": ["µg/m³", "µg/m³", "ppb", "mystery", "µg/m³"],
        "value": [25.0, 1500.0, 10.0, 3.0, -999.0],
    })
    out = openaq.to_hourly(raw).iloc[0]
    assert out["time"] == pd.Timestamp("2021-01-01 00:00")
    assert out["pm25"] == 25 and out["co"] == 1.5
    assert out["no2"] == pytest.approx(18.82, abs=0.01)
    assert "so2" not in out and "o3" not in out  # unknown unit; negative value


def test_openaq_keys_are_limited_to_the_days_asked_for():
    keys = [f"records/x/location-17-{d}.csv.gz" for d in ("20210930", "20211001", "20211130")]
    assert openaq.keys_in_range(keys + ["records/x/readme"], "2021-10-01", "2021-11-30") == keys[1:]


def test_insat_read_scan(tmp_path):
    path = tmp_path / "3DIMG_05NOV2020_0800_L2G_AOD_V02R00.h5"
    with h5py.File(path, "w") as f:
        f["latitude"], f["longitude"] = [10.0, 10.1], [70.0, 70.1, 70.2]
        d = f.create_dataset("AOD", data=np.array([[[500, -999, 9000], [100, 0, 250]]], "i2"))
        d.attrs["_FillValue"], d.attrs["scale_factor"] = np.array([-999], "i2"), 0.001
    df = insat.read_scan(path)
    assert sorted(df["aod"].round(3)) == [0, 0.1, 0.25, 0.5]  # fill and 9.0 are gone
    assert df["date"].unique() == [pd.Timestamp("2020-11-05")]


def test_insat_unknown_layout_is_reported(tmp_path):
    path = tmp_path / "3DIMG_05NOV2020_0800_L2G_AOD_V02R00.h5"
    with h5py.File(path, "w") as f:
        f["something"] = [1]
    with pytest.raises(KeyError, match="something"):
        insat.read_scan(path)


def test_mdapi_config_is_private(tmp_path):
    path = tmp_path / "config.json"
    path.write_text("old")  # an existing world-readable file must not keep its mode
    insat.write_mdapi_config(path, "u", "p", "2020-01-01", "2020-01-02", "x")
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    search = json.loads(path.read_text())["search_parameters"]
    assert search["datasetId"] == "3DIMG_L2G_AOD" and search["boundingBox"] == "68,6,98,38"


def test_openaq_drops_values_no_analyser_reports():
    raw = pd.DataFrame({
        "location_id": 1, "datetime": [f"2021-01-01T0{h}:00:00+05:30" for h in range(1, 5)],
        "parameter": "pm25", "units": "µg/m³", "value": [0.0, 40.0, 1000.0, 2e8],
    })
    assert openaq.to_hourly(raw)["pm25"].tolist() == [40, 1000]


def test_openaq_drops_co_with_an_implausible_ppb_label():
    raw = pd.DataFrame({"parameter": ["co", "co"], "units": ["ppb", "ppb"], "value": [1.5, 800.0]})
    out = openaq.to_standard_units(raw)
    assert np.isnan(out[0])
    assert out[1] == pytest.approx(0.916, abs=0.001)


def test_gee_logs_in_with_a_service_account_key(monkeypatch):
    ee = pytest.importorskip("ee")
    seen = {}
    monkeypatch.setattr(ee, "ServiceAccountCredentials", lambda key_data: ("account", key_data))
    monkeypatch.setattr(ee, "Initialize", lambda *a, **k: seen.update(args=a, **k))
    key = json.dumps({"type": "service_account"}, indent=2)
    for value in (key, base64.b64encode(key.encode()).decode()):
        monkeypatch.setenv(gee.KEY_VARIABLE, value)
        gee.initialize("p")
        assert seen["args"] == (("account", key),) and seen["project"] == "p"
    seen.clear()
    monkeypatch.delenv(gee.KEY_VARIABLE)
    gee.initialize("p")
    assert seen == {"args": (), "project": "p"}


def test_gee_bad_key_error_does_not_print_it(monkeypatch):
    monkeypatch.setenv(gee.KEY_VARIABLE, "SECRETSECRET")
    with pytest.raises(RuntimeError) as error:
        gee.initialize("p")
    assert "SECRET" not in str(error.value)


@pytest.fixture
def offline_ee():
    """Earth Engine with its bundled function list, so expressions build without an account."""
    ee = pytest.importorskip("ee")
    from ee import apitestcase

    case = apitestcase.ApiTestCase()
    case.InitializeApi()
    yield ee
    ee.Reset()


@pytest.mark.parametrize("name", list(gee.SOURCES))
def test_gee_expression_builds(offline_ee, name):
    text = gee.daily_image(gee.SOURCES[name], pd.Timestamp("2021-11-05")).serialize()
    assert gee.SOURCES[name].band in text
    assert "2021-11-04T18:30:00" in text and "2021-11-05T18:30:00" in text  # the IST day
    assert ("reduceResolution" in text) != gee.SOURCES[name].coarse


def test_gee_pixels_become_a_south_up_array():
    days = pd.date_range("2021-01-01", periods=2)
    pixels = np.zeros((2, 2), dtype=[("d20210101", "f4"), ("d20210102", "f4")])
    pixels["d20210101"] = [[1, 2], [3, gee.FILL]]  # first row is the northern one
    da = gee.to_dataarray("hcho_col", pixels, days, GRID)
    assert da.sel(lat=10.75, lon=70.25, time="2021-01-01") == 1
    assert np.isnan(da.sel(lat=10.25, lon=70.75, time="2021-01-01"))
    assert gee.pixel_grid(GRID)["affineTransform"]["translateY"] == 11.0


def test_no_credentials_or_data_in_the_repository():
    root = Path(__file__).parents[1]
    ignored = (root / ".gitignore").read_text().splitlines()
    assert {".env", "config.json", "/data/", "/outputs/"} <= set(ignored)
