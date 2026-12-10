# Research notes

How the club found and checked the numbers that do not come from its own records: analyst targets,
interest rates, risk premiums, sector weights, dividend dates. Also open research questions the club
is working on, such as which sectors we do not own.

The numbers themselves live in `data/source/` (for example `projections.json`), each row with its own
`source` and `source_url`. A note here explains the work behind them: where we looked, what we
checked, which sources disagreed and how that was settled. When a note and a data file disagree, fix
the data file in a pull request and say why in the note.

## Notes

| Note | Question | Status |
|---|---|---|
| [2026-12-sept22-baseline.md](2026-12-sept22-baseline.md) | What did analysts and CAPM expect for our holdings on Sept 22, 2026? | Answered; feeds the Sept 22 scorecard |
| [sector-gaps.md](sector-gaps.md) | Which of the 11 sectors do our stock picks leave out? | Open: members add research |

## Rules

- **Public sources only.** Write the date of every number and link to where it came from. For a page
  that changes (an analyst target, a fund's holdings), link a dated archived copy, such as a Wayback
  Machine capture, so anyone can see what the page said on that day.
- **Say what was checked and how.** "Confirmed on the company's investor relations page" or "two
  sources agree within 1%" is useful; "verified" alone is not.
- **Keep disagreements.** When two sources or two people disagree, write both numbers, which one we
  use and why. Do not delete the loser: it is the first thing the next person will find.
- **Never record a trade here.** Trades go in `data/source/positions.json` (`docs/decisions.md`, D4).
- **Nothing private.** No member's personal details, no coursework or private files, no account
  numbers. This repository is public.
- AI tools may draft a note. Say which tool did which check, and the person who opens the pull
  request reads the note before it merges.

## A new note

Name a one-time investigation `YYYY-MM-topic.md` and an ongoing question `topic.md`. Use these
headings, and add the note to the table above.

```markdown
# Title: the question in plain words

**Asked by:** who, when · **Status:** open / answered (date) · **Feeds:** which data file or page

## Answer
## Sources
## What was checked
## Disagreements and how they were settled
## Limits
## Open questions
```
