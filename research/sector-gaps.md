# Which of the 11 sectors do our stock picks leave out?

**Asked by:** the club, after its December discussion of industry and sector exposure · **Status:** open: members add research
· **Feeds:** the sector coverage table on the Allocation page (in the redesign, PR #34)

## Where we stand

Through SPY, which was 41.9% of our holdings at the Dec 9 close, the club already owns a slice of
every sector in the S&P 500. The question is which sectors our **direct stock picks** cover, and
which ones we should research.

Our picks do not have a sourced GICS sector yet: issue #41 adds one for each company, with a link.
Until then, this note cannot say which sectors the picks cover. When #41 lands, fill in the
"Our picks" column from `data/source/instrument-profiles.json`.

| Sector (GICS) | S&P 500 weight, Dec 8, 2026 | Our picks | Research notes |
|---|---|---|---|
| Information Technology | 34.43% | | |
| Financials | 12.68% | | |
| Health Care | 10.67% | | |
| Consumer Discretionary | 9.69% | | |
| Communication Services | 9.27% | | |
| Industrials | 8.45% | | |
| Consumer Staples | 5.33% | | |
| Energy | 3.62% | | |
| Utilities | 2.17% | | |
| Real Estate | 1.91% | | |
| Materials | 1.77% | | |

Source for the S&P 500 weights: State Street Global Advisors, SPY fund page, "Sector Breakdown",
as of Dec 8, 2026 (https://www.ssga.com/us/en/intermediary/etfs/state-street-spdr-sp-500-etf-trust-spy).
The redesign saves these weights with their date in `data/source/benchmark-spy.json`.

## How to add to this note

- Put a sector's research in its row, or under a heading below when it needs more room: which
  companies were looked at, why, and what was decided, with dated links.
- A pitch that comes out of this research belongs in the pitch archive (issue #43), not here.
- Follow the rules in `research/README.md`: dated public sources, what was checked, and
  disagreements kept.

## Open questions

- Which sectors do our picks cover once #41 gives each company its sector?
- Which missing sectors does the club want to research first, and who is looking at each?
