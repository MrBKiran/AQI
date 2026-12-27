import copy

import matplotlib
import pytest

from aqi_india.config import load_config
from aqi_india.data import synthetic

matplotlib.use("Agg")


@pytest.fixture(scope="session")
def ds():
    return synthetic.fields()


@pytest.fixture(scope="session")
def ground(ds):
    return synthetic.stations(ds)


@pytest.fixture
def cfg():
    c = copy.deepcopy(load_config())
    c["model"].update(patch_cells=3, epochs=8, cnn_channels=[8, 16], lstm_hidden=16,
                      sequence_days=3)
    c["validation"].update(holdout_start="2020-12-20", folds=3)
    c["hcho"].update(gi_radius_cells=1)
    return c
