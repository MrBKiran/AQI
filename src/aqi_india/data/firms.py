"""MODIS and VIIRS active fires from the NASA FIRMS area API."""

from __future__ import annotations

import io
import time

import pandas as pd
import requests

URL = "https://firms.modaps.eosdis.nasa.gov/api/area/csv"
CHUNK_DAYS = 5


def chunks(start, end, days: int = CHUNK_DAYS) -> list[tuple[pd.Timestamp, int]]:
    """Split an inclusive date range into (first day, number of days) requests."""
    start, end = pd.Timestamp(start), pd.Timestamp(end)
    firsts = pd.date_range(start, end, freq=f"{days}D")
    return [(d, min(days, (end - d).days + 1)) for d in firsts]


def parse(text: str, source: str) -> pd.DataFrame:
    """Parse a FIRMS CSV. The API reports errors as plain text, which raises here."""
    if not text.lstrip().startswith("latitude"):
        raise RuntimeError(f"FIRMS did not return a CSV: {text[:200]!r}")
    df = pd.read_csv(io.StringIO(text), dtype={"acq_time": str, "confidence": str})
    df = df.rename(columns={"latitude": "lat", "longitude": "lon"})
    utc = pd.to_datetime(df["acq_date"] + df["acq_time"].str.zfill(4), format="%Y-%m-%d%H%M")
    df["time_ist"] = utc + pd.Timedelta(hours=5, minutes=30)
    df["date"] = df["time_ist"].dt.normalize()
    df["source"] = source
    return df


def download(map_key: str, source: str, bbox, start, end, pause: float = 0.2) -> pd.DataFrame:
    """Download all detections of one source in ``bbox`` = (west, south, east, north)."""
    area = ",".join(str(v) for v in bbox)
    frames = []
    with requests.Session() as session:
        for first, n in chunks(start, end):
            response = session.get(
                f"{URL}/{map_key}/{source}/{area}/{n}/{first:%Y-%m-%d}", timeout=120
            )
            if not response.ok:
                # Not raise_for_status(): its message would print the URL, which holds the key.
                raise RuntimeError(f"FIRMS HTTP {response.status_code} for {source} {first:%F}")
            frames.append(parse(response.text, source))
            time.sleep(pause)
    return pd.concat(frames, ignore_index=True)


def filter_vegetation_fires(df: pd.DataFrame, min_modis_confidence: int = 30) -> pd.DataFrame:
    """Drop low-confidence detections and static sources.

    ``type`` 0 is presumed vegetation fire. Near-real-time files have no ``type``, so gas flares
    and industry stay in them; use the standard (``_SP``) products for analysis.
    """
    number = pd.to_numeric(df["confidence"], errors="coerce")
    keep = (number >= min_modis_confidence) | df["confidence"].isin(["n", "h", "nominal", "high"])
    if "type" in df:
        keep &= df["type"].fillna(0) == 0
    return df[keep].reset_index(drop=True)
