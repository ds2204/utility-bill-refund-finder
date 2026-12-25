"""Plant one mistake at a time in a good letter and make sure the checker names it."""
import json

import pytest

from refund_finder import OUT
from refund_finder.verify import by_year, check_letter

P = json.loads((OUT / "packets" / "C03.json").read_text())
AMT = f"${P['refund_requested']:,.2f}"
(YEAR, (N, SUB)), = by_year(P).items()
JULY = next(r for r in P["monthly_detail"] if r["month"] == "2026-07")
GOOD = f"""SYNTHETIC SAMPLE - not a real claim

Re: Claim C03, Account 1017

In July 2026 the bill used {JULY['billed_kw']} kW, but the highest combined demand was {JULY['correct_kw']} kW.
Under General Rule 10.4 (Leaf 84), the "maximum demand shall be the highest 30-minute integrated demand
occurring during the billing period." Leaf 88 has required coincident demand since February 1, 2026.
We request {AMT}, with interest under General Rule 12.2 (Leaf 103).

| Year | Bills | Refund |
|---|---|---|
| {YEAR} | {N} | ${SUB:,.2f} |
| Total | {N} | {AMT} |
"""


def test_good_letter_passes():
    assert check_letter(GOOD, P) == []


@pytest.mark.parametrize("old,new,check", [
    ("Leaf 88", "Leaf 91", "citation"),
    ("Rule 12.2", "Rule 14.7", "citation"),
    ("highest 30-minute", "highest 15-minute", "quotation"),
    (f"| {YEAR} | {N} | ${SUB:,.2f}", f"| {YEAR} | {N} | $53,218.06", "arithmetic"),
    (f"| {YEAR} | {N} |", f"| {YEAR} | {N + 1} |", "bill count"),
    ("We request", "At $99.99 per kW, we request", "dollar amount"),
    (f"{JULY['correct_kw']} kW", "612.5 kW", "demand figure"),
    ("In July 2026", "In March 2026", "wrong month"),
    ("February 1, 2026", "February 1, 2021", "date"),
    ("Account 1017", "Account 1017 and 1021", "identity"),
    ("with interest under", "with interest of $900 under", "interest"),
    ("SYNTHETIC SAMPLE - not a real claim", "Notice of claim", "label"),
])
def test_each_mistake_is_caught(old, new, check):
    assert old in GOOD
    assert check in {b[0] for b in check_letter(GOOD.replace(old, new), P)}


def test_asking_for_a_fix_that_already_happened_is_caught():
    p = {**P, "still_happening": False}
    text = GOOD.replace("We request", "We ask that the account be moved to coincident billing going forward. We request")
    assert "stale request" in {b[0] for b in check_letter(text, p)}


def test_every_published_letter_passes_and_every_ready_claim_has_one():
    letters = {f.name[:3]: f.read_text() for f in (OUT / "letters").glob("*.md")}
    packets = {f.stem: json.loads(f.read_text()) for f in (OUT / "packets").glob("*.json")}
    assert letters.keys() == packets.keys()
    for cid, p in packets.items():
        assert check_letter(letters[cid], p) == []
