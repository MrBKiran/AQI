"""CPCB station data as archived by OpenAQ.

Station discovery uses the v3 API (needs a key). Measurements come from OpenAQ's public archive
on AWS Open Data. OpenAQ and CPCB must both be credited; see docs/data_sources.md.
"""

from __future__ import annotations

import gzip
import io
import re
from xml.etree import ElementTree

import pandas as pd
import requests

API = "https://api.openaq.org/v3/locations"
BUCKET = "https://openaq-data-archive.s3.amazonaws.com"
S3_NS = {"s3": "http://s3.amazonaws.com/doc/2006-03-01/"}
POLLUTANTS = {"pm25": "pm25", "pm10": "pm10", "no2": "no2", "so2": "so2", "co": "co", "o3": "o3",
              "nh3": "nh3"}
MOLAR_MASS = {"no2": 46.006, "so2": 64.066, "co": 28.010, "o3": 47.998, "nh3": 17.031}
MOLAR_VOLUME_25C = 24.45  # L/mol at 25 C and 1 atm
# Hourly values a CPCB analyser can report (ug/m3, CO in mg/m3). The archive also holds zeros,
# and errors many orders of magnitude too large. See docs/methods.md for the sources.
VALID_RANGE = {"pm25": (3, 1000), "pm10": (3, 1000), "no2": (0.1, 500), "so2": (0.1, 1000),
               "co": (0.1, 55), "o3": (0.1, 1000), "nh3": (0.1, 1000)}


def list_stations(api_key: str, country: str = "IN") -> pd.DataFrame:
    """All reference-grade stations in a country."""
    rows, page = [], 1
    while True:
        response = requests.get(
            API, headers={"X-API-Key": api_key}, timeout=60,
            params={"iso": country, "monitor": "true", "limit": 1000, "page": page},
        )
        response.raise_for_status()
        results = response.json()["results"]
        rows += [
            {
                "station_id": r["id"], "name": r["name"],
                "lat": r["coordinates"]["latitude"], "lon": r["coordinates"]["longitude"],
                "provider": (r.get("provider") or {}).get("name"),
                "licences": "; ".join(x["name"] for x in r.get("licenses") or []),
                "first": (r.get("datetimeFirst") or {}).get("utc"),
                "last": (r.get("datetimeLast") or {}).get("utc"),
            }
            for r in results
        ]
        if len(results) < 1000:
            return pd.DataFrame(rows)
        page += 1


def archive_keys(session: requests.Session, station_id: int, year: int) -> list[str]:
    """Archive object keys for one station and year."""
    keys, token = [], None
    while True:
        params = {"list-type": "2",
                  "prefix": f"records/csv.gz/locationid={station_id}/year={year}/"}
        if token:
            params["continuation-token"] = token
        response = session.get(BUCKET, params=params, timeout=60)
        response.raise_for_status()
        root = ElementTree.fromstring(response.content)
        keys += [e.text for e in root.findall("s3:Contents/s3:Key", S3_NS)]
        token = root.findtext("s3:NextContinuationToken", namespaces=S3_NS)
        if not token:
            return keys


def to_standard_units(df: pd.DataFrame) -> pd.Series:
    """Concentrations in ug/m3 (CO in mg/m3); an unknown unit gives NaN rather than a guess."""
    unit = df["units"].str.replace("\u03bc", "\u00b5").str.replace("\u00b3", "3").str.lower()
    mass = df["parameter"].map(MOLAR_MASS)
    factor = pd.Series(float("nan"), index=df.index)
    factor[unit == "\u00b5g/m3"] = 1.0
    factor[unit == "mg/m3"] = 1000.0
    ppb = unit == "ppb"
    ppm = unit == "ppm"
    factor[ppb] = mass[ppb] / MOLAR_VOLUME_25C
    factor[ppm] = 1000 * mass[ppm] / MOLAR_VOLUME_25C
    factor[df["parameter"] == "co"] /= 1000.0
    # Recent Indian records label CO "ppb" but hold values near 1, which is mg/m3 in magnitude.
    # Ambient CO is hundreds of ppb, so such values are dropped, not converted.
    factor[(df["parameter"] == "co") & ppb & (df["value"] < 50)] = float("nan")
    return df["value"] * factor


def to_hourly(raw: pd.DataFrame) -> pd.DataFrame:
    """Hourly wide table in naive IST from archive rows, keeping values in ``VALID_RANGE``."""
    df = raw[raw["parameter"].isin(POLLUTANTS)].copy()
    df["value"] = to_standard_units(df)
    low, high = (df["parameter"].map({k: v[i] for k, v in VALID_RANGE.items()}) for i in (0, 1))
    df = df[df["value"].between(low, high)]
    time = pd.to_datetime(df["datetime"], utc=True).dt.tz_convert("Asia/Kolkata")
    # Archive stamps mark the end of the averaging period, so step back before flooring.
    df["time"] = (time.dt.tz_localize(None) - pd.Timedelta(seconds=1)).dt.floor("h")
    df = df.rename(columns={"location_id": "station_id"})
    wide = df.pivot_table(index=["station_id", "time"], columns="parameter", values="value",
                          aggfunc="mean")
    return wide.rename_axis(columns=None).reset_index()


def keys_in_range(keys: list[str], first, last) -> list[str]:
    """Keys whose file date (``...-YYYYMMDD.csv.gz``) lies between two days, inclusive."""
    low, high = (pd.Timestamp(d).strftime("%Y%m%d") for d in (first, last))
    found = ((re.search(r"-(\d{8})\.csv\.gz$", key), key) for key in keys)
    return [key for match, key in found if match and low <= match[1] <= high]


def download_station(session: requests.Session, station_id: int, first, last) -> pd.DataFrame:
    """Hourly data for a station between two days; empty if the archive has none."""
    years = range(pd.Timestamp(first).year, pd.Timestamp(last).year + 1)
    keys = [key for year in years for key in archive_keys(session, station_id, year)]
    frames = []
    for key in keys_in_range(keys, first, last):
        response = session.get(f"{BUCKET}/{key}", timeout=60)
        response.raise_for_status()
        frames.append(pd.read_csv(io.BytesIO(gzip.decompress(response.content))))
    if not frames:
        return pd.DataFrame(columns=["station_id", "time"])
    return to_hourly(pd.concat(frames, ignore_index=True))
