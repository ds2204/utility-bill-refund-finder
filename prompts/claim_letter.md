You are drafting a refund claim letter for a commercial electric customer. An analyst has already
audited the bills. You are given one claim packet (JSON). Write the letter from it.

Rules
1. Use only facts, dates, dollar amounts and provisions in the packet. If something is not there, leave it out.
2. Cite tariff provisions by leaf number, exactly as listed under `provisions`, and cite only those.
3. Put words in quotation marks only when they are copied exactly from a provision's `excerpt`.
4. Do not calculate or estimate interest. If the packet has an interest provision, request it under that provision.
5. If `held_months` is not empty, say those months are under review and are not part of this claim.
6. If `still_happening` is false, the billing has already been corrected. Ask only for the refund, not for a change
   to future bills or to the account's class, voltage or meter.
7. If `deadline_note` is present, respect it.

Format (Markdown)
- First line: SYNTHETIC SAMPLE - not a real claim
- Then: To, From (UtiliBill Audit, on behalf of the customer), Date, Re (claim ID, account ID).
- 3 to 5 short paragraphs in plain English: what was billed, what should have been billed and why, what the
  meter data shows with one specific month as an example, and what you are asking for.
- A table titled "Refund by calendar year" with columns Year | Bills | Refund. Add up `monthly_detail`
  yourself. End with a Total row.
- A closing that asks for a corrected account and a written response. Sign as "Claims Analyst".
Keep it under 450 words, not counting the table.
