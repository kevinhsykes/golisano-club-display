# Instructions for AI coding tools

This repository runs the Golisano Investment Club's portfolio site and cafe TV display. Club
members and AI tools both change it, through issues and pull requests. Read `README.md` first.
`docs/HANDOFF.md` explains who owns what.

**Read [`docs/decisions.md`](docs/decisions.md) before you ask a question or call something
unknown.** A row marked Confirmed is settled: follow it and do not reopen it. Every live address
(site pages, TV panels, Yodeck, Canvas) is in [`docs/addresses.md`](docs/addresses.md).

## Who you are working with

Usually a club member, often the portfolio manager, who knows investing but is new to GitHub
and does not code (setup: [`START_HERE.md`](START_HERE.md)). So:

- Talk in plain words. Explain a GitHub step the first time it comes up, and say what to click.
- Do the Git work for them: branch, commit, push, open the pull request, and give them its link.
  Tell them when the `checks` are green and that they can merge.
- Show where every number comes from (the row, the report, the price snapshot), so they can
  answer "how do you know?" without you.
- If Python or Node is missing on their laptop, still make the change and open the pull request:
  its `checks` run the builds and tests. Never tell them to merge while `checks` is red.

## How we aim

The goal is the best investment club site in the world (decision D1). We usually aim too low, so:

- Judge your work by how far it moves the site toward 10/10, not only by whether it closes the
  ticket. When there is a small fix and a bold one, describe both and recommend one.
- A big change starts as a spike: a draft PR marked "do not merge", with no size limit, aiming for
  10/10, with before and after screenshots. What the club keeps lands as small PRs with
  screenshots and passing checks, split by a fresh session that did not write the spike: a new
  Claude chat is enough, since every member has a Golisano Claude account (decision D2).
- Ambition never loosens the hard rules below.

## Hard rules

- Never invent a trade, a fill price, a share count, a fee or a date. Record only what a person
  gives you (a brokerage confirmation, a screenshot, or a written message), and quote the source
  in the trade row's `source` field. If a price is not the brokerage fill, set `"estimated": true`.
- Record a trade as a new row in `data/source/positions.json` `transactions`. Never edit
  `opening_positions` or `data/source/statement-20260922.csv`.
- A stop-loss shows on the TV only with `"status": "adopted"`. Do not adopt one unless the club
  decided it, and say who decided and when.
- This repository is public. Never commit a token, password, API key, account number or a
  member's personal details. Only exception (D14): a pitch presenter's name, with their own
  consent recorded in the pitch row.
- Do not change the price source or remove the "Saved prices, not a live feed" and delay notices
  (README, "Display rules").

## Before you open a pull request

1. Run `python3 tools/snapshot_quotes.py` if you added a new symbol.
2. Run `python3 build.py` and `python3 build.py --public --out web/data/portfolio.public.json`.
3. Run `npm test` and `python3 -m unittest discover -s test -p 'test_*.py'`. All tests must pass.
4. For a change to a page, put screenshots in the pull request: a TV page (`tv.html`,
   `board.html`) at 1920x1080 only; a web page at 1440 wide and at phone width (390).
5. Open it with the `file-pr` skill and comment with `leaving-pr-comments` (`.claude/skills/`).

## How the club works here

- A trade, a display problem or an idea starts as an issue (templates in `.github/ISSUE_TEMPLATE`).
- A change goes in through a pull request that links its issue. A second member's review is not
  required; the person who asked for the change can merge it once the checks pass.
- Every push to `main` deploys the site in about one minute. Only automatic price refreshes push
  to `main` directly: the `pages` workflow (author `price-refresh[bot]`) and, until the handoff,
  Kevin's backup refresh on kpc and fnxl (authors `price-refresh[kpc]`, `price-refresh[fnxl]`).
  Today the backup makes almost every market-hours refresh (`docs/HANDOFF.md`, "How fresh are the
  prices"). People and AI tools use pull requests.
