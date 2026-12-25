"""Create synthetic accounts, 30-minute meter data and bills, with known errors planted.

This module plays the utility. It prices bills with its own short function rather than the
audit's engine, so a bug in one shows up as a disagreement instead of cancelling out.
"""
from __future__ import annotations

import datetime as dt

import numpy as np
import pandas as pd
import yaml

from . import DATA, TARIFF

SEED = 42
MONTHS = pd.period_range("2021-01", "2026-11", freq="M")

# id, type, class, tension, typical peak kW, meters, tax-exempt certificate date
ACCOUNTS = [
    (1001, "Restaurant", "SC9", "LT", 62, 1, None), (1002, "Office", "SC9", "LT", 210, 1, None),
    (1003, "Hospital", "SC9", "HT", 780, 1, "2019-05-01"), (1004, "Bakery", "SC2", "LT", 7.6, 1, None),
    (1005, "Retail", "SC2", "LT", 6.2, 1, None), (1006, "Hotel", "SC9", "HT", 540, 1, None),
    (1007, "Nursing home", "SC9", "LT", 185, 1, "2018-03-01"), (1008, "Warehouse", "SC9", "LT", 95, 1, None),
    (1009, "Dental office", "SC2", "LT", 5.4, 1, None), (1010, "Grocery", "SC9", "LT", 148, 1, None),
    (1011, "Office", "SC9", "LT", 118, 1, None), (1012, "University building", "SC9", "HT", 690, 1, "2017-08-01"),
    (1013, "Laundry", "SC2", "LT", 7.9, 1, None), (1014, "Print shop", "SC9", "LT", 14.5, 1, None),
    (1015, "Manufacturer", "SC9", "HT", 720, 1, None), (1016, "Apartment house", "SC9", "LT", 88, 2, None),
    (1017, "Office", "SC9", "LT", 330, 2, None), (1018, "House of worship", "SC9", "LT", 41, 1, "2016-01-01"),
    (1019, "Restaurant", "SC9", "LT", 54, 1, None), (1020, "Gym", "SC9", "LT", 73, 1, None),
    (1021, "Retail", "SC9", "LT", 36, 1, None), (1022, "Cold storage", "SC9", "LT", 260, 1, None),
    (1023, "Office", "SC9", "LT", 175, 1, None), (1024, "Cafe", "SC2", "LT", 6.8, 1, None),
    (1025, "Theater", "SC9", "LT", 132, 1, None), (1026, "Medical office", "SC9", "LT", 48, 1, None),
    (1027, "Data room", "SC9", "HT", 410, 1, None), (1028, "Auto shop", "SC2", "LT", 6.9, 1, None),
    (1029, "Supermarket", "SC9", "LT", 225, 2, None), (1030, "Office", "SC9", "LT", 64, 1, None),
    (1031, "Salon", "SC2", "LT", 5.8, 1, None), (1032, "Museum", "SC9", "LT", 290, 1, "2023-09-01"),
    (1033, "Storage", "SC9", "LT", 13.0, 1, None), (1034, "Restaurant", "SC9", "LT", 58, 1, None),
    (1035, "Retail", "SC9", "LT", 27, 1, None), (1036, "Hotel", "SC9", "LT", 310, 1, None),
    (1037, "Office", "SC9", "HT", 610, 1, None), (1038, "Florist", "SC2", "LT", 4.1, 1, None),
    (1039, "Brewery", "SC9", "LT", 105, 1, None), (1040, "Pharmacy", "SC2", "LT", 6.5, 1, None),
]
# Accounts that share a building, so one meter can be mistaken for another.
BUILDINGS = {1011: "B-11", 1023: "B-11", 1021: "B-21", 1025: "B-21", 1030: "B-30", 1039: "B-30",
             1035: "B-35", 1036: "B-35", 1026: "B-26", 1034: "B-26"}
