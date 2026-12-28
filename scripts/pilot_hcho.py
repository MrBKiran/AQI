"""Does the HCHO hotspot belong to the fires? Checks on one season, after scripts 05 and 08.

Compares the burning period of one region with an equally long, earlier period with few fires, and
repeats the hotspot search with other thresholds. Writes pilot_hcho.png and CSV tables.
"""

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr
from _common import parser, setup
from matplotlib.colors import LinearSegmentedColormap
from scipy import stats

from aqi_india import hcho, plots
from aqi_india.grid import inside_boundary, region_mask

DIVERGING = LinearSegmentedColormap.from_list("blue_orange", [plots.BLUE, "#f2f2f2", plots.ORANGE])
BLOCK = 20  # cells; 2 degrees, for the spatial block bootstrap
COARSE = 5  # cells; 0.5 degrees, so that fires and drifting HCHO share a cell

p = parser(__doc__)
p.add_argument("--region", default="igp_northwest")
args = p.parse_args()
cfg = setup(args)
h, out = cfg["hcho"], cfg["paths"]["outputs"] / "pilot"
out.mkdir(parents=True, exist_ok=True)
india = gpd.read_file(cfg["paths"]["raw"] / "india.geojson")
span = slice(cfg["period"]["start"], cfg["period"]["end"])
with xr.open_dataset(cfg["paths"]["processed"] / "predictors.nc") as ds:
    names = ["hcho_col", "fire_count", "fire_modis_sp", "t2m"]
    ds = ds[names].sel(time=span).load()
mask = inside_boundary(ds.lat.values, ds.lon.values, india)
ds = ds.where(mask)
column = hcho.clean(ds["hcho_col"], h["min_valid_mol_m2"]) * hcho.MOL_M2_TO_MOLEC_CM2 / 1e15
regions = region_mask(ds.lat.values, ds.lon.values, cfg["regions"])

periods = pd.read_csv(cfg["paths"]["outputs"] / "hcho" / "periods.csv",
                      parse_dates=["start", "end"]).query("region == @args.region")
burn = periods.loc[periods["fires"].idxmax()]
burning = slice(burn["start"], burn["end"])
first = pd.Timestamp(cfg["period"]["start"])
before = slice(first, first + pd.Timedelta(days=int(burn["days"]) - 1))
if before.stop >= burn["start"]:
    raise SystemExit("the period needs as many days before the burning period as it has")


def spots(quantile=h["hotspot_quantile"], radius=h["gi_radius_cells"]):
    field = hcho.composite(column.sel(time=burning), h["min_valid_days"])
    labels, _ = hcho.hotspots(field, quantile, radius, h["fdr_alpha"], h["min_cluster_cells"])
    return field, labels


field, labels = spots()
fires = ds["fire_count"].sel(time=burning).sum("time")
main = int(hcho.hotspot_table(labels, field, fires, regions).set_index("hotspot")["area_km2"]
           .idxmax())

# 1. Change from the earlier period, inside the main hotspot and elsewhere.
early = hcho.composite(column.sel(time=before), h["min_valid_days"])
change = field - early
areas = {"main hotspot": labels == main, args.region: (regions == args.region) & mask,
         "rest of India": (regions != args.region) & (labels != main) & mask}
rows = []
for name, area in areas.items():
    both = area & change.notnull()
    row = {"area": name, "cells": int(both.sum())}
    row["hcho_before"], row["hcho_burning"] = (float(f.where(both).mean()) for f in (early, field))
    for label, window in (("before", before), ("burning", burning)):
        part = ds.sel(time=window)
        row[f"viirs_{label}"] = float(part["fire_count"].where(area).sum())
        row[f"modis_{label}"] = float(part["fire_modis_sp"].where(area).sum())
        row[f"t2m_c_{label}"] = float(part["t2m"].where(area).mean()) - 273.15
    rows.append(row)
comparison = pd.DataFrame(rows)
comparison.to_csv(out / "hcho_change.csv", index=False)

