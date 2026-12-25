"""Check every drafted letter against its packet and the tariff, and log what the AI got wrong.

A letter is approved only if it has no open problems. Anything the checker cannot match to a source
is treated as wrong until a person says otherwise.
"""
from __future__ import annotations

import json
import re
import shutil
from collections import Counter

import pandas as pd
import yaml

from . import OUT, TARIFF

MONTHS = "January February March April May June July August September October November December".split()
MONEY = re.compile(r"\$\s?(\d[\d,]*(?:\.\d+)?)")
COLUMNS = ["claim_id", "attempt", "caught_by", "check", "ai_wrote", "expected"]
FUTURE_FIX = re.compile(r"[^.]*\b(?:going forward|future bills|mov(?:e|es|ed) (?:it|the account) to|be moved to|"
                        r"correct the demand source)\b[^.]*", re.I)


def num(s: str) -> float:
    return float(s.replace(",", "").replace("$", "").strip())


def norm(s: str) -> str:
    return re.sub(r"\s+", " ", s.replace("\u2019", "'").replace("**", "")).strip(" .,;:").lower()


def rate_numbers() -> set[float]:
    """Every rate in the tariff file, so a letter may mention a real rate but not an invented one."""
    found: set[float] = set()

    def walk(x):
        if isinstance(x, dict):
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
        elif isinstance(x, float):
            found.add(round(x, 4))

    walk(yaml.safe_load((TARIFF / "rates.yaml").read_text()))
    return found


def by_year(p: dict) -> dict[str, tuple[int, float]]:
    n, amt = Counter(), Counter()
    for r in p["monthly_detail"]:
        n[r["month"][:4]] += 1
        amt[r["month"][:4]] += r["refund"]
    return {y: (n[y], round(amt[y], 2)) for y in sorted(n)}


