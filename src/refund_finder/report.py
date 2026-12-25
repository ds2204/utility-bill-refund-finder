"""Write the analyst workpaper (Excel) and the summary chart."""
from __future__ import annotations

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from . import OUT

LABEL = {
    "WRONG_TENSION": "Billed at the wrong voltage level", "WRONG_METER": "Demand from another account's meter",
    "NON_COINCIDENT": "Two meters' peaks added together", "TAX_EXEMPT_CHARGED": "Sales tax on an exempt customer",
    "CLASS_SHOULD_BE_SC9": "Left on SC 2 after outgrowing it", "SBC_CHARGED_TWICE": "Surcharge billed twice",
    "SBC_STALE_RATE": "Surcharge at an expired rate", "WRONG_SEASON": "Summer rate outside summer",
}


def sheet(wb, title, df, money, widths=None):
    ws = wb.create_sheet(title)
    ws.append([c.replace("_", " ").capitalize() for c in df.columns])
    for row in df.itertuples(index=False):
        ws.append(list(row))
    for cell in ws[1]:
        cell.font, cell.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F3A5F")
        cell.alignment = Alignment(wrap_text=True, vertical="center")
    for i, c in enumerate(df.columns, 1):
        ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(c, 15)
        if c in money:
            for cell in ws[get_column_letter(i)][1:]:
                cell.number_format = "#,##0.00;[Red]-#,##0.00"
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = ws.dimensions
    return ws


def workpaper(claims: pd.DataFrame, findings: pd.DataFrame) -> None:
    wb = Workbook()
    wb.remove(wb.active)
    f = findings.sort_values(["claim_id", "month"])
    c = claims[["claim_id", "account_id", "cause", "status", "send_to", "first_month", "last_month", "bills_claimed",
                "delivery_refund", "sales_tax_refund", "refund_claimed", "held_for_rate_check", "past_deadline"]]
    ws = sheet(wb, "Claims", c, {"delivery_refund", "sales_tax_refund", "refund_claimed", "held_for_rate_check",
                                 "past_deadline"}, {"cause": 26, "status": 38, "send_to": 22})
    col = {n: get_column_letter(i) for i, n in enumerate(f.columns, 1)}
    end = len(f) + 1
    rng = lambda n: f"Findings!${col[n]}$2:${col[n]}${end}"  # noqa: E731
    for r in range(2, len(c) + 2):  # live formulas, so a reviewer can trace every total to the bills
        ws[f"I{r}"] = f'=SUMIFS({rng("delivery_claimable")},{rng("claim_id")},A{r})'
        ws[f"J{r}"] = f'=SUMIFS({rng("tax_claimable")},{rng("claim_id")},A{r})'
        ws[f"K{r}"] = f"=I{r}+J{r}"
    t = len(c) + 3
    ws[f"H{t}"], ws[f"K{t}"] = "Ready to claim", f'=SUMIFS(K2:K{t - 2},D2:D{t - 2},"READY TO DRAFT")'
    ws[f"H{t}"].font = ws[f"K{t}"].font = Font(bold=True)
    ws[f"K{t}"].number_format = "#,##0.00"
    sheet(wb, "Findings", f, {n for n in f.columns if n.endswith(("_total", "_overcharge", "_claimable"))},
          {"cause": 26})
    notes = wb.create_sheet("Read me first", 0)
    for line in ["Refund workpaper: SYNTHETIC DATA, not real customers or real claims", "",
                 "Claims: one row per account and cause. Refund columns are formulas over the Findings sheet.",
                 "Findings: one row per bill per cause. Overcharge columns are what was found; claimable columns are",
                 "what is left after the deadline and rate-check rules.",
                 "Negative figures are months where the error helped the customer. They are netted off the claim."]:
        notes.append([line])
    notes["A1"].font = Font(bold=True, size=13)
    notes.column_dimensions["A"].width = 105
    wb.save(OUT / "refund_workpaper.xlsx")


def chart(claims: pd.DataFrame) -> None:
    s = claims[claims.status == "READY TO DRAFT"].groupby("cause").refund_claimed.sum().sort_values()
    fig, ax = plt.subplots(figsize=(8.6, 3.9), dpi=170, facecolor="#fcfcfb")
    ax.set_facecolor("#fcfcfb")
    ax.barh([LABEL[i] for i in s.index], s.values, color="#2a78d6", height=0.58)
    for i, v in enumerate(s.values):
        ax.text(v + s.max() * 0.012, i, f"${v:,.0f}", va="center", fontsize=9, color="#0b0b0b")
    ax.set_title(f"${s.sum():,.0f} in refunds ready to claim, by billing error", loc="left", fontsize=12,
                 fontweight="bold", color="#0b0b0b", pad=12)
    ax.set_xlim(0, s.max() * 1.14)
    ax.xaxis.set_visible(False)
    ax.tick_params(axis="y", length=0, labelsize=9.5, labelcolor="#333331")
    for side in ("top", "right", "bottom"):
        ax.spines[side].set_visible(False)
    ax.spines["left"].set_color("#c3c2b7")
    fig.text(0.01, 0.01, "Synthetic bills priced on Con Edison's published delivery rates", fontsize=8, color="#6b6a63")
    fig.tight_layout(rect=(0, 0.035, 1, 1))
    fig.savefig(OUT / "refunds_by_error.png")


def run() -> None:
    claims, findings = pd.read_csv(OUT / "claims.csv"), pd.read_csv(OUT / "findings.csv")
    workpaper(claims, findings)
    chart(claims)
    print("wrote refund_workpaper.xlsx and refunds_by_error.png")


if __name__ == "__main__":
    run()
