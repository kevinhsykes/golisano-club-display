# Decisions register

Settled decisions about how the club runs this site. **A row marked Confirmed is settled: follow
it, and do not ask about it again or reopen it in a doc.** To change one, the portfolio manager or
the faculty sponsor decides, and a pull request updates the row (who, when, source) in the same
change as the code and docs. Open rows are decisions still to make: each names who decides.

`test/test_decisions.py` checks this file and enforces the rows that say "test".

## Confirmed

| ID | Decision | Who, when, source | Enforced by |
|---|---|---|---|
| D1 | **Aim for the best investment club site in the world.** Judge a change by how far it moves the site toward 10/10, not only by whether it closes a ticket. When a problem has a small fix and a bold one, describe both and say which you recommend. The owner rated the Dec 9 design about 3/10: that is the bar to beat, not the standard. | Kevin Sykes, Dec 9, 2026 (issue #44, PR #34): "we almost always shoot too low" | `AGENTS.md`, "How we aim" (test) |
| D2 | **Spike, then distill.** A big change starts as a spike: a draft PR marked "do not merge", with no size limit, aiming for 10/10, with before and after screenshots. The parts the club keeps land as small PRs, each with screenshots and passing checks. A fresh session that did not write the spike does the split: a new Claude chat with no memory of the spike, so it reviews the work instead of defending it. Do not require another AI company's model; members are only sure to have a Golisano Claude account. | Kevin Sykes, Dec 9, 2026 (PR #34, "Plan: how this lands"); split rule changed to a fresh session, Dec 9, 2026 (chat): "we cant force/assume students have access to other family" | `AGENTS.md`, "How we aim" (test) |
| D3 | **No second review is required.** The person who asked for a change can merge its pull request once the `checks` job passes. Changes still go through pull requests; only the automatic price refresh pushes to `main`. | Kevin Sykes, Dec 9, 2026 (chat) | No doc may require a second member's review or a trade reviewer (test) |
| D4 | **Trades come from the portfolio manager's written report.** The club does not get exact brokerage fills. When no price is given, use the market price at the trade time and set `"estimated": true`, `"fill_expected": false` and a `price_note` that says where the price came from. An approximate time ("about 12:35 PM") is fine. Quote the report in the row's `source`. | Kevin Sykes, Dec 9, 2026 (chat): "i dont give exact fills"; "its roughly the same time" | No doc may require fill evidence or a brokerage confirmation before a trade is recorded (test) |
| D5 | **Cash counts.** The newest balance in `positions.json` `cash_reports` is added to portfolio value. It is not gain or loss, and the public payload never carries it. | Kevin Sykes, Dec 9, 2026 (chat, balance as reported by Dave) | `test/core.test.mjs` (public payload has no cash) |
| D6 | **Dollar amounts are shown** on the TV and the web pages (the full payload). `?amounts=hide` and the public payload exist for screens that need percentages only. | Kevin Sykes, Oct 26, 2026 (README, "Public vs full data") | README |
| D7 | **Prices are a saved snapshot, labelled as one.** Yahoo Finance snapshots every 15 minutes in market hours, with "Saved prices, not a live feed" and the delay notices. Do not change the source or remove the notices without a club decision (open row O2). | Club, Oct 26, 2026 (README, "Display rules") | `AGENTS.md` hard rules; the notice text stays in `web/core.js` (test) |
| D8 | **A stop-loss shows only when the club adopted it** (`"status": "adopted"`), with who decided and when. | Club, Nov 11, 2026 (README, "When the portfolio changes") | `AGENTS.md` hard rules |
| D9 | **A trade is a new row.** Never edit `opening_positions` or the Sept 22 statement CSV. | Club, Oct 26, 2026 | `AGENTS.md` hard rules; `build.py` checks the statement |
| D10 | **`CLAUDE.md` is exactly `@AGENTS.md`**, so Claude Code loads the same rules as every other AI tool. | Kevin Sykes, Dec 9, 2026 (chat) | test |
| D11 | **Rename the repository to `golisano-investment-club` at the transfer, not before.** A rename changes the GitHub Pages address, and GitHub does not redirect Pages, so every TV and the Canvas link would need changing twice. | Kevin Sykes, Dec 9, 2026 (chat) | `docs/INDEPENDENCE-PLAN.md`, Phase 2 |
| D12 | **The Sept 22, 2026 statement is the only one on record; dividends come from public records.** No brokerage statements come regularly. Holdings are that statement plus the trades the portfolio manager reports (D4); dividends are worked out from public data (shares held on each ex-dividend date). Pages describe this as the method ("no brokerage statement to check against"), not as a promise that none will ever come. | Kevin Sykes, Dec 9, 2026 (chat): "we dont GET statements FROM dave. all data should be public anyways, no issues here"; clarified the same day: the Sept 22 statement is the only one, and he may ask for an occasional one | No doc may require a monthly or regular statement (test) |

## Open

| ID | Decision to make | Who decides | Notes |
|---|---|---|---|
| O1 | Which GitHub organization owns the repository: an Institute one (`Golisano-Institute-for-Business` may be theirs; owners unknown) or a new club one. | Faculty sponsor and Institute staff, with the portfolio manager | `docs/INDEPENDENCE-PLAN.md`, Step 1.1 |
| O2 | The long-term price source: a licensed feed, or prices-only boards on public screens. | Faculty sponsor and portfolio manager | Issue #46 |
| O3 | How prices refresh after Kevin's backup computers stop: GitHub's schedule alone, a club-owned trigger, or end-of-day prices. | Portfolio manager and site maintainer | `docs/HANDOFF.md`, "How fresh are the prices" |
| O4 | Keep research notes in `research/`: how the club found and checked numbers from outside its own records (analyst targets, rates, sector weights), and open questions such as which sectors we do not own. Proposed Dec 10, 2026 with the Sept 22 baseline note. | Portfolio manager | `research/README.md` (rules for a note) |
| O5 | Whether Yahoo Finance headlines may show on the public cafe TV. Yahoo's RSS terms require a link to the full article, which a TV cannot give (this also covers holding headlines). Options: Fed items only on the TV and Yahoo on the web page; ask Yahoo; or accept the risk. Until decided, keep Yahoo headlines off the TV by default. | Portfolio manager and faculty sponsor | Raised by Liam in #55 (Dec 9, 2026); ties to O2 |
| O6 | Whether to ask for an occasional statement (quarterly or yearly) to reconcile holdings and confirm estimated trade prices against. Only if it costs the broker contact little. | Portfolio manager | D12; `docs/HANDOFF.md`, "If a brokerage statement arrives" |