# Real changes in how a customer uses power: (account, first month, multiplier, last month or None)
LOAD_CHANGES = [
    (1004, "2021-09", 2.9, None), (1013, "2022-05", 2.3, None), (1028, "2023-10", 3.4, None),  # outgrew SC 2
    (1014, "2022-02", 0.24, None), (1033, "2023-03", 0.27, None),  # shrank below SC 9
    (1024, "2023-07", 1.9, "2023-07"),  # one month over 10 kW: stays on SC 2
    (1035, "2024-02", 0.13, "2024-12"),  # 11 months under 5 kW: stays on SC 9
    (1020, "2023-08", 1.7, "2023-08"), (1022, "2025-07", 1.4, "2025-08"),  # real spikes
]
# Planted billing errors: (account, type, first month, last month, other account)
ERRORS = [
    (1004, "CLASS_SHOULD_BE_SC9", "2021-11", "2026-11", None),
    (1013, "CLASS_SHOULD_BE_SC9", "2022-07", "2024-09", None),
    (1028, "CLASS_SHOULD_BE_SC9", "2023-12", "2026-11", None),
    (1014, "CLASS_SHOULD_BE_SC2", "2023-02", "2026-11", None),
    (1033, "CLASS_SHOULD_BE_SC2", "2024-03", "2025-10", None),
    (1015, "WRONG_TENSION", "2022-04", "2023-09", None),
    (1037, "WRONG_TENSION", "2024-06", "2026-02", None),
    (1011, "WRONG_METER", "2021-08", "2023-01", 1023),
    (1021, "WRONG_METER", "2025-02", "2025-10", 1025),
    (1030, "WRONG_METER", "2023-11", "2025-12", 1039),
    (1036, "WRONG_METER", "2024-05", "2024-07", 1035),  # an UNDERcharge
    (1016, "NON_COINCIDENT", "2026-02", "2026-11", None),
    (1017, "NON_COINCIDENT", "2026-02", "2026-11", None),
    (1022, "SBC_STALE_RATE", "2025-07", "2025-12", None),
    (1006, "SBC_CHARGED_TWICE", "2022-09", "2023-10", None),
    (1002, "WRONG_SEASON", "2022-10", "2022-10", None),
    (1010, "WRONG_SEASON", "2025-05", "2025-05", None),
    (1007, "TAX_EXEMPT_CHARGED", "2021-06", "2026-04", None),
    (1012, "TAX_EXEMPT_CHARGED", "2024-11", "2025-08", None),
    (1032, "TAX_EXEMPT_CHARGED", "2023-10", "2024-12", None),
    (1018, "TAX_EXEMPT_CHARGED", "2024-01", "2026-11", None),
    (1018, "WRONG_SEASON", "2024-10", "2024-10", None),  # two errors on one bill
    (1008, "UNLISTED_KEYING", "2023-05", "2023-05", None),  # not in the audit's catalogue
    (1019, "UNLISTED_KEYING", "2025-03", "2025-03", None),
]
ROUND_THE_CLOCK = {"Hospital", "Nursing home", "Hotel", "Cold storage", "Data room", "Apartment house"}


def in_range(m: pd.Period, start: str, end: str | None) -> bool:
    return m >= pd.Period(start) and (end is None or m <= pd.Period(end))


def load_curve(rng, kind: str, peak: float, month: pd.Period, phase: float) -> np.ndarray:
    """30-minute kW readings for one month."""
    days = month.days_in_month
    hour = np.tile(np.arange(48) / 2, days)
    weekend = np.repeat([(month.start_time + pd.Timedelta(days=i)).weekday() >= 5 for i in range(days)], 48)
    base, width = (0.55, 6.0) if kind in ROUND_THE_CLOCK else (0.22, 3.6)
    shape = base + (1 - base) * np.exp(-((hour - 13.5 - phase) ** 2) / (2 * width**2))
    season = 0.80 + 0.20 * np.cos((month.month - 7.5) / 12 * 2 * np.pi)
    quiet = kind in {"Office", "Dental office", "Medical office", "University building"}
    return peak * season * shape * np.where(weekend & quiet, 0.45, 1.0) * rng.normal(1.0, 0.045, 48 * days)


def utility_bill(rates, month, sc, tension, kwh, kw, summer, sbc, taxed):
    """The utility's billing system. Written separately from engine.price on purpose."""
    day = dt.date(month.year, month.month, 1)
    pick = lambda name, back=0: [p for p in rates[name]["periods"] if p["from"] <= day][-1 - back]  # noqa: E731
    row, s = pick(sc), "summer" if summer else "other"
    if sc == "SC2":
        cust, dem, en = row["customer"], 0.0, row[f"energy_{s}"] * kwh
    else:
        row = row[tension]
        cust, en = row["customer"], row["energy"] * kwh
        dem = row[f"kw_{s}"] * kw
        if row.get(f"first5_{s}"):
            dem = row[f"first5_{s}"] + (row[f"kw_{s}"] * (kw - 5) if kw > 5 else 0)
    sr = pick("SBC", 1 if sbc == "stale" else 0)
    sb = sr["per_kwh"] * kwh + (sr.get("sc2_per_kwh", 0) * kwh if sc == "SC2" else sr.get("sc9_per_kw", 0) * kw)
    sb *= 2 if sbc == "double" else 1
    r2 = lambda x: int(x * 100 + 0.5 + 1e-7) / 100  # noqa: E731
    lines = [r2(cust), r2(dem), r2(en), r2(sb)]
    sub = round(sum(lines), 2)
    tax = r2(sub * rates["sales_tax"]["rate"]) if taxed else 0.0
    return [*lines, tax, round(sub + tax, 2)]


