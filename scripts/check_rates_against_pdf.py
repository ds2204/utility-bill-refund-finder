"""Confirm every transcribed rate and excerpt appears on the leaf it is credited to.

Download the PDFs named in tariff/rates.yaml into one folder, then:
    python scripts/check_rates_against_pdf.py path/to/pdfs
"""
import re
import sys
from pathlib import Path

import pdfplumber
import yaml

ROOT = Path(__file__).resolve().parents[1]


def forms(value: float) -> list[str]:
    """Con Edison prints energy rates as dollars in 2026 and as cents before that."""
    out = [f"{value:.2f}"]
    if value < 1:
        out = [f"{value:.4f}", f"{value * 100:.2f}"]
    return out


def leaf_text(pdf: Path, leaf: str) -> str:
    with pdfplumber.open(pdf) as doc:
        pages = [p.extract_text() or "" for p in doc.pages]
    return " ".join(t for t in pages if re.search(rf"Leaf:\s*{re.escape(leaf)}\b(?!\.\d)", t[:600]))


def missing_values(text: str, values: list[float]) -> list[float]:
    return [v for v in values if v and not any(re.search(rf"(?<![\d.]){re.escape(f)}(?!\d)", text) for f in forms(v))]


def numbers(period: dict) -> list[float]:
    out = []
    for v in period.values():
        if isinstance(v, dict):
            out += numbers(v)
        elif isinstance(v, float):
            out.append(v)
    return out


def main(folder: str) -> int:
    rates = yaml.safe_load((ROOT / "tariff" / "rates.yaml").read_text())
    failed = 0
    for sc in ("SC2", "SC9"):
        for p in rates[sc]["periods"]:
            pdf = Path(folder) / (p["pdf"] or "~")
            if not pdf.exists():
                print(f"SKIP  {sc} {p['from']}: {p['pdf'] or 'no published PDF, month is on hold'}")
                continue
            miss = missing_values(leaf_text(pdf, rates[sc]["leaf"]), numbers(p))
            failed += bool(miss)
            print(f"{'FAIL' if miss else 'ok  '}  {sc} {p['from']} Leaf {rates[sc]['leaf']} {miss or ''}")
    latest = Path(folder) / "sc-202602.pdf"
    if latest.exists():
        for c in yaml.safe_load((ROOT / "tariff" / "clauses.yaml").read_text()):
            if "excerpt" in c and "leaf" in c:
                text = re.sub(r"\s+", " ", leaf_text(latest, c["leaf"])).lower()
                hit = c["excerpt"].lower() in text
                failed += not hit
                print(f"{'ok  ' if hit else 'FAIL'}  excerpt on Leaf {c['leaf']}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
