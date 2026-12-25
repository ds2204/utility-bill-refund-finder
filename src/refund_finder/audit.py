"""Recalculate every bill, explain each difference, and turn the differences into claims.

Reads accounts, meter data and bills. Never reads answer_key.csv.
"""
from __future__ import annotations

import datetime as dt
from dataclasses import dataclass, replace
from decimal import Decimal

import pandas as pd

from . import CLAIM_DATE, DATA, OUT
from .engine import LINES, D, Determinants, is_summer, on_hold, price

COINCIDENT_FROM = dt.date(2026, 2, 1)  # Leaf 88 Revision 5


@dataclass(frozen=True)
class Policy:
    """Judgment calls that decide what is claimable. Defaults are the defensible ones."""

    claim_date: dt.date = dt.date.fromisoformat(CLAIM_DATE)
    tariff_years: int = 6
    tax_years: int = 3
    coincident_from: dt.date = COINCIDENT_FROM
    respect_holds: bool = True


def years_before(d: dt.date, years: int) -> dt.date:
    try:
        return d.replace(year=d.year - years)
    except ValueError:  # Feb 29
        return d.replace(year=d.year - years, day=28)


def entitled_classes(opening: str, demands: list[float]) -> list[str]:
    """Class the tariff calls for each month, given that month's and earlier demand.

    SC 2 -> SC 9: after two consecutive months above 10 kW (Leaf 401, Special Provision C).
    SC 9 -> SC 2: after 12 consecutive months at or under 5 kW (Leaf 457, Special Provision C).
    The change applies from the month after the test is met.
    """
    out, sc, over, under = [], opening, 0, 0
    for kw in demands:
        out.append(sc)
        over = over + 1 if kw > 10 else 0
        under = under + 1 if kw <= 5 else 0
        if sc == "SC2" and over >= 2:
            sc, under = "SC9", 0
        elif sc == "SC9" and under >= 12:
            sc, over = "SC2", 0
    return out


def coincident_demand(intervals: pd.DataFrame, owner: dict[str, int]) -> pd.Series:
    """Highest 30-minute total across all of an account's meters, by month."""
    df = intervals.assign(account_id=intervals.meter_id.map(owner))
    tot = df.groupby(["account_id", "interval_start"]).kw.sum().reset_index()
    tot["month"] = tot.interval_start.str[:7]
    return tot.groupby(["account_id", "month"]).kw.max().round(2)


def diagnose_kw(billed: float, sum_kw: float, neighbours: dict[str, float]) -> str:
    if abs(billed - sum_kw) < 0.005:
        return "NON_COINCIDENT"
    if any(abs(billed - kw) < 0.005 for kw in neighbours.values()):
        return "WRONG_METER"
    return "DEMAND_UNEXPLAINED"


def reproduce(bill, d: Determinants) -> Determinants | None:
    """Find the season, surcharge and tax treatment that recreate the bill as printed."""
    target = {k: D(bill[k]) for k in LINES}
    for summer in (d.summer, not d.summer):
        for mode in ("current", "stale", "double"):
            if mode == "stale" and d.month < dt.date(2022, 1, 1):
                continue
            cand = replace(d, summer=summer, sbc_mode=mode, taxed=target["sales_tax"] > 0)
            got = price(cand)
            if all(abs(got[k] - target[k]) <= Decimal("0.01") for k in LINES):
                return cand
    return None


def load():
    acc = pd.read_csv(DATA / "accounts.csv", keep_default_na=False).set_index("account_id")
    rd = pd.read_csv(DATA / "meter_readings.csv")
    bills = pd.read_csv(DATA / "bills.csv", keep_default_na=False)
    iv = pd.read_csv(DATA / "interval_multi_meter.csv.gz")
    return acc, rd, bills, iv


