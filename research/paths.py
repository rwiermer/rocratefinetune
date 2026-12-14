"""Locations for checkout-only experiments. Keep the installed app independent."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "research/data"
RESULTS = ROOT / "research/results"
MODELS = ROOT / "models"