def check_letter(text: str, p: dict) -> list[tuple[str, str, str]]:
    """Return (check, what the letter says, what it should say) for each problem."""
    bad: list[tuple[str, str, str]] = []
    prov = p["provisions"]
    is_tax = p["send_to"] != "Con Edison"
    years = by_year(p)
    flat = text.replace("**", "")

    if "SYNTHETIC SAMPLE" not in text[:200]:
        bad.append(("label", "(missing)", "must be marked SYNTHETIC SAMPLE at the top"))

    # 1. Provisions
    leaves = {c["leaf"] for c in prov if "leaf" in c}
    for leaf in dict.fromkeys(re.findall(r"\b[Ll]ea(?:f|ves)\s+(?:No\.\s*)?(\d+(?:\.\d+)?)", flat)):
        if leaf not in leaves:
            bad.append(("citation", f"Leaf {leaf}", f"allowed leaves for this claim: {', '.join(sorted(leaves)) or 'none'}"))
    rules = {c["rule"] for c in prov if "rule" in c}
    for rule in dict.fromkeys(re.findall(r"\b[Rr]ule\s+(\d+(?:\.\d+)*)", flat)):
        if rule not in rules:
            bad.append(("citation", f"Rule {rule}", f"allowed rules for this claim: {', '.join(sorted(rules)) or 'none'}"))
    laws = " ".join(c.get("law", "") + " " + c["summary"] for c in prov)
    for law in dict.fromkeys(re.findall(r"(?:Tax Law|Public Service Law|CPLR|NYCRR)(?:\s+(?:[Ss]ections?|§+|Part))?\s*§?\s*(\d+)", flat)):
        if law not in re.findall(r"\d+", laws):
            bad.append(("citation", f"law section {law}", "not in the packet"))
    if not any(c.get("leaf") and re.search(rf"\b{c['leaf']}\b", flat) or c.get("law", "~")[-7:] in flat for c in prov):
        bad.append(("citation", "(none)", "letter cites no provision"))

    # 2. Quotations
    allowed = [norm(c["excerpt"]) for c in prov if "excerpt" in c]
    for q in re.findall(r"[\"\u201c]([^\"\u201c\u201d]+)[\"\u201d]", flat):
        if len(q.split()) >= 4 and norm(q) != "refund by calendar year" and not any(norm(q) in a for a in allowed):
            bad.append(("quotation", q, "not verbatim tariff text; quote the excerpt exactly or drop the quotation marks"))

    # 3. Year table
    rows = {}
    for line in flat.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 3 and (re.fullmatch(r"20\d\d", cells[0]) or cells[0].lower() == "total"):
            rows[cells[0].lower()] = cells
    want = {**years, "total": (p["bills_in_claim"], p["refund_requested"])}
    for y, (n, amt) in want.items():
        if y not in rows:
            bad.append(("year table", f"{y}: (missing)", f"{n} bills, ${amt:,.2f}"))
            continue
        try:
            got_n, got_amt = int(num(rows[y][1])), num(rows[y][2])
        except ValueError:
            bad.append(("year table", " | ".join(rows[y]), f"{n} bills, ${amt:,.2f}"))
            continue
        if got_n != n:
            bad.append(("bill count", f"{y}: {got_n} bills", f"{n} bills"))
        if abs(got_amt - amt) > 0.005:
            bad.append(("arithmetic", f"{y}: ${got_amt:,.2f}", f"${amt:,.2f}"))
    for y in rows.keys() - want.keys():
        bad.append(("year table", f"{y} row", "no bills from that year are in the claim"))

    # 4. Dollar amounts outside the table
    body = "\n".join(ln for ln in flat.splitlines() if not ln.strip().startswith("|"))
    ok = {p["refund_requested"], p["delivery_part"], p["sales_tax_part"]} | {a for _, a in years.values()} | rate_numbers()
    for r in p["monthly_detail"]:
        ok |= {r["refund"], r["billed_total"], round(r["billed_total"] - r["refund"], 2)}
    for m in dict.fromkeys(MONEY.findall(body)):
        if not any(abs(num(m) - x) < 0.00005 for x in ok):
            bad.append(("dollar amount", f"${m}", "not in the packet or the tariff"))
    if f"{p['refund_requested']:,.2f}" not in flat:
        bad.append(("dollar amount", "(missing)", f"must state the refund requested, ${p['refund_requested']:,.2f}"))

    # 5. Demand figures, and the month each one is tied to
    kws = {round(r[k], 2) for r in p["monthly_detail"] for k in ("billed_kw", "correct_kw") if k in r} | {5.0, 10.0}
    kws |= {round(abs(r["billed_kw"] - r["correct_kw"]), 2) for r in p["monthly_detail"] if "billed_kw" in r}
    for k in dict.fromkeys(re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?(?:kW|kilowatts)\b(?!h)", body)):
        if not any(abs(num(k) - x) < 0.005 for x in kws):
            bad.append(("demand figure", f"{k} kW", "not in the packet"))
    detail = {r["month"]: r for r in p["monthly_detail"]}
    for s in re.split(r"(?<=[.!?])\s+(?=[A-Z])", body):
        named = re.findall(rf"\b({'|'.join(MONTHS)})\s+(20\d\d)", s)
        if len(set(named)) != 1:
            continue
        mon = f"{named[0][1]}-{MONTHS.index(named[0][0]) + 1:02d}"
        if mon not in detail or "billed_kw" not in detail[mon]:
            continue
        mine = {detail[mon]["billed_kw"], detail[mon]["correct_kw"], 5.0, 10.0,
                round(abs(detail[mon]["billed_kw"] - detail[mon]["correct_kw"]), 2)}
        for k in re.findall(r"(\d[\d,]*(?:\.\d+)?)\s?(?:kW|kilowatts)\b(?!h)", s):
            if num(k) in kws and not any(abs(num(k) - x) < 0.005 for x in mine):
                bad.append(("wrong month", f"{k} kW for {mon}", f"packet has {sorted(mine - {5.0, 10.0})} for {mon}"))

    # 6. Months, identity, and promises the audit does not support
    known = set(detail) | set(p["held_months"]) | {p["letter_date"][:7]}
    known |= {str(c["effective"])[:7] for c in prov if "effective" in c} | {p.get("exemption_certificate_date", "")[:7]}
    for name, y in dict.fromkeys(re.findall(rf"\b({'|'.join(MONTHS)})(?:\s+\d{{1,2}},)?\s+(20\d\d)", body)):
        if f"{y}-{MONTHS.index(name) + 1:02d}" not in known:
            bad.append(("date", f"{name} {y}", f"claim covers {p['first_month']} to {p['last_month']}"))
    if str(p["account_id"]) not in flat or p["claim_id"] not in flat:
        bad.append(("identity", "(missing)", f"must name account {p['account_id']} and claim {p['claim_id']}"))
    for a in set(re.findall(r"\b10[0-4]\d\b(?![,.]\d)", body)) - {str(p["account_id"])}:
        bad.append(("identity", a, f"another account's number; this claim is {p['account_id']}"))
    if re.search(r"interest (?:of|totaling|totalling|amounting to|at)\s+\$?\d", flat, re.I):
        bad.append(("interest", "quantified interest", "request interest, do not calculate it"))
    if is_tax and re.search(r"\binterest\b", flat, re.I):
        bad.append(("interest", "asks for interest", "packet has no interest provision for a tax claim"))
    if p["held_months"] and not re.search(r"under review|on hold|held|not (?:part of|included)", flat, re.I):
        bad.append(("held months", "(not disclosed)", f"must say {', '.join(p['held_months'])} are under review"))
    if not p.get("still_happening", True) and (hit := FUTURE_FIX.search(body.split("We ask", 1)[-1])):
        bad.append(("stale request", " ".join(hit.group().split()), "billing was already corrected; ask only for the refund"))
    return bad


def run() -> pd.DataFrame:
    log, status = [], []
    notes = OUT / "human_review.csv"  # problems a person found by reading; these block a letter too
    human = pd.read_csv(notes) if notes.exists() else pd.DataFrame(columns=COLUMNS)
    letters = OUT / "letters"
    letters.mkdir(parents=True, exist_ok=True)
    for old in letters.glob("*.md"):
        old.unlink()
    for path in sorted((OUT / "packets").glob("*.json")):
        p = json.loads(path.read_text())
        drafts = sorted((OUT / "drafts").glob(f"{path.stem}_v*.md"))
        problems = []
        for i, d in enumerate(drafts, 1):
            problems = [("code", *b) for b in check_letter(d.read_text(), p)]
            mine = human[(human.claim_id == path.stem) & (human.attempt == i)]
            problems += [("person", r.check, r.ai_wrote, r.expected) for r in mine.itertuples()]
            log += [(path.stem, i, *b) for b in problems]
        state = "NOT DRAFTED" if not drafts else "BLOCKED" if problems else "PASSED CHECKS"
        if state == "PASSED CHECKS":
            shutil.copy(drafts[-1], letters / f"{path.stem}_account_{p['account_id']}.md")
        status.append((path.stem, p["account_id"], len(drafts), state, len(problems)))
    out = pd.DataFrame(log, columns=COLUMNS)
    out.to_csv(OUT / "ai_error_log.csv", index=False)
    st = pd.DataFrame(status, columns=["claim_id", "account_id", "drafts", "status", "open_problems"])
    st.to_csv(OUT / "letter_status.csv", index=False)
    print(st.to_string(index=False))
    print(f"\n{len(out)} problems logged:")
    print(out.groupby(["attempt", "caught_by", "check"]).size().to_string() if len(out) else "none")
    return out


if __name__ == "__main__":
    run()
