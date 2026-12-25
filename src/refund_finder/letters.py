"""Build claim packets, and have Claude draft a letter from each one.

    python -m refund_finder.letters packets          write outputs/packets/*.json
    python -m refund_finder.letters draft            call the Claude API (needs ANTHROPIC_API_KEY)
    python -m refund_finder.letters redraft          redo only letters that failed verification
"""
from __future__ import annotations

import json
import os
import sys

import pandas as pd
import yaml

from . import CLAIM_DATE, DATA, OUT, ROOT, TARIFF

MODEL = os.environ.get("CLAUDE_MODEL", "claude-haiku-5-5")
EXPLAIN = {
    "CLASS_SHOULD_BE_SC9": "Account stayed on SC 2 after its demand passed the SC 2 limit; it should have moved to SC 9.",
    "WRONG_TENSION": "Customer takes high tension service but was billed at low tension rates.",
    "WRONG_METER": "Billed demand matches a different account's meter in the same building.",
    "NON_COINCIDENT": "Peaks of two meters were added together instead of using the highest combined 30-minute demand.",
    "SBC_STALE_RATE": "System Benefits Charge was billed at the previous statement's rate.",
    "SBC_CHARGED_TWICE": "System Benefits Charge was billed twice.",
    "WRONG_SEASON": "June-September delivery rates were charged in a month outside that season.",
    "TAX_EXEMPT_CHARGED": "Sales tax was charged although an exemption certificate was on file.",
}


def packet(claim: pd.Series, findings: pd.DataFrame, accounts: pd.DataFrame) -> dict:
    g = findings[findings.claim_id == claim.claim_id].sort_values("month")
    live = g[(g.delivery_claimable != 0) | (g.tax_claimable != 0)]
    acct = accounts.loc[claim.account_id]
    clauses = [c for c in yaml.safe_load((TARIFF / "clauses.yaml").read_text()) if claim.cause in c["causes"]]
    p = {
        "claim_id": claim.claim_id, "account_id": int(claim.account_id), "customer": acct.customer,
        "letter_date": CLAIM_DATE, "send_to": claim.send_to, "finding": EXPLAIN[claim.cause],
        "refund_requested": claim.refund_claimed, "delivery_part": claim.delivery_refund,
        "sales_tax_part": claim.sales_tax_refund, "bills_in_claim": int(claim.bills_claimed),
        "first_month": claim.first_month, "last_month": claim.last_month,
        "provisions": [{k: str(v) if k == "effective" else v for k, v in c.items() if k not in ("causes", "id")}
                       for c in clauses],
        "held_months": g[g.held].month.tolist(),
        "still_happening": bool(g.month.max() == findings.month.max()),
        "monthly_detail": [
            {"month": r.month, "bill_date": r.bill_date, "billed_class": r.billed_class, "correct_class": r.correct_class,
             "billed_kw": r.billed_kw, "correct_kw": r.correct_kw, "billed_total": r.billed_total,
             "refund": round(r.delivery_claimable + r.tax_claimable, 2)} for r in live.itertuples()],
    }
    if claim.cause == "TAX_EXEMPT_CHARGED":
        p["deadline_note"] = ("The three-year limit runs on the bill date, not the service month. Every bill in "
                              "monthly_detail is inside it, so claim all of them."
                              + (" Earlier bills were also taxed but are past the deadline." if claim.past_deadline > 0 else ""))
        p["exemption_certificate_date"] = acct.st119_certificate_date
        for row in p["monthly_detail"]:
            row.pop("billed_kw"), row.pop("correct_kw")
    elif claim.past_deadline > 0:
        p["deadline_note"] = ("Related sales tax is claimed only on bills dated in the three years before the letter. "
                              "sales_tax_part is already limited to those bills.")
    return p


def write_packets() -> list[str]:
    claims = pd.read_csv(OUT / "claims.csv")
    findings = pd.read_csv(OUT / "findings.csv")
    accounts = pd.read_csv(DATA / "accounts.csv", keep_default_na=False).set_index("account_id")
    folder = OUT / "packets"
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("*.json"):
        old.unlink()
    ready = claims[claims.status == "READY TO DRAFT"]
    for _, c in ready.iterrows():
        (folder / f"{c.claim_id}.json").write_text(json.dumps(packet(c, findings, accounts), indent=1) + "\n")
    print(f"{len(ready)} packets written")
    return ready.claim_id.tolist()


def ask_claude(content: str) -> str:
    import anthropic

    msg = anthropic.Anthropic().messages.create(
        model=MODEL, max_tokens=3000, system=(ROOT / "prompts" / "claim_letter.md").read_text(),
        messages=[{"role": "user", "content": content}])
    return msg.content[0].text


def draft(only_failed: bool = False) -> None:
    folder = OUT / "drafts"
    folder.mkdir(parents=True, exist_ok=True)
    problems = {}
    if only_failed:
        log = pd.read_csv(OUT / "ai_error_log.csv")
        drafted = log.claim_id.map(lambda c: len(list(folder.glob(f"{c}_v*.md"))))
        latest = drafted == log.attempt  # a claim whose newest draft passed has nothing to redo
        problems = {k: g for k, g in log[latest].groupby("claim_id")}
    for path in sorted((OUT / "packets").glob("*.json")):
        cid = path.stem
        if only_failed and cid not in problems:
            continue
        prior = sorted(folder.glob(f"{cid}_v*.md"))
        if prior and not only_failed:
            continue  # already drafted
        content = path.read_text()
        if only_failed:
            notes = "\n".join(f"- {r.check}: you wrote {r.ai_wrote!r}; {r.expected}" for r in problems[cid].itertuples())
            content += f"\n\nYour last draft:\n{prior[-1].read_text()}\n\nA checker found these problems. Fix only these:\n{notes}"
        (folder / f"{cid}_v{len(prior) + 1}.md").write_text(ask_claude(content).strip() + "\n")
        print("drafted", cid)


if __name__ == "__main__":
    {"packets": write_packets, "draft": draft, "redraft": lambda: draft(True)}[sys.argv[1]]()