def check_inputs(rd, bills, iv) -> list[str]:
    """Data checks that have to pass before any dollar figure means anything."""
    problems = []
    if bills.duplicated(["account_id", "month"]).any():
        problems.append("duplicate bill for an account-month")
    months = bills.month.nunique()
    if (bills.groupby("account_id").month.nunique() != months).any():
        problems.append("missing bill months")
    kwh = rd.groupby(["account_id", "month"]).kwh.sum()
    billed = bills.set_index(["account_id", "month"]).billed_kwh
    if (kwh - billed).abs().max() > 0.5:
        problems.append("billed kWh does not match meter kWh")
    reg = rd.set_index(["meter_id", "month"]).max_kw
    peak = iv.assign(month=iv.interval_start.str[:7]).groupby(["meter_id", "month"]).kw.max()
    if (peak - reg.reindex(peak.index)).abs().max() > 0.01:
        problems.append("interval peaks do not match the monthly register")
    return problems


def audit(policy: Policy = Policy(), inputs=None) -> pd.DataFrame:
    """One row per bill per cause, with the dollar effect of correcting that cause."""
    acc, rd, bills, iv = inputs or load()
    if problems := check_inputs(rd, bills, iv):
        raise ValueError("Input checks failed: " + "; ".join(problems))
    owner = rd.drop_duplicates("meter_id").set_index("meter_id").account_id.to_dict()
    coin = coincident_demand(iv, owner)
    sums = rd.groupby(["account_id", "month"]).agg(kwh=("kwh", "sum"), kw=("max_kw", "sum")).round(2)
    by_building = rd.assign(b=rd.account_id.map(acc.building_id))
    neighbours = {k: g.set_index("meter_id").max_kw.to_dict() for k, g in by_building.groupby(["b", "month"])}

    rows = []
    for acct, group in bills.groupby("account_id"):
        a = acc.loc[acct]
        group = group.sort_values("month")
        kws = []
        for mon in group.month:
            use_coin = a.ami_meters > 1 and dt.date.fromisoformat(mon + "-01") >= policy.coincident_from
            kws.append(float(coin[acct, mon]) if use_coin else float(sums.kw[acct, mon]))
        classes = entitled_classes(a.opening_class, kws)
        for bill, kw, sc in zip(group.to_dict("records"), kws, classes, strict=True):
            month = dt.date.fromisoformat(bill["month"] + "-01")
            cert = a.st119_certificate_date
            exempt = bool(cert) and dt.date.fromisoformat(cert) <= month
            right = Determinants(month, sc, a.service_tension, bill["billed_kwh"], kw, is_summer(month),
                                 "current", not exempt)
            as_billed = replace(right, sc=bill["billed_class"], tension=bill["billed_tension"] or a.service_tension,
                                kw=bill["billed_kw"])
            seen = reproduce(bill, as_billed)
            if seen is None:
                rows.append((bill, "CANNOT_REPRODUCE", D(bill["total"]) - price(right)["total"], D(0), right, as_billed))
                continue
            # Walk from the bill as printed to the correct bill, fixing one thing at a time, so
            # each cause gets its own dollar figure and the pieces add up exactly.
            steps = []
            if seen.sc != right.sc:
                steps.append((f"CLASS_SHOULD_BE_{right.sc}", {"sc": right.sc, "tension": right.tension}))
            elif seen.sc == "SC9" and seen.tension != right.tension:
                steps.append(("WRONG_TENSION", {"tension": right.tension}))
            if abs(seen.kw - right.kw) >= 0.005:
                near = {m: v for m, v in neighbours[a.building_id, bill["month"]].items() if owner[m] != acct}
                steps.append((diagnose_kw(seen.kw, float(sums.kw[acct, bill["month"]]), near), {"kw": right.kw}))
            if seen.summer != right.summer:
                steps.append(("WRONG_SEASON", {"summer": right.summer}))
            if seen.sbc_mode != "current":
                steps.append(("SBC_STALE_RATE" if seen.sbc_mode == "stale" else "SBC_CHARGED_TWICE",
                              {"sbc_mode": "current"}))
            if seen.taxed != right.taxed:
                steps.append(("TAX_EXEMPT_CHARGED" if seen.taxed else "TAX_NOT_CHARGED", {"taxed": right.taxed}))
            cur, before = seen, price(seen)
            for cause, fix in steps:
                cur = replace(cur, **fix)
                after = price(cur)
                tax = before["sales_tax"] - after["sales_tax"]
                delivery = (before["total"] - after["total"]) - tax
                if tax or delivery:
                    rows.append((bill, cause, delivery, tax, right, seen))
                before = after

    six, three = years_before(policy.claim_date, policy.tariff_years), years_before(policy.claim_date, policy.tax_years)
    out = []
    for bill, cause, delivery, tax, right, seen in rows:
        when = dt.date.fromisoformat(bill["bill_date"])
        held = policy.respect_holds and cause != "TAX_EXEMPT_CHARGED" and (
            on_hold(right.sc, right.month) or on_hold(seen.sc, right.month))
        out.append({
            "bill_id": bill["bill_id"], "account_id": bill["account_id"], "month": bill["month"],
            "bill_date": bill["bill_date"], "cause": cause,
            "billed_class": seen.sc, "correct_class": right.sc, "billed_kw": seen.kw, "correct_kw": right.kw,
            "kwh": right.kwh, "billed_total": bill["total"], "correct_total": float(price(right)["total"]),
            "delivery_overcharge": float(delivery), "tax_overcharge": float(tax), "held": held,
            "delivery_claimable": float(delivery) if when >= six and not held else 0.0,
            "tax_claimable": float(tax) if when >= three and not held else 0.0,
        })
    return pd.DataFrame(out)


