"""INSAT-3D/3DR/3DS aerosol optical depth (L2G) from MOSDAC.

Files are fetched with MOSDAC's own ``mdapi.py`` client, which this project does not
redistribute. This module writes its settings and reads the HDF5 files it downloads.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import h5py
import numpy as np
import pandas as pd

VALID_RANGE = (0.0, 5.0)  # range stated in the product's algorithm document
NAMES = {
    "aod": ("AOD", "aod"),
    "lat": ("latitude", "Latitude", "lat"),
    "lon": ("longitude", "Longitude", "lon"),
}
FILENAME = re.compile(r"(3[DRS]IMG)_(\d{2}[A-Z]{3}\d{4})_(\d{4})_L2G_AOD", re.IGNORECASE)


def write_mdapi_config(
    path: str | Path, username: str, password: str, start: str, end: str, download_dir: str,
    bbox=(68, 6, 98, 38), dataset_id: str = "3DIMG_L2G_AOD",
) -> Path:
    """Write ``config.json`` for mdapi.py, readable by the owner only as it holds a password."""
    config = {
        "user_credentials": {"username": username, "password": password},
        "search_parameters": {
            "datasetId": dataset_id, "startTime": start, "endTime": end, "count": "",
            "boundingBox": ",".join(str(v) for v in bbox), "gId": "",
        },
        "download_settings": {
            "download_path": str(download_dir), "organize_by_date": False,
            "skip_user_prompt": True, "generate_error_log": True, "error_log_path": "",
        },
    }
    path = Path(path)
    path.unlink(missing_ok=True)
    descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w") as handle:
        json.dump(config, handle, indent=2)
    return path


def scan_time_ist(filename: str) -> pd.Timestamp:
    """Scan start time from a name such as ``3DIMG_05NOV2020_0800_L2G_AOD_V02R00.h5``."""
    match = FILENAME.search(Path(filename).name)
    if not match:
        raise ValueError(f"not an L2G AOD file name: {filename}")
    utc = pd.to_datetime(match[2].title() + match[3], format="%d%b%Y%H%M")
    return utc + pd.Timedelta(hours=5, minutes=30)


def _read(handle: h5py.File, role: str) -> np.ndarray:
    name = next((n for n in NAMES[role] if n in handle), None)
    if name is None:
        raise KeyError(f"no {role} variable in file; found {sorted(handle)}. Extend insat.NAMES.")
    dataset = handle[name]
    values = np.squeeze(dataset[()]).astype(float)
    fill = dataset.attrs.get("_FillValue")
    if fill is not None:
        values[values == float(np.ravel(fill)[0])] = np.nan
    scale = float(np.ravel(dataset.attrs.get("scale_factor", 1.0))[0])
    offset = float(np.ravel(dataset.attrs.get("add_offset", 0.0))[0])
    return values * scale + offset


def read_scan(path: str | Path) -> pd.DataFrame:
    """Valid AOD pixels of one file as ``date``, ``lat``, ``lon``, ``aod`` rows."""
    with h5py.File(path) as handle:
        aod, lat, lon = (_read(handle, role) for role in ("aod", "lat", "lon"))
    if lat.ndim == 1:
        lat, lon = np.meshgrid(lat, lon, indexing="ij")
    if aod.shape != lat.shape:
        raise ValueError(f"AOD shape {aod.shape} does not match coordinates {lat.shape}")
    ok = np.isfinite(aod) & (aod >= VALID_RANGE[0]) & (aod <= VALID_RANGE[1])
    return pd.DataFrame({"date": scan_time_ist(str(path)).normalize(),
                         "lat": lat[ok], "lon": lon[ok], "aod": aod[ok]})
