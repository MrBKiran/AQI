"""Fires and station PM2.5 for a period, from FIRMS and OpenAQ only (no Earth Engine needed).

Run scripts 00, 02 and 03 first. Writes pilot_overview.png and two CSV tables.
"""

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
from _common import parser, setup
from matplotlib.colors import LogNorm

from aqi_india import plots
from aqi_india.aqi import aqi_from_concentrations, category, daily_from_hourly
from aqi_india.data import firms
from aqi_india.grid import bin_points, make_grid, region_mask

REGION = "igp_northwest"

cfg = setup(parser(__doc__).parse_args())
raw, out = cfg["paths"]["raw"], cfg["paths"]["outputs"] / "pilot"
out.mkdir(parents=True, exist_ok=True)
start, end = (pd.Timestamp(cfg["period"][k]) for k in ("start", "end"))
days = pd.date_range(start, end)
india = gpd.read_file(raw / "india.geojson")

fires = {}
for source in cfg["fires"]["sources"]:
    table = pd.concat([pd.read_parquet(f) for f in (raw / "firms").glob(f"{source}_*.parquet")])
    table = table.drop_duplicates(["lat", "lon", "time_ist", "satellite"])
    table = firms.filter_vegetation_fires(table, cfg["fires"]["min_modis_confidence"])
    table = table[table["date"].isin(days)]
    inside = gpd.points_from_xy(table["lon"], table["lat"], crs=4326)
    fires[source] = table[inside.within(india.union_all())]

hourly = [pd.read_parquet(f) for f in (raw / "openaq").glob("hourly_*.parquet")]
daily = daily_from_hourly(pd.concat([h for h in hourly if len(h)], ignore_index=True))
daily = daily[daily["date"].isin(days)]
stations = pd.read_parquet(raw / "openaq" / "stations.parquet")[["station_id", "lat", "lon"]]
daily = daily.merge(stations, on="station_id", validate="m:1")
pollutants = [p for p in cfg["targets"] if p in daily]
daily["aqi"] = aqi_from_concentrations({p: daily[p].to_numpy() for p in pollutants})

# Fires by region and sensor.
coarse = {**cfg["grid"], "resolution": 0.25}
lat, lon = make_grid(coarse)
regions = region_mask(lat, lon, cfg["regions"])
counts = {}
for source, table in fires.items():
    total = bin_points(table, coarse, days).sum("time")
    counts[source] = {name: int(total.where(regions == name).sum()) for name in cfg["regions"]}
    counts[source]["all India"] = len(table)
counts = pd.DataFrame(counts).rename_axis("region")
counts.to_csv(out / "fires_by_region.csv")

# Daily series for one burning region.
west, south, east, north = cfg["regions"][REGION]


def in_region(t):
    return (t["lon"] >= west) & (t["lon"] < east) & (t["lat"] >= south) & (t["lat"] < north)


primary = fires[cfg["fires"]["primary"]]
series = pd.DataFrame(index=days)
series["fires"] = primary[in_region(primary)].groupby("date").size().reindex(days, fill_value=0)
near = daily[in_region(daily)]
series["pm25_median"] = near.groupby("date")["pm25"].median()
series["stations"] = near.groupby("date")["pm25"].count()
series.rename_axis("date").to_csv(out / f"series_{REGION}.csv")

fig = plt.figure(figsize=(11, 8.6))
layout = fig.add_gridspec(3, 2, height_ratios=[3.2, 1, 1], hspace=0.6, wspace=0.25)
left, right = fig.add_subplot(layout[0, 0]), fig.add_subplot(layout[0, 1])
fine_lat, fine_lon = make_grid(coarse)
grid = bin_points(primary, coarse, days).sum("time")
mesh = left.pcolormesh(fine_lon, fine_lat, grid.where(grid > 0), cmap=plots.SEQUENTIAL,
                       norm=LogNorm(vmin=1, vmax=float(grid.max())), shading="nearest")
bar = fig.colorbar(mesh, ax=left, shrink=0.8, label="Detections per 0.25° cell")
bar.outline.set_visible(False)
left.set_title("VIIRS fire detections")
mean = daily.dropna(subset=["pm25"]).groupby("station_id").agg(
    pm25=("pm25", "mean"), lat=("lat", "first"), lon=("lon", "first"), n=("pm25", "size"))
mean = mean[mean["n"] >= len(days) / 2]
dots = right.scatter(mean["lon"], mean["lat"], c=mean["pm25"], cmap=plots.SEQUENTIAL, s=22,
                     edgecolors="white", linewidths=0.5, vmin=0,
                     vmax=float(np.ceil(mean["pm25"].quantile(0.95) / 10) * 10))
fig.colorbar(dots, ax=right, shrink=0.8, extend="max",
             label="Mean PM2.5 (µg/m³)").outline.set_visible(False)
right.set_title(f"PM2.5 at {len(mean)} stations")
for ax in (left, right):
    india.boundary.plot(ax=ax, color=plots.INK, linewidth=0.6)
    ax.set(xlim=(68, 98), ylim=(6, 38), xlabel="Longitude (°E)", ylabel="Latitude (°N)")
    ax.set_aspect(1 / np.cos(np.radians(22)))

top, bottom = fig.add_subplot(layout[1, :]), fig.add_subplot(layout[2, :])
top.bar(days, series["fires"], width=1.0, color=plots.ORANGE, edgecolor="white", linewidth=0.5)
top.set_ylabel("Fires per day")
top.set_title(f"{plots.region_label(REGION)}: daily fires and median station PM2.5")
bottom.plot(days, series["pm25_median"], color=plots.BLUE, linewidth=2)
bottom.set_ylabel("PM2.5 (µg/m³)")
bottom.set_ylim(0)
for ax in (top, bottom):
    ax.set_xlim(days[0] - pd.Timedelta(days=1), days[-1] + pd.Timedelta(days=1))
    ax.grid(axis="y", color=plots.GRID_LINE, linewidth=0.7)
    ax.set_axisbelow(True)
top.tick_params(labelbottom=False)
fig.suptitle(f"{start:%-d %b} to {end:%-d %b %Y}", x=0.125, ha="left", fontweight="bold")
fig.text(0.9, 0.04, "Fires: NASA FIRMS. Stations: CPCB via OpenAQ. Outline: Natural Earth.",
         ha="right", color=plots.MUTED, fontsize=8)
fig.savefig(out / "pilot_overview.png")

share = pd.Series(category(daily["aqi"])).value_counts(normalize=True).mul(100).round(1)
print(counts.to_string())
print(f"stations with data {daily.station_id.nunique()}, station-days {len(daily):,}, "
      f"with AQI {int(daily.aqi.notna().sum()):,}")
print("AQI category share (%):", share.to_dict())
print(series.resample("MS").agg({"fires": "sum", "pm25_median": "mean"}).round(1).to_string())
peak = series.fires.idxmax()
print("peak fire day", peak.date(), int(series.fires.max()))
print("rank correlation fires vs same-day median PM2.5:",
      round(series.fires.corr(series.pm25_median, method="spearman"), 2))
print("station-days with CO below 0.05 mg/m3 (%):",
      round(100 * float((daily.co.dropna() < 0.05).mean()), 1))
print("max daily PM2.5 / PM10:", round(daily.pm25.max()), round(daily.pm10.max()))