NEEDS_REVIEW = {"DEMAND_UNEXPLAINED", "CANNOT_REPRODUCE", "TAX_NOT_CHARGED"}


def build_claims(f: pd.DataFrame) -> pd.DataFrame:
    """Group findings into claims. Months where the error helped the customer are netted off."""
    rows = []
    for (acct, cause), g in f.groupby(["account_id", "cause"]):
        live = g[(g.delivery_claimable != 0) | (g.tax_claimable != 0)]
        delivery, tax = round(live.delivery_claimable.sum(), 2), round(live.tax_claimable.sum(), 2)
        net = round(delivery + tax, 2)
        status = ("REVIEW: cause not established" if cause in NEEDS_REVIEW
                  else "NO CLAIM: customer was undercharged" if net <= 0 else "READY TO DRAFT")
        rows.append({
            "account_id": acct, "cause": cause, "status": status,
            "send_to": "NYS Tax Department" if cause == "TAX_EXEMPT_CHARGED" else "Con Edison",
            "first_month": live.month.min() if len(live) else g.month.min(),
            "last_month": live.month.max() if len(live) else g.month.max(), "bills_claimed": len(live),
            "delivery_refund": delivery, "sales_tax_refund": tax, "refund_claimed": net,
            "found_total": round(g.delivery_overcharge.sum() + g.tax_overcharge.sum(), 2),
            "held_for_rate_check": round(g[g.held][["delivery_overcharge", "tax_overcharge"]].sum().sum(), 2),
        })
    c = pd.DataFrame(rows)
    c["past_deadline"] = (c.found_total - c.refund_claimed - c.held_for_rate_check).round(2)
    c = c.sort_values("refund_claimed", ascending=False).reset_index(drop=True)
    c.insert(0, "claim_id", [f"C{i + 1:02d}" for i in range(len(c))])
    return c


def run() -> None:
    OUT.mkdir(exist_ok=True)
    f = audit()
    c = build_claims(f)
    f = f.merge(c[["claim_id", "account_id", "cause"]], on=["account_id", "cause"])
    f.insert(0, "claim_id", f.pop("claim_id"))
    f.sort_values(["claim_id", "month"]).to_csv(OUT / "findings.csv", index=False)
    c.to_csv(OUT / "claims.csv", index=False)
    print(c.drop(columns=["send_to"]).to_string(index=False))


if __name__ == "__main__":
    run()
