import geopandas as gpd
import numpy as np
import pandas as pd
import pytest
from shapely.geometry import box

from aqi_india import grid

G = {"west": 70.0, "east": 72.0, "south": 10.0, "north": 11.0, "resolution": 0.5}


def test_cells_contain_their_own_centres():
    lat, lon = grid.make_grid(G)
    assert lat.tolist() == [10.25, 10.75] and lon.tolist() == [70.25, 70.75, 71.25, 71.75]
    row, col, inside = grid.cell_index([10.25, 10.75, 9.9], [70.25, 71.75, 70.25], G)
    assert row[:2].tolist() == [0, 1] and col[:2].tolist() == [0, 3]
    assert inside.tolist() == [True, True, False]


def test_bin_points():
    days = pd.date_range("2021-01-01", periods=2)
    df = pd.DataFrame({"date": [days[0], days[0], days[1], pd.Timestamp("2022-01-01")],
                       "lat": [10.1, 10.2, 10.9, 10.1], "lon": [70.1, 70.2, 71.9, 70.1],
                       "aod": [0.2, 0.4, 1.0, 9.0]})
    assert grid.bin_points(df, G, days).sum() == 3
    mean = grid.bin_points(df, G, days, "aod", "mean")
    assert mean.values[0, 0, 0] == pytest.approx(0.3)
    assert np.isnan(mean.values[1, 0, 0])


def test_haversine_one_degree():
    assert grid.haversine_km(0, 0, 0, 1) == pytest.approx(111.19, abs=0.01)


def test_region_first_box_wins():
    lat, lon = grid.make_grid(G)
    mask = grid.region_mask(lat, lon, {"a": [70, 10, 71, 11], "b": [70, 10, 72, 11]})
    assert mask.values[0].tolist() == ["a", "a", "b", "b"]


def test_inside_boundary():
    lat, lon = grid.make_grid(G)
    shape = gpd.GeoDataFrame(geometry=[box(70, 10, 71, 11)], crs=4326)
    assert grid.inside_boundary(lat, lon, shape).values.sum() == 4
