"""Arguments shared by the scripts."""

import argparse
from pathlib import Path

from aqi_india.config import load_config


def parser(description: str) -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--config", help="YAML file (default: configs/default.yaml)")
    p.add_argument("--start", help="first day, YYYY-MM-DD (default: from the config)")
    p.add_argument("--end", help="last day, YYYY-MM-DD (default: from the config)")
    return p


def setup(args) -> dict:
    cfg = load_config(args.config)
    cfg["period"] = {"start": str(args.start or cfg["period"]["start"]),
                     "end": str(args.end or cfg["period"]["end"])}
    cfg["paths"] = {k: Path(v) for k, v in cfg["paths"].items()}
    return cfg


def bbox(cfg: dict) -> tuple:
    return tuple(cfg["grid"][k] for k in ("west", "south", "east", "north"))
