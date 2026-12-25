"""Utility Bill Refund Finder: recalculate bills from a published tariff and claim what is owed."""
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data"
OUT = ROOT / "outputs"
TARIFF = ROOT / "tariff"
CLAIM_DATE = "2026-12-01"
