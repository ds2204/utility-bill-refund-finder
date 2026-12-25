import datetime as dt

import pandas as pd
import pytest

from refund_finder import DATA, OUT
from refund_finder.audit import Policy, audit, build_claims, diagnose_kw, entitled_classes, load, years_before


@pytest.fixture(scope="module")
def inputs():
    return load()


@pytest.fixture(scope="module")
def findings(inputs):
    return audit(inputs=inputs)


def test_one_month_over_10_kw_does_not_move_an_account():
    assert set(entitled_classes("SC2", [8, 12, 8, 12, 8])) == {"SC2"}


def test_two_months_over_10_kw_move_it_from_the_next_month():
    assert entitled_classes("SC2", [8, 12, 11, 7, 7]) == ["SC2"] * 3 + ["SC9"] * 2


def test_exactly_10_kw_is_not_over():
    assert set(entitled_classes("SC2", [10, 10, 10])) == {"SC2"}


def test_moving_down_takes_12_low_months():
    assert set(entitled_classes("SC9", [4] * 11 + [6] + [4] * 11)) == {"SC9"}
    assert entitled_classes("SC9", [5] * 13)[-1] == "SC2"


def test_deadline_dates():
    assert years_before(dt.date(2026, 12, 1), 3) == dt.date(2023, 12, 1)
    assert years_before(dt.date(2028, 2, 29), 3) == dt.date(2025, 2, 28)


def test_six_year_limit_drops_older_delivery_overcharges(inputs, findings):
    later = audit(Policy(claim_date=dt.date(2029, 1, 1)), inputs)
    old = later[later.bill_date < "2023-01-01"]
    assert len(old) and (old.delivery_claimable == 0).all()
    assert (findings[~findings.held].delivery_claimable == findings[~findings.held].delivery_overcharge).all()


def test_sales_tax_is_never_claimed_past_three_years(findings):
    old = findings[findings.bill_date < "2023-12-01"]
    assert old.tax_overcharge.sum() > 0 and (old.tax_claimable == 0).all()


def test_added_peaks_are_not_an_error_before_february_2026(findings):
    assert findings[findings.cause == "NON_COINCIDENT"].month.min() == "2026-02"


def test_held_months_are_found_but_not_claimed(findings):
    held = findings[findings.held]
    assert len(held) and held.delivery_claimable.sum() == 0 and held.tax_claimable.sum() == 0


def test_effects_add_up_to_the_full_bill_difference(findings):
    g = findings.groupby("bill_id").agg(d=("delivery_overcharge", "sum"), t=("tax_overcharge", "sum"),
                                        billed=("billed_total", "first"), right=("correct_total", "first"))
    assert ((g.d + g.t) - (g.billed - g.right)).abs().max() < 0.005


def test_every_planted_error_found_and_no_correct_bill_flagged(findings):
    key = pd.read_csv(DATA / "answer_key.csv")
    assert set(findings.bill_id) == set(key[key.overcharge != 0].bill_id)


def test_customer_favourable_errors_are_not_claimed(findings):
    c = build_claims(findings)
    assert (c[c.refund_claimed <= 0].status == "NO CLAIM: customer was undercharged").all()


def test_unknown_demand_error_goes_to_review():
    assert diagnose_kw(50, 40, {"M1": 70}) == "DEMAND_UNEXPLAINED"
    assert diagnose_kw(70, 40, {"M1": 70}) == "WRONG_METER"


def test_audit_never_reads_the_answer_key():
    src = (DATA.parent / "src/refund_finder/audit.py").read_text()
    assert src.count("answer_key") == 1  # the docstring that says so


def test_saved_claims_match_a_fresh_run(findings):
    saved = pd.read_csv(OUT / "claims.csv")
    assert saved.refund_claimed.sum() == pytest.approx(build_claims(findings).refund_claimed.sum(), abs=0.01)


def test_bad_input_stops_the_audit(inputs):
    acc, rd, bills, iv = inputs
    with pytest.raises(ValueError, match="duplicate"):
        audit(inputs=(acc, rd, pd.concat([bills, bills.head(1)]), iv))
