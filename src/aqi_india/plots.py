"""Figures: maps, validation scatter, time series."""

from __future__ import annotations

import geopandas as gpd
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import xarray as xr
from matplotlib.colors import BoundaryNorm, LinearSegmentedColormap, ListedColormap

from .aqi import CATEGORIES, CATEGORY_EDGES

INK, MUTED, GRID_LINE = "#191919", "#666666", "#e4e4e4"
BLUE, ORANGE = "#257de0", "#f47230"
SEQUENTIAL = LinearSegmentedColormap.from_list(
    "blue", ["#cce3fd", "#9dc8f7", "#6aabf1", "#338ced", "#2370cd", "#1757ac", "#0e3d7e"])
# Colours close to CPCB's public AQI bulletin, always shown with category names beside them.
AQI_COLOURS = ["#00a650", "#a3c853", "#fff200", "#f89c1c", "#ee3e36", "#af2d24"]

plt.rcParams.update({
    "font.size": 10, "text.color": INK, "axes.labelcolor": MUTED, "xtick.color": MUTED,
    "ytick.color": MUTED, "axes.edgecolor": GRID_LINE, "axes.titlelocation": "left",
    "axes.titlesize": 12, "axes.titleweight": "bold", "axes.spines.top": False,
    "axes.spines.right": False, "savefig.dpi": 200, "savefig.bbox": "tight",
})


def region_label(name: str) -> str:
    """Readable form of a config region name."""
    return name.replace("_", " ").capitalize().replace("Igp", "IGP")


def _note(ax, synthetic: bool, top: bool = False) -> None:
    if synthetic:
        ax.text(0.99, 0.97 if top else 0.01, "SYNTHETIC DATA", transform=ax.transAxes,
                ha="right", va="top" if top else "bottom",
                fontsize=9, fontweight="bold", color=INK,
                bbox={"facecolor": "white", "edgecolor": "none", "alpha": 0.8, "pad": 2})


def _frame(ax, field: xr.DataArray, boundary: gpd.GeoDataFrame | None) -> None:
    if boundary is not None:
        boundary.boundary.plot(ax=ax, color=INK, linewidth=0.7)
    half = float(field.lat[1] - field.lat[0]) / 2
    ax.set(xlim=(field.lon.min() - half, field.lon.max() + half),
           ylim=(field.lat.min() - half, field.lat.max() + half),
           xlabel="Longitude (°E)", ylabel="Latitude (°N)")
    ax.set_aspect(1 / np.cos(np.radians(float(field.lat.mean()))))


def aqi_map(aqi: xr.DataArray, title: str, boundary=None, synthetic: bool = False):
    """AQI map in CPCB's six categories."""
    fig, ax = plt.subplots(figsize=(7, 6))
    norm = BoundaryNorm(CATEGORY_EDGES, len(CATEGORIES))
    mesh = ax.pcolormesh(aqi.lon, aqi.lat, aqi, cmap=ListedColormap(AQI_COLOURS), norm=norm,
                         shading="nearest", rasterized=True)
    _frame(ax, aqi, boundary)
    middle = [(a + b) / 2 for a, b in zip(CATEGORY_EDGES, CATEGORY_EDGES[1:], strict=False)]
    bar = fig.colorbar(mesh, ax=ax, ticks=middle, spacing="uniform", shrink=0.8)
    labels = [f"{c} ({lo + (lo > 0)}–{hi})" for c, lo, hi in
              zip(CATEGORIES, CATEGORY_EDGES, CATEGORY_EDGES[1:], strict=False)]
    bar.ax.set_yticklabels(labels)
    bar.ax.tick_params(length=0)
    bar.outline.set_visible(False)
    ax.set_title(title)
    _note(ax, synthetic)
    return fig


