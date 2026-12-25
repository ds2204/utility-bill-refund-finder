# Utility Bill Refund Finder

An audit of 2,840 commercial electric bills against Con Edison's published tariff. It recalculates every bill, works out why each wrong one is wrong, decides how much can still be claimed, and drafts the claim letters with Claude. Nothing Claude writes is accepted until it has been checked against the tariff and the billing data.

**The tariff and rates are real and public. The customers, meter readings, bills and errors are synthetic.** Nothing here is a finding about Con Edison or a real customer. This is an independent portfolio project and is not affiliated with or endorsed by Con Edison.

| Result | |
|---|---|
| Bills recalculated | 2,840 (40 accounts, January 2021 to November 2026) |
| Refunds ready to claim | **$547,295** across 18 accounts, in 19 claims |
| Bills with an error | 448, all found, with no correct bill flagged |
| Cause identified | 446 of 448; the other 2 went to manual review |
| First-draft letters stopped before approval | **10 of 19** |

![Refunds by billing error](outputs/refunds_by_error.png)

The detection score is perfect because I planted the errors in clean data. Real bills would score lower. The more useful results are the next two sections.

## Knowing what not to claim

A bigger claim is easy to produce and easy for a utility to reject. These three rules kept the total honest:

| If the audit had... | It would have overclaimed by |
|---|---|
| Applied the 2026 multi-meter rule to every year | **$379,297** |
| Claimed six years of sales tax instead of three | $34,980 |
| Claimed months where I could not read the rate leaf in force | $4,883 |

**The multi-meter rule.** Some accounts have two meters. Adding each meter's own peak gives a higher demand than the highest *combined* reading, so it looks like an overcharge. The current tariff supports that: Leaf 88 bills these accounts on combined demand. But that revision took effect on February 1, 2026. The 2021 version added the peaks together by default. The same billing practice was allowed in January 2026 and an error in February, so the claim starts in February.

**When the error helped the customer.** Three findings are not claims, because correcting them would raise the customer's bill. The largest is $38,067. They are listed in `outputs/claims.csv` so the client hears about them from the auditor first.

## Where the AI got it wrong, and how I caught it

**Reading the tariff.** An AI reading of the February 2026 tariff described the multi-meter rule correctly but gave no start date. I checked the same leaf in the 2021 tariff before using it on older bills, and it said something different. That check is the $379,297 above. Two other cases are in [`outputs/tariff_reading_log.csv`](outputs/tariff_reading_log.csv).

**Drafting the letters.** 10 of the 19 first drafts were stopped:

| Problem | Letters | Caught by |
|---|---|---|
| Left out a valid November 2023 bill, so the refund was too low | C07, C11 | Code |
| Asked the utility to fix an account it had already corrected | C01, C02, C04, C05, C06, C13, C16 | Code, plus one by reading |
| Asked the Tax Department to change the utility's records | C07, C10 | Reading |
| Said energy is priced per kW, when it is per kWh | C02 | Reading |

Some of this was my fault. My first claim packets left out bill dates and did not say whether an error was still happening, so Claude had to guess. I added both, and all 10 second drafts passed. The checks for dollar amounts and citations did not catch the kW mistake, which is why a person still reads every letter.

Every problem, with the original wording, is in [`outputs/ai_error_log.csv`](outputs/ai_error_log.csv). First and second drafts are both in `outputs/drafts/`.

## How it works

```
Con Edison tariff, 2021-2026 ──> dated rate rules ──> rate engine ──┐
                                                                    ├──> audit ──> claims ──> packets
30-minute meter data ──> demand and usage ──> bills ────────────────┘                            │
                                                                                                 v
                        approved letters <── checks + human read <── draft letter by Claude <────┘
```

**Rates.** [`tariff/rates.yaml`](tariff/rates.yaml) holds every delivery rate change since 2021 for SC 2 (General Small) and SC 9 (General Large), with the leaf, revision and source PDF. The structure changes too: until 2023, SC 9 had a flat charge for the first 5 kW. From 2024 it has a customer charge and one rate for every kW.