# 2. Where fires rose more, did HCHO rise more? Whole 2 degree blocks are resampled, since
# neighbouring cells are not independent.
fire_change = np.log1p(fires) - np.log1p(ds["fire_count"].sel(time=before).sum("time"))
both = xr.Dataset({"hcho": change, "fires": fire_change.where(change.notnull())})
coarse = both.coarsen(lat=COARSE, lon=COARSE, boundary="trim").mean()
table = coarse.to_dataframe().dropna().reset_index()
table["block"] = (table["lat"] // (BLOCK / 10)) * 1000 + table["lon"] // (BLOCK / 10)
groups = [g[["fires", "hcho"]].to_numpy() for _, g in table.groupby("block")]
rng = np.random.default_rng(cfg["seed"])
boot = [stats.spearmanr(*np.concatenate([groups[i] for i in rng.integers(0, len(groups),
        len(groups))]).T).statistic for _ in range(1000)]
rho = stats.spearmanr(table["fires"], table["hcho"]).statistic
low, high = np.quantile(boot, [0.025, 0.975])

# 3. Other thresholds. "Overlap" is the share of the default hotspot area that is found again.
rows = []
for quantile, radius in [(0.95, 3), (0.90, 3), (0.975, 3), (0.95, 1), (0.95, 5)]:
    _, other = spots(quantile, radius)
    found = hcho.hotspot_table(other, field, fires, regions)
    big = found.loc[found["area_km2"].idxmax()]
    rows.append({"quantile": quantile, "radius_cells": radius, "hotspots": len(found),
                 "largest_km2": big["area_km2"], "lat": big["lat"], "lon": big["lon"],
                 "share_of_fires": float(fires.where(other > 0).sum() / fires.sum()),
                 "overlap": float(((other > 0) & (labels > 0)).sum() / (labels > 0).sum())})
sensitivity = pd.DataFrame(rows)
sensitivity.to_csv(out / "hcho_sensitivity.csv", index=False)


def dates(window):
    return f"{pd.Timestamp(window.start):%-d %b} to {pd.Timestamp(window.stop):%-d %b}"


fig, axes = plt.subplots(1, 3, figsize=(15, 5.4), sharey=True, layout="constrained")
low_v, high_v = np.nanquantile(np.stack([early, field]), [0.02, 0.99])
for ax, values, title in ((axes[0], early, f"Before: {dates(before)}"),
                          (axes[1], field, f"Burning period: {dates(burning)}")):
    shown = ax.pcolormesh(ds.lon, ds.lat, values, cmap=plots.SEQUENTIAL, vmin=low_v, vmax=high_v,
                          shading="nearest", rasterized=True)
    ax.set_title(title)
limit = float(np.nanquantile(np.abs(change), 0.99))
diff = axes[2].pcolormesh(ds.lon, ds.lat, change, cmap=DIVERGING, vmin=-limit, vmax=limit,
                          shading="nearest", rasterized=True)
axes[2].set_title("Change")
for ax in axes:
    india.boundary.plot(ax=ax, color=plots.INK, linewidth=0.6)
    ax.set(xlim=(68, 98), ylim=(6, 38), xlabel="Longitude (°E)")
    ax.set_aspect(1 / np.cos(np.radians(22)))
for ax in axes[1:]:
    ax.contour(ds.lon, ds.lat, labels == main, levels=[0.5], colors=plots.INK, linewidths=1.4)
axes[1].legend(handles=[plt.Line2D([], [], color=plots.INK, lw=1.4, label="Main hotspot")],
               loc="upper right", frameon=False)
axes[0].set_ylabel("Latitude (°N)")
unit = "Tropospheric HCHO (10¹⁵ molec/cm²)"
fig.colorbar(shown, ax=axes[:2], shrink=0.7, extend="both", label=unit).outline.set_visible(False)
fig.colorbar(diff, ax=axes[2], shrink=0.7, extend="both", label=unit).outline.set_visible(False)
fig.suptitle(f"HCHO before and during burning, {pd.Timestamp(burning.start):%Y}", x=0.01,
             ha="left", fontweight="bold")
fig.supxlabel("Contains modified Copernicus Sentinel-5P data. Outline: Natural Earth.",
              fontsize=8, color=plots.MUTED, x=0.99, ha="right")
fig.savefig(out / "pilot_hcho.png")

print(comparison.round(2).T.to_string(header=False))
print(f"fire change vs HCHO change over {len(table)} cells of 0.5 deg in {len(groups)} blocks: "
      f"rho {rho:.2f} (95 % {low:.2f} to {high:.2f})")
print(sensitivity.round(2).to_string(index=False))