def field_map(
    field: xr.DataArray, title: str, label: str, boundary=None,
    hotspots: xr.DataArray | None = None,
    wind: tuple[xr.DataArray, xr.DataArray] | None = None, paths: pd.DataFrame | None = None,
    synthetic: bool = False,
):
    """Sequential map with optional hotspot outlines, wind arrows and trajectories."""
    fig, ax = plt.subplots(figsize=(7, 6))
    low, high = np.nanquantile(field, [0.02, 0.98])
    mesh = ax.pcolormesh(field.lon, field.lat, field, cmap=SEQUENTIAL, vmin=low, vmax=high,
                         shading="nearest", rasterized=True)
    bar = fig.colorbar(mesh, ax=ax, shrink=0.8, extend="both", label=label)
    bar.outline.set_visible(False)
    handles = []
    if hotspots is not None and int(hotspots.max()) > 0:
        ax.contour(field.lon, field.lat, hotspots > 0, levels=[0.5], colors=ORANGE, linewidths=2)
        handles.append(plt.Line2D([], [], color=ORANGE, lw=2, label="Hotspot"))
    if paths is not None:
        for _, p in paths.groupby("particle"):
            ax.plot(p.lon, p.lat, color=INK, linewidth=1.2)
        handles.append(plt.Line2D([], [], color=INK, lw=1.2, label="Back-trajectory"))
    if wind is not None:
        u, v = wind
        k = max(1, u.sizes["lon"] // 14)
        q = ax.quiver(u.lon[::k], u.lat[::k], u[::k, ::k], v[::k, ::k], color=MUTED, width=0.003)
        ax.quiverkey(q, 0.88, -0.09, 5, "5 m/s", labelpos="E", color=MUTED)
    if handles:
        ax.legend(handles=handles, loc="upper right", framealpha=0.9, edgecolor="none")
    _frame(ax, field, boundary)
    ax.set_title(title)
    _note(ax, synthetic)
    return fig


def validation_scatter(observed, predicted, metrics: dict, label: str, synthetic: bool = False):
    """Predicted against observed as a density plot, with the 1:1 line and the scores."""
    o, p = np.asarray(observed, float), np.asarray(predicted, float)
    ok = np.isfinite(o) & np.isfinite(p)
    top = float(np.quantile(np.r_[o[ok], p[ok]], 0.995))
    fig, ax = plt.subplots(figsize=(5.4, 4.8))
    mesh = ax.hexbin(o[ok], p[ok], gridsize=40, extent=(0, top, 0, top), cmap=SEQUENTIAL,
                     mincnt=1, bins="log")
    fig.colorbar(mesh, ax=ax, label="Station-days", shrink=0.8).outline.set_visible(False)
    ax.plot([0, top], [0, top], color=MUTED, linewidth=1, linestyle="--")
    text = (f"n = {metrics['n']:,}\nRMSE = {metrics['rmse']:.1f}\nMAE = {metrics['mae']:.1f}\n"
            f"R = {metrics['r']:.2f}")
    ax.text(0.03, 0.97, text, transform=ax.transAxes, va="top")
    ax.set(xlim=(0, top), ylim=(0, top), xlabel=f"Observed {label}", ylabel=f"Predicted {label}",
           title="Held-out stations")
    ax.set_aspect("equal")
    _note(ax, synthetic)
    return fig


def fire_hcho_series(fires: pd.Series, hcho: pd.Series, periods: pd.DataFrame, title: str,
                     synthetic: bool = False):
    """Fires and HCHO on separate, aligned panels with burning periods shaded."""
    fig, axes = plt.subplots(2, 1, figsize=(8, 4.8), sharex=True)
    axes[0].bar(fires.index, fires, width=1.0, color=ORANGE)
    axes[0].set(ylabel="Fires per day", title=title)
    axes[1].plot(hcho.index, hcho, color=BLUE, linewidth=2)
    axes[1].set_ylabel("HCHO\n(10¹⁵ molec/cm²)")
    for ax in axes:
        for p in periods.itertuples():
            ax.axvspan(p.start, p.end, color="#efefef", zorder=0)
        ax.grid(axis="y", color=GRID_LINE, linewidth=0.7)
        ax.set_axisbelow(True)
    fig.autofmt_xdate()
    fig.text(0.99, 0.01, "Shaded: burning period", ha="right", color=MUTED, fontsize=9)
    _note(axes[1], synthetic, top=True)
    return fig
