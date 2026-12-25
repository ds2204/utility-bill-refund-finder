"""Expected values are worked out by hand from the published leaves, not taken from the engine."""
import datetime as dt
from decimal import Decimal

import pytest

from refund_finder.engine import Determinants, on_hold, period, price

D = Decimal


def det(month, sc, kwh, kw, tension="LT", **kw_args):
    m = dt.date.fromisoformat(month + "-01")
    return Determinants(m, sc, tension, kwh, kw, summer=m.month in (6, 7, 8, 9), **kw_args)


def test_sc2_summer_2025():
    # 33.00 + 1000 x 0.1990 = 232.00; SBC from 1 July 2025 is 1000 x 0.0047 = 4.70
    b = price(det("2025-07", "SC2", 1000, 8))
    assert (b["customer"], b["energy"], b["sbc"]) == (D("33.00"), D("199.00"), D("4.70"))
    assert b["sales_tax"] == D("21.01")  # 236.70 x 8.875% = 21.007
    assert b["total"] == D("257.71")


def test_sc9_before_2024_has_a_flat_first_5_kw():
    # Jan 2022 low tension: 176.57 + 95 x 24.59 = 2512.62; energy 30000 x 0.0210
    b = price(det("2022-01", "SC9", 30000, 100))
    assert (b["customer"], b["demand"], b["energy"]) == (D("0.00"), D("2512.62"), D("630.00"))


def test_sc9_minimum_is_the_first_5_kw_charge():
    assert price(det("2022-01", "SC9", 100, 2))["demand"] == D("176.57")


def test_sc9_from_2024_bills_every_kw_plus_a_customer_charge():
    b = price(det("2025-06", "SC9", 30000, 100))
    assert (b["customer"], b["demand"]) == (D("71.00"), D("4280.00"))


def test_high_tension_is_cheaper():
    lo, hi = (price(det("2026-05", "SC9", 90000, 400, t))["demand"] for t in ("LT", "HT"))
    assert (lo, hi) == (D("13800.00"), D("8468.00"))


def test_march_2026_adds_a_per_kw_surcharge():
    # 30000 x 0.0039 = 117.00, plus 100 x 1.61 = 161.00 from March
    assert price(det("2026-02", "SC9", 30000, 100))["sbc"] == D("117.00")
    assert price(det("2026-03", "SC9", 30000, 100))["sbc"] == D("278.00")


@pytest.mark.parametrize("day,rev", [("2023-07-01", 15), ("2023-08-01", 17), ("2026-01-01", 20), ("2026-02-01", 22)])
def test_rates_change_on_the_effective_date(day, rev):
    assert period("SC9", dt.date.fromisoformat(day))["revision"] == rev


def test_months_with_an_unread_leaf_are_on_hold():
    assert on_hold("SC9", dt.date(2024, 3, 1)) and not on_hold("SC9", dt.date(2024, 4, 1))
    assert on_hold("SC2", dt.date(2024, 2, 1)) and not on_hold("SC2", dt.date(2024, 3, 1))


def test_no_rates_before_2021():
    with pytest.raises(ValueError):
        period("SC2", dt.date(2020, 12, 1))
