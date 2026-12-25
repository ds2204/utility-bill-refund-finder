"""Compare the audit with the answer key, and with a careless version of itself."""
from __future__ import annotations

import datetime as dt
import json

import pandas as pd

from . import DATA, OUT
from .audit import Policy, audit, build_claims, load


def ready_total(c: pd.DataFrame) -> float:
    return round(float(c[c.status == "READY TO DRAFT"].refund_claimed.sum()), 2)


def run() -> dict:
    f, c = pd.read_csv(OUT / "findings.csv"), pd.read_csv(OUT / "claims.csv")
    key, bills = pd.read_csv(DATA / "answer_key.csv"), pd.read_csv(DATA / "bills.csv")
    wrong = set(key[key.overcharge != 0].bill_id)
    flagged = set(f.bill_id)
    causes = f.groupby("bill_id").cause.apply(set)
    named = key[key.bill_id.isin(wrong)].set_index("bill_id").planted.str.split("+").apply(set)
    per_bill = (f.delivery_overcharge + f.tax_overcharge).groupby(f.bill_id).sum()
    truth = key.set_index("bill_id").overcharge

    inputs = load()
    careful = ready_total(c)
    one = {  # turn off one judgment at a time
        "Coincident-demand rule applied to all years": Policy(coincident_from=dt.date(2021, 1, 1)),
        "Six years claimed on sales tax instead of three": Policy(tax_years=6),
        "Months with an unread rate leaf claimed anyway": Policy(respect_holds=False),
    }
    over = {k: round(ready_total(build_claims(audit(p, inputs))) - careful, 2) for k, p in one.items()}
    ready = c[c.status == "READY TO DRAFT"]
    s = {
        "accounts": int(bills.account_id.nunique()), "bills": len(bills),
        "bills_with_an_error": len(wrong), "errors_found": len(wrong & flagged),
        "correct_bills_flagged": len(flagged - wrong), "errors_missed": len(wrong - flagged),
        "cause_named_correctly": int(sum(causes.get(b, set()) == t for b, t in named.items())),
        "largest_dollar_gap_on_any_bill": round(float((per_bill - truth.reindex(per_bill.index)).abs().max()), 2),
        "claims_ready": len(ready), "accounts_with_a_claim": int(ready.account_id.nunique()),
        "refund_claimed": careful, "delivery_refund": round(float(ready.delivery_refund.sum()), 2),
        "sales_tax_refund": round(float(ready.sales_tax_refund.sum()), 2),
        "held_for_rate_check": round(float(ready.held_for_rate_check.sum()), 2),
        "past_deadline": round(float(ready.past_deadline.sum()), 2),
        "sent_to_review": int(c.status.str.startswith("REVIEW").sum()),
        "overclaim_if_careless": over,
    }
    (OUT / "summary.json").write_text(json.dumps(s, indent=2) + "\n")
    print(json.dumps(s, indent=2))
    return s


if __name__ == "__main__":
    run()
