# What did analysts and CAPM expect for our holdings on Sept 22, 2026?

**Asked by:** Kevin Sykes, Dec 9, 2026 ("can we do this as of the earliest data? from sept 22?")
· **Status:** answered, Dec 10, 2026 · **Feeds:** the record dated `2026-09-22` in
`data/source/projections.json`, and the Sept 22 scorecard (TV slide and the Outlook page). The record
is on branch `spike/redesign-claude` (draft PR #34) and reaches `main` with the redesign's small PRs.

## Answer

The scorecard can start on Sept 22, from sources dated on or before that day. Nothing later is used.

| Input | Value | Date | Source |
|---|---|---|---|
| Risk-free rate | 4.43% | Sept 22, 2026 | 1-year Treasury par yield, [U.S. Treasury daily par yield curve](https://home.treasury.gov/resource-center/data-chart-center/interest-rates/daily-treasury-rates.csv/all/202609?_format=csv&field_tdr_date_value_month=202609&page=&type=daily_treasury_yield_curve) |
| Market risk premium | 4.14% | Sept 1, 2026 | Aswath Damodaran, implied ERP by month, column "ERP (T12 m with sustainable payout)", [ERPbymonth.xlsx](https://pages.stern.nyu.edu/~adamodar/pc/implprem/ERPbymonth.xlsx) |
| Beta per holding | cov / var vs SPY | year ending Sept 21, 2026 | Daily closes from the Yahoo Finance chart API; at least 120 returns (`tools/risk.py`) |
| Analyst targets | 19 of 20 holdings | captured Aug 25 to Sept 22, 2026 | Wayback Machine copies of each Yahoo Finance quote page (18) and one TipRanks forecast page; link and capture time in each row |

SPY is a fund and has no analyst target. The holdings with a target were 50% of the portfolio's
value on Sept 22 (SPY was the other half), so the analysts' line covers that half only.

For comparison, the Dec 9 record uses 4.70% (1-year Treasury, Dec 9) and 4.62% (the same Damodaran
column, Dec 1).

## Targets as of Sept 22

Mean target, number of analysts and the date of the archived copy. MU and CAT were bought on Nov 11:
they have Sept 22 targets but no weight in the Sept 22 portfolio, and enter the scorecard when bought.

| Symbol | Mean target | Analysts | Captured |
|---|---|---|---|
| AAPL | $328.22 | 39 | Sept 21 |
| AMD | $616.51 | 50 | Sept 22 |
| AMZN | $329.20 | 58 | Sept 22 |
| BRK.B | $547.67 | 3 | Sept 21 |
| CEG | $348.30 | 20 | Aug 30 |
| DOCN | $175.20 | 15 | Sept 21 |
| GOOGL | $428.16 | 54 | Sept 20 |
| LIN | $547.24 | 25 | Aug 30 |
| META | $758.07 | 56 | Sept 22 |
| MKSI | $411.31 | 13 | Aug 29 |
| MSFT | $572.92 | 52 | Sept 19 |
| NFLX | $93.88 | 45 | Sept 18 |
| NVDA | $327.70 | 59 | Sept 22 |
| RDDT | $213.10 | 33 | Sept 7 |
| SOFI | $19.92 | 19 | Aug 25 |
| TSLA | $396.94 | 38 | Sept 21 |
| UPS | $116.08 | 26 | Sept 6 |
| MU | $1,513.11 | 45 | Sept 14 |
| CAT | $1,012.69 | 14 | Sept 10 |

## What was checked

- **Rates:** both read from the source files in a fact-check on Dec 9; the Damodaran workbook was read
  again on Dec 10 (see the disagreement below).
- **Which risk-free rate:** an earlier attempt used the 13-week bill (4.37% on Dec 9). The club uses
  the 1-year Treasury, because the projection's horizon is 12 months. The choice moves CAPM by 0.33
  points; beta and the premium are unaffected.
- **Today's targets, two sources:** for the Dec 9 record, Nasdaq.com and Stock Analysis agreed within
  3% for 12 of the 16 holdings both list (Nasdaq.com had no BRK.B target; SPY has none). AMD, MU, NVDA and MKSI differed by more. A third source (TipRanks) matched
  Nasdaq.com exactly for MKSI ($294.43), MU ($1,499.81) and NVDA ($227.31).
- **Dividends** used by the same scorecard: $79.20 earned since Sept 22, $63.36 received and $15.84
  still to be paid on Dec 9. UPS, MSFT, LIN and AAPL were confirmed on the companies' own investor
  relations pages; the UPS payment date is Dec 3.
- **Arithmetic:** a script re-did every dividend amount and both CAPM results (17 of 17 correct), and
  it first showed it catches planted mistakes. Two AI judges from other model families agreed the
  numbers were right.

## Disagreements and how they were settled

- **Market premium for Sept 1: 4.14% or 4.31%?** Both numbers are in Damodaran's workbook, in
  different columns of the same row:

  | Column | Sept 1, 2026 | Dec 1, 2026 |
  |---|---|---|
  | ERP (T12 m with sustainable payout) | **4.14%** | **4.62%** |
  | ERP (T12m) with adj riskfree rate | 4.31% | 4.19% |
  | ERP (T12m) | 4.09% | 3.97% |

  The Dec 9 record uses 4.62%, the "sustainable payout" column that Damodaran also quotes on his home
  page. The Sept 22 record must use the same column, so it uses **4.14%**. A Dec 9 fact-check listed
  4.31% under the right name but took it from the next column. Settled Dec 10, 2026 by reading the
  workbook.
- **TSLA's lowest target ($24.86 on Nasdaq.com, Dec 9)** looked like an error. It was judged likely
  real (one analyst publishes very low targets) but was not checked against that analyst's report.
  It does not affect the mean much and is not in the Sept 22 record.

## Limits

- Some copies are weeks older than Sept 22: SOFI (Aug 25), MKSI (Aug 29), CEG and LIN (Aug 30). The
  consensus may have moved before Sept 22.
- Yahoo Finance's mean is one aggregator's count; others differ by a few percent (see above).
- Analyst targets are price targets: their implied return leaves out dividends. CAPM is an expected
  total return for market risk alone.
- The record was made on Dec 10, after the fact. Its notes say so, and no data from after Sept 22
  is in it.

## Open questions

- Are there Wayback copies closer to Sept 22 for SOFI, MKSI, CEG and LIN? If so, should the record
  use them? A changed record is a new record, never an edit (the projections file is append-only).