def run() -> None:
    rng = np.random.default_rng(SEED)
    rates = yaml.safe_load((TARIFF / "rates.yaml").read_text())
    DATA.mkdir(exist_ok=True)

    readings, intervals, usage = [], [], {}
    for acct, kind, _, _, peak, n, _ in ACCOUNTS:
        for m in MONTHS:
            scale = peak
            for a, start, mult, end in LOAD_CHANGES:
                if a == acct and in_range(m, start, end):
                    scale *= mult
            curves = []
            for i in range(n):
                share = 1.0 if n == 1 else (0.6, 0.55)[i]
                c = np.round(load_curve(rng, kind, scale * share, m, 0 if n == 1 else (-3.5, 4.5)[i]), 1 if scale > 20 else 2)
                curves.append(c)
                meter = f"M{acct}-{i + 1}"
                readings.append((meter, acct, str(m), round(c.sum() / 2, 0), round(c.max(), 2)))
                if n > 1:
                    ts = pd.date_range(m.start_time, periods=len(c), freq="30min")
                    intervals.append(pd.DataFrame({"meter_id": meter, "interval_start": ts, "kw": c}))
            usage[acct, m] = {
                "kwh": sum(round(c.sum() / 2, 0) for c in curves),
                "sum_kw": round(sum(round(c.max(), 2) for c in curves), 2),
                "coin_kw": round(float(np.sum(curves, axis=0).max()), 2),
            }

    bills, key = [], []
    n_no = 0
    for acct, _, sc0, ten0, _, n, cert in ACCOUNTS:
        errs = [e for e in ERRORS if e[0] == acct]
        for m in MONTHS:
            u = usage[acct, m]
            true_sc = sc0
            for a, t, start, *_ in ERRORS:  # class the tariff calls for, from the storyline
                if a == acct and t.startswith("CLASS") and m >= pd.Period(start):
                    true_sc = t[-3:]
            summer = 6 <= m.month <= 9
            exempt = cert is not None and pd.Period(cert[:7]) <= m
            true_kw = u["coin_kw"] if n > 1 and m >= pd.Period("2026-02") else u["sum_kw"]
            right = [true_sc, ten0, u["kwh"], true_kw, summer, "current", not exempt]
            billed, causes = list(right), []
            for _, t, start, end, other in errs:
                if not in_range(m, start, end):
                    continue
                causes.append(t)
                if t.startswith("CLASS"):
                    billed[0] = sc0
                elif t == "WRONG_TENSION":
                    billed[1] = "LT"
                elif t == "WRONG_METER":
                    billed[3] = usage[other, m]["sum_kw"]
                elif t == "NON_COINCIDENT":
                    billed[3] = u["sum_kw"]
                elif t == "SBC_STALE_RATE":
                    billed[5] = "stale"
                elif t == "SBC_CHARGED_TWICE":
                    billed[5] = "double"
                elif t == "WRONG_SEASON":
                    billed[4] = True
                elif t == "TAX_EXEMPT_CHARGED":
                    billed[6] = True
                elif t == "UNLISTED_KEYING":
                    billed[3] = round(true_kw * 1.27, 2)
            n_no += 1
            b, r = utility_bill(rates, m, *billed), utility_bill(rates, m, *right)
            bill_id = f"BL{n_no:05d}"
            bills.append((bill_id, acct, str(m), str((m + 1).start_time.date()), billed[0],
                          billed[1] if billed[0] == "SC9" else "", billed[2], billed[3], *b))
            if causes:
                key.append((bill_id, acct, str(m), "+".join(causes), r[-1], round(b[-1] - r[-1], 2)))

    pd.DataFrame([(a, f"{k} {a}", k, sc, t, BUILDINGS.get(a, f"B-{a}"), n, c or "")
                  for a, k, sc, t, _, n, c in ACCOUNTS],
                 columns=["account_id", "customer", "type", "opening_class", "service_tension", "building_id",
                          "ami_meters", "st119_certificate_date"]).to_csv(DATA / "accounts.csv", index=False)
    pd.DataFrame(readings, columns=["meter_id", "account_id", "month", "kwh", "max_kw"]
                 ).to_csv(DATA / "meter_readings.csv", index=False)
    pd.concat(intervals).to_csv(DATA / "interval_multi_meter.csv.gz", index=False,
                                compression={"method": "gzip", "mtime": 0})
    pd.DataFrame(bills, columns=["bill_id", "account_id", "month", "bill_date", "billed_class", "billed_tension",
                                 "billed_kwh", "billed_kw", "customer", "demand", "energy", "sbc", "sales_tax",
                                 "total"]).to_csv(DATA / "bills.csv", index=False)
    pd.DataFrame(key, columns=["bill_id", "account_id", "month", "planted", "correct_total", "overcharge"]
                 ).to_csv(DATA / "answer_key.csv", index=False)
    print(f"{len(ACCOUNTS)} accounts, {len(bills)} bills, {len(key)} bills with a planted error")


if __name__ == "__main__":
    run()
