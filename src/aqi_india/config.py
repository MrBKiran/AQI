"""Load the study configuration."""

from __future__ import annotations

import os
from pathlib import Path

import yaml

DEFAULT_CONFIG = Path(__file__).resolve().parents[2] / "configs" / "default.yaml"


def load_config(path: str | Path | None = None) -> dict:
    """Read a YAML config, using ``configs/default.yaml`` when no path is given."""
    with open(path or DEFAULT_CONFIG) as handle:
        cfg = yaml.safe_load(handle)
    if cfg["model"]["patch_cells"] % 2 == 0:
        raise ValueError("model.patch_cells must be odd so that a station sits in the centre cell")
    return cfg


def require_env(name: str) -> str:
    """Return a credential from the environment, or explain how to supply it."""
    value = os.environ.get(name, "").strip()
    if not value:
        raise RuntimeError(f"{name} is not set. See .env.example and docs/data_sources.md.")
    return value