**Audit.** For each bill, the engine finds the inputs that reproduce it as printed. It then corrects one thing at a time, so each cause gets its own dollar figure and the pieces add up to the full difference. One bill can have two errors.

| Error | How it is detected | Tariff basis |
|---|---|---|
| Left on the small-business rate | Over 10 kW for two months in a row | Leaf 401 |
| Billed at the wrong voltage level | Low tension rates on a high tension account | Leaf 445 |
| Demand from the wrong meter | Billed kW equals another meter in the building | Leaf 84 |
| Two meters' peaks added together | Billed kW is above the combined 30-minute peak | Leaves 84 and 88 |
| Surcharge at an old rate, or billed twice | Compared with the statement for that month | Leaf 355 |
| Summer rate outside June to September | Bill only reproduces with the other season | Leaf 445 |
| Sales tax on an exempt customer | Tax billed after the certificate date | Tax Law 1116(a), 1139(a) |

If a difference has no clear cause, no letter is written and the bill goes to review.

**Letter checks.** Code checks every leaf and rule number, quotation, dollar amount, yearly subtotal, bill count, demand figure and date against the claim packet. Letters may cite only the provisions in [`tariff/clauses.yaml`](tariff/clauses.yaml).

## What to open first

- [`outputs/letters/C03_account_1017.md`](outputs/letters/C03_account_1017.md), a finished claim letter
- [`outputs/refund_workpaper.xlsx`](outputs/refund_workpaper.xlsx), every claim traced to its bills with live formulas
- [`src/refund_finder/audit.py`](src/refund_finder/audit.py), the audit logic
- [`outputs/ai_error_log.csv`](outputs/ai_error_log.csv), what the AI got wrong

## Run it

```bash
git clone https://github.com/ds2204/utility-bill-refund-finder.git
cd utility-bill-refund-finder
pip install -r requirements.txt
python run_all.py     # rebuild bills, audit, workpaper, and re-check the saved letters
pytest
```

No API key is needed for that. To draft new letters, delete `outputs/drafts/` and `outputs/human_review.csv`, then:

```bash
export ANTHROPIC_API_KEY=...  PYTHONPATH=src
python -m refund_finder.letters draft
python -m refund_finder.verify
python -m refund_finder.letters redraft    # only the ones that failed
```

The saved letters were drafted by Claude Haiku in a Claude session, using `prompts/claim_letter.md`. New drafts will be worded differently and may contain different mistakes.

To confirm the rates against the source, download the PDFs named in `rates.yaml` and run `python scripts/check_rates_against_pdf.py <folder>`.

## Limits

- **Delivery charges only.** Supply, the Monthly Adjustment Clause, revenue decoupling and other riders are left out. Con Edison bills have more lines than these.
- **Rate I only.** Time-of-day and standby rates are not covered.
- **Calendar-month billing.** Real bills straddle rate changes and have to be prorated.
- **No estimated reads, missing bills or scanned PDFs.** Real audits spend a lot of time there.
- **Simulator and audit read the same rate file.** The pricing code was written twice, but a mistyped rate would affect both. The PDF check and the hand-calculated tests are there for that.
- **The six-year limit is a policy assumption.** New York courts have not always treated it as automatic ([*Matter of Chernow*](https://caselaw.findlaw.com/court/ny-supreme-court/1065154.html)), so it is a setting in the audit. This is not legal advice.
- **Interest is requested, not calculated.** General Rule 12.2 ties it to rates I have not loaded.

## Sources

- [Con Edison, P.S.C. No. 10, current and historical tariffs and statements](https://www.coned.com/en/rates-tariffs/rates/electric-rates-schedule/electric-psc-10)
- [New York Tax Law § 1139](https://codes.findlaw.com/ny/tax-law/tax-sect-1139/), sales tax refunds

Deepa Shenoy · [github.com/ds2204](https://github.com/ds2204)
