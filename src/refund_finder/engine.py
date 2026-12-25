"""Rate engine used by the audit: price one month's delivery bill from the dated tariff rules."""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

import yaml

from . import TARIFF

LINES = ("customer", "demand", "energy", "sbc", "sales_tax")


def D(x) -> Decimal:
    return Decimal(str(x))


def cents(x: Decimal) -> Decimal:
    return x.quantize(Decimal("0.01"), ROUND_HALF_UP)


@lru_cache
def tariff() -> dict:
    return yaml.safe_load((TARIFF / "rates.yaml").read_text())


def period(section: str, month: dt.date) -> dict:
    """The rate period in force on the first of the month."""
    hits = [p for p in tariff()[section]["periods"] if p["from"] <= month]
    if not hits:
        raise ValueError(f"No {section} rates loaded for {month}")
    return hits[-1]


def previous_period(section: str, month: dt.date) -> dict | None:
    hits = [p for p in tariff()[section]["periods"] if p["from"] <= month]
    return hits[-2] if len(hits) > 1 else None


def is_summer(month: dt.date) -> bool:
    return month.month in tariff()["summer_months"]


def on_hold(sc: str, month: dt.date) -> bool:
    return bool(period(sc, month).get("hold"))


@dataclass(frozen=True)
class Determinants:
    """Everything that decides the price of one month."""

    month: dt.date
    sc: str  # "SC2" or "SC9"
    tension: str  # "LT" or "HT" (SC9 only)
    kwh: float
    kw: float
    summer: bool
    sbc_mode: str = "current"  # current | stale | double
    taxed: bool = True


def sbc_charge(d: Determinants) -> Decimal:
    p = previous_period("SBC", d.month) if d.sbc_mode == "stale" else period("SBC", d.month)
    amt = D(p["per_kwh"]) * D(d.kwh)
    if d.sc == "SC2":
        amt += D(p.get("sc2_per_kwh", 0)) * D(d.kwh)
    else:
        amt += D(p.get("sc9_per_kw", 0)) * D(d.kw)
    return amt * (2 if d.sbc_mode == "double" else 1)


def price(d: Determinants) -> dict[str, Decimal]:
    season = "summer" if d.summer else "other"
    p = period(d.sc, d.month)
    if d.sc == "SC2":
        out = {
            "customer": D(p["customer"]),
            "demand": D(0),
            "energy": D(p[f"energy_{season}"]) * D(d.kwh),
        }
    else:
        r = p[d.tension]
        kw = D(d.kw)
        if f"first5_{season}" in r:  # flat charge covers the first 5 kW, and is the minimum
            demand = D(r[f"first5_{season}"]) + max(kw - 5, D(0)) * D(r[f"kw_{season}"])
        else:
            demand = kw * D(r[f"kw_{season}"])
        out = {"customer": D(r["customer"]), "demand": demand, "energy": D(r["energy"]) * D(d.kwh)}
    out["sbc"] = sbc_charge(d)
    out = {k: cents(v) for k, v in out.items()}
    subtotal = sum(out.values(), D(0))
    out["sales_tax"] = cents(subtotal * D(tariff()["sales_tax"]["rate"])) if d.taxed else D(0)
    out["total"] = subtotal + out["sales_tax"]
    return out
