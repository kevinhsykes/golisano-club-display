# Handoff: running the club's portfolio site and TV screens

Kevin Sykes built this site and runs it until he graduates on Feb 19, 2027. This page is for the
next club manager. You do not need to write code. Most of the work happens on the GitHub website.
You can also ask an AI coding tool (for example Claude Code) to do a task in this repository. It
reads `AGENTS.md` and follows the same rules: it records only trades you give it, marks estimated
prices, runs the checks and opens a pull request for you to merge.

Read `docs/decisions.md` first: it lists what the club has settled (Confirmed) and what is still open. `docs/addresses.md` lists every live address.
Read `README.md` for the technical detail. Read `docs/ARCHITECTURE.md` for the complete system and
dependency inventory. Read `docs/INDEPENDENCE-PLAN.md` for the phased plan through February 2027.

## First week as manager

Do these in order. Each item links to a section below.

1. Get write access to the repository. An owner adds you (see "Where to click"). Without write
   access you cannot merge, run a workflow or turn a workflow back on.
2. Learn the words on this page ("Words used on this page").
3. Read "How fresh are the prices". It describes the biggest open decision that you inherit.
4. Open the Actions tab. Make sure that the `pages` workflow is enabled and its last run is green.
5. Look at every TV and at the web page. Learn the banners ("When something looks wrong").
6. Record one practice trade from the GitHub website ("Record a trade from the GitHub website").
   Use a real trade row, change only its `source` text, and close the pull request without merging.
7. Read "If a brokerage statement arrives". The Sept 22, 2026 statement is the only one on record;
   none come regularly (decision D12).
8. Put the term-start check on the club calendar ("Start of each term").
9. Read "Things only Kevin or the Institute can do". Ask about each item that is still open.

## Words used on this page

| Word | Meaning |
|---|---|
| Repository | The project on GitHub: all files and their full history. This one is `golisano-club-display`. |
| Branch | A separate copy of the files where you make a change. The real site is built from the branch `main`. |
| Commit | One saved change, with a message and an author. |
| Push | Sending commits from a computer to GitHub. |
| Pull request (PR) | A request to put the commits of a branch into `main`. Other members read it, GitHub runs the checks, and then someone merges it. |
| Workflow | An automatic job that GitHub runs. `pages` builds and publishes the site. `checks` tests each pull request. |
| Actions tab | The tab at the top of the repository page that lists every workflow run, green (passed) or red (failed). |
| Payload | The data file the pages read (`web/data/portfolio.json`). `build.py` makes it from the trade data. |

## What the club owns

| Part | Where it lives | Who must have access |
|---|---|---|
| Code, data and price history | This GitHub repository | The club's GitHub organization, plus a faculty sponsor as second admin |
| The website | GitHub Pages, built from this repository | Same as above |
| Price refresh | `.github/workflows/pages.yml`, on GitHub's own runners | It moves with the repository. But GitHub's schedule alone does not give 15-minute prices today (see "How fresh are the prices"). |
| TV screens | Yodeck, one Web Page item per screen (see README, "TV setup") | The Institute staff who run Yodeck |
| Canvas link | The club's Canvas course points to `/index.html` | The course's instructor |

Today the market-hours price refresh depends on Kevin's computers. That stops at the handoff.

## How fresh are the prices

`pages.yml` asks GitHub for a run every 15 minutes on weekdays (32 cron times a day). GitHub does
not promise to start them on time. GitHub's documentation says: "The `schedule` event can be
delayed during periods of high loads of GitHub Actions workflow runs." It also says: "If the load is
sufficiently high enough, some queued jobs may be dropped." (Source: [Events that trigger
workflows](https://docs.github.com/en/actions/writing-workflows/choosing-when-your-workflow-runs/events-that-trigger-workflows),
read 2026-12-01.)

Measured on 2026-12-01:

- From 2026-10-26 to 2026-12-01, GitHub started 85 scheduled `pages` runs (79 success, 5 failure,
  1 cancelled). None started between 13:00 and 17:59 UTC (8 AM to 12:59 PM ET in standard time).
- Since 2026-11-24, GitHub started 18 scheduled runs. All of them started between 22:16 and 09:48
  UTC, after the 4 PM ET close. None started during market hours.
- On 2026-12-01, all 19 `pages` runs from 14:32 to 21:17 UTC were `push` runs. Kevin's backup
  refresh made those pushes.
- Commits to `main` since 2026-11-24: `price-refresh[kpc]` 49, `price-refresh[fnxl]` 44,
  `price-refresh[bot]` (GitHub's own run) 15.

So Kevin's computers make almost every market-hours refresh. When they stop, expect the TV to show
the yellow "Prices are not updating" banner for most of each market day. That banner shows when the
newest saved price is more than 30 minutes old while the market is open (`web/core.js`).
After the NYSE calendar file runs out (2036), a weekday with no prices at all, or prices that stop
after 12:45 PM, reads as "Market closed" instead of that banner, because it looks like a holiday or
an early close (README, "Yearly").

To measure again, run these on a computer with the GitHub CLI (`gh`) and a copy of the repository.
Change `kevinhsykes` to the new owner after the transfer.

```sh
# Scheduled pages runs, counted by UTC start hour
gh api --paginate 'repos/kevinhsykes/golisano-club-display/actions/workflows/pages.yml/runs?event=schedule&per_page=100' \
  --jq '.workflow_runs[].run_started_at' | cut -c12-13 | sort | uniq -c
# Who made the price commits since a date
git fetch origin
git log origin/main --since=2026-11-24 --format=%an | sort | uniq -c
```

On the website: Actions > `pages` > filter "Event: schedule" shows the same runs with their start
times.

**Open decision (not made).** The faculty sponsor and the club officer choose one of these before
Feb 19, 2027:

- **(a) A refresh trigger the club owns.** Examples: a scheduler on an Institute-managed computer or
  service that starts the `pages` workflow (`workflow_dispatch`) with a club-scoped credential, or
  the Cloudflare Worker (`worker/`, `wrangler.jsonc`) on an Institute Cloudflare account.
- **(b) End-of-day prices.** Accept that prices update after the close. Then change the yellow
  banner and the checks so that they match.

Before they choose, Kevin can stop the backup on kpc and fnxl for one full market week, so that the
club sees what GitHub's schedule alone gives.

## Before Kevin leaves (checklist)

1. Pick the next owner (an officer) and a faculty sponsor. Both need GitHub accounts.
2. Create a GitHub organization for the club, or use one that the Institute gives. Add both people as owners.
3. Kevin removes his backup refresh from every computer that runs it: kpc and fnxl (see "Kevin's
   backup refresh"). Do this before the transfer. GitHub forwards git pushes to the new address, so
   a backup that is left running keeps writing to the club's repository.
4. Transfer the repository (README, "Hand it to the school", steps 1 to 4).
5. Open the new site address and the Actions tab. Run `pages` by hand once and make sure that it is
   green. Then follow the refresh decision in "How fresh are the prices". Do not expect a
   market-hours "Price snapshot" commit within 30 minutes from GitHub's schedule alone.
6. Change each Yodeck Web Page item and the Canvas link to the new address. `/screens.html` lists
   every address. GitHub does not forward the old `kevinhsykes.github.io` address, so a screen
   that still uses it goes blank.
7. Look at every TV screen and the Canvas link once.
8. The new owner records one practice trade from the website and reads the checks result. Then they
   close the pull request without merging and delete the branch.
9. Decide the price source with the faculty sponsor. The saved prices come from a Yahoo Finance
   snapshot, which is for personal use, not for a public screen (README, "Which feed"). Apply for a
   licensed feed (the Twelve Data non-profit program first), or show only `board.html` on the
   public TVs until a licensed feed runs.
10. After the transfer, check for one week that no new commit has the author `price-refresh[kpc]`,
    `price-refresh[fnxl]` or `price-refresh[fractal-north-xl]`.

## Record a trade from the GitHub website

You need write access and a "Record a trade" issue with the brokerage numbers. You do not need
Python, Node or git on your computer.

### 1. Write the trade row

Each fill is one new row at the end of the `transactions` list in `data/source/positions.json`.
Copy the fields from the issue like this:

| Issue field | JSON field | What to write |
|---|---|---|
| (none) | `id` | `YYYY-MM-DD-buy-SYMBOL` or `YYYY-MM-DD-sell-SYMBOL`, for example `2026-11-11-buy-MU`. |
| Buy or sell | `type` | `"buy"` or `"sell"`, lower case. |
| Ticker symbol | `symbol` | Upper case, as in the `instruments` list, for example `"MU"`. Berkshire is `"BRK/B"`. |
| Shares | `shares` | The number in quotes, for example `"7"`. |
| Fill price per share | `price` | The number in quotes with no `$`, for example `"824.70"`. |
| Fill price says "estimate" | `estimated` | Add `"estimated": true`. See README, "When the portfolio changes". |
| Date and time (Eastern Time) | `trade_date` | The Eastern date, for example `"2026-11-11"`. |
| Date and time (Eastern Time) | `executed_at_utc` | The same moment in UTC (table below), for example `"2026-11-11T17:54:00Z"`. |
| Date and time (Eastern Time) | `time_note` | Optional. The time as the issue gave it, for example `"about 12:54 PM ET"`. |
| Fees | `fees` | The number in quotes, or `null` if the issue gives none. |
| Stop-loss decision | `stop_loss` | `null`, or an object (below). |
| Source | `source` | Where the numbers came from: who, what document, which date. Never an account number. |
| (none) | `status` | Always `"confirmed"`. The build refuses any other value. |

**Eastern Time to UTC.** Add the hours from this table. Keep the date, unless the result passes
midnight.

| Period | Eastern Time is | Add |
|---|---|---|
| 2026-11-01 to 2027-03-13 | Standard time (EST) | 5 hours |
| 2027-03-14 to 2027-11-06 | Daylight time (EDT) | 4 hours |
| From 2027-11-07 | Standard time (EST) | 5 hours |

Example: 12:54 PM ET on 2026-11-11 is standard time. 12:54 + 5 hours = 17:54, so write
`"2026-11-11T17:54:00Z"`. Use the 24-hour clock, the letter `T` between date and time, and a `Z` at
the end.

**Stop-loss values.** `stop_loss` is `null` when the club decided no stop. Otherwise it is an object:

- `price` (required): the stop level in quotes, for example `"659.76"`.
- `status`: `"adopted"` or `"proposed"`. Only `"adopted"` shows on the TV and the portfolio page.
  `"proposed"` shows only on the trades page, for discussion. A missing `status` counts as
  `"adopted"`. Use `"adopted"` only when the club decided it, and write who decided and when in
  `note`.
- `rule`, `kind`, `note`, `pct_below_buy`: free text that the pages show. `pct_below_buy` is a
  number in quotes, for example `"20"`.

**Worked example.** The MU buy of 2026-11-11 is already in `positions.json`. Its issue would say:
Buy, MU, 7 shares, 824.70, 2026-11-11 12:54 PM, no fees, a proposed 20% stop. That becomes:

```json
{"id": "2026-11-11-buy-MU", "type": "buy", "symbol": "MU", "trade_date": "2026-11-11",
 "executed_at_utc": "2026-11-11T17:54:00Z", "time_note": "about 12:54 PM ET",
 "shares": "7", "price": "824.70", "fees": null, "status": "confirmed",
 "source": "where the fill came from",
 "stop_loss": {"status": "proposed", "rule": "Sell if MU closes 20% or more below the buy price.",
               "pct_below_buy": "20", "price": "659.76",
               "kind": "closing-price rule; no stop order recorded at the broker",
               "note": "who decided and when"}}
```

Put a comma after the `}` of the row before yours. Do not edit `opening_positions` or
`data/source/statement-20260922.csv`.

### 2. Open the pull request

1. On the repository page, open the Code tab.
2. Open the folder `data`, then `source`, then the file `positions.json`.
3. Click the pencil icon ("Edit this file") at the top right of the file.
4. Add your row at the end of the `transactions` list.
5. Click "Commit changes...".
6. In the dialog, write a short message, for example "Record trade: buy MU 2026-11-11".
7. Select "Create a new branch for this commit and start a pull request". Do not select "Commit
   directly to the `main` branch".
8. Click "Propose changes".
9. On the next page, write the issue number after `Closes #` in the description. Fill in the template.
10. Click "Create pull request".

### 3. Read the checks result

1. Scroll to the bottom of the pull request. Find the `checks` line.
2. Wait until it stops spinning. It takes about one to two minutes.
3. A green check mark means that both builds and all tests passed. This satisfies the build and
   test items in the template.
4. A red X means that something failed. Click "Details" next to `checks`. Open the red step and read
   the last lines.
5. To fix the row, open the "Files changed" tab, click the "..." menu on the file, and click "Edit
   file". Commit to the same branch. The checks run again.

Common red results:

| The log says | Meaning | Do this |
|---|---|---|
| `positions.json: transaction ...` | A field in your row is missing or wrong. The message names it. | Correct the row. |
| `trades [...] are after the newest saved quote` | The trade is newer than the saved prices on `main`. | Wait until a "Price snapshot" commit newer than the trade is on `main` (see "How fresh are the prices"). Then commit any small fix to the branch, so that the checks run again. |
| `quotes-current.json has no quote for current holdings` | The trade adds a new ticker. The checks job cannot fetch prices. | See "A new ticker: four places". Today this needs one person who can run the appendix steps. |
| `Expecting ',' delimiter` or a similar JSON error | A comma, quote mark or bracket is missing. | Compare your row with the worked example. |

### 4. Merge

1. Read "Files changed" once and compare every number with the trade as reported. No second
   review is required.
2. When `checks` is green, click "Merge pull request", then "Confirm merge".
3. Click "Delete branch".
4. Open the Actions tab. Wait until the `pages` run for your merge is green (about one minute).
5. Open `trades.html` on the live site and look for the trade.

## A new ticker: four places

A trade in a symbol that the club does not hold yet needs four edits in the same pull request:

1. `data/source/positions.json`: a row in `instruments` with `symbol`, `name`, `currency` and
   `tv_symbol` (for example `NASDAQ:MU`). The build fails without the `tv_symbol`.
2. `data/source/instrument-profiles.json`: a row in `instruments` (industry, description, investor
   relations link). The build does not fail without it, but the pages then show no profile.
3. `worker/index.js`: add the symbol to `SYMBOLS`. A test fails until it matches the holdings.
4. `web/board.html`: add `['EXCHANGE:SYMBOL', 'SYMBOL']` to `SYMBOLS`. No test checks this list,
   so `board.html` leaves out the holding if you forget it.

The checks job also needs a saved quote for the new symbol. `tools/snapshot_quotes.py` gets it,
and only a person with the appendix setup can run it on the branch today.

## If a brokerage statement arrives

The Sept 22, 2026 statement is the only one on record, and none come regularly (decision D12).
Holdings come from that statement plus the trades the portfolio manager reports, and dividends
from public records. Whether to ask for an occasional statement is open (decision O6). When one
does arrive:

1. Keep it in club storage, not in this public repository.
2. Open `index.html` on the live site on a laptop. Its table lists the shares of each holding. Phones
   hide that column.
3. Compare the share count of each holding with the statement.
4. If a number differs, find the missing or wrong trade. Open a "Record a trade" issue with the
   statement as the source. Fix the row through a pull request.
5. Write the statement date and the result ("match" or the issue number) in the club's records.
   A matched statement can replace estimated trade prices: set the fill and say so in `source`.

Do not add the statement file to this public repository unless the account numbers are removed.

## Start of each term

1. Open the Actions tab. Click `pages` in the left list.
2. If a banner says the workflow is disabled, click "Enable workflow". You need write access.
3. Make sure that the last `pages` run is green.

GitHub's documentation says: "In a public repository, scheduled workflows are automatically disabled
when no repository activity has occurred in 60 days." (Source: [Disabling and enabling a
workflow](https://docs.github.com/en/actions/managing-workflow-runs-and-deployments/managing-workflow-runs/disabling-and-enabling-a-workflow),
read 2026-12-01.) That page does not say what counts as activity. Do this check also before each
long break. GitHub sends notices about scheduled workflows to "the user who last modified the cron
syntax in the workflow file" (Events that trigger workflows, above). Today that is Kevin.

## Where to click

| Action | Where to click | Needs write access |
|---|---|---|
| See workflow runs | Actions tab | No |
| Run `pages` by hand | Actions tab > `pages` > "Run workflow" > "Run workflow" | Yes |
| Re-run a failed run | Actions tab > the red run > "Re-run jobs" > "Re-run failed jobs" | Yes |
| Turn `pages` back on | Actions tab > `pages` > "Enable workflow" | Yes |
| Edit a file | Code tab > the file > pencil icon | Yes (others make a fork) |
| See open pull requests | Pull requests tab | No |
| Read a check log | The pull request > "Details" next to `checks` | No |
| Open an issue | Issues tab > "New issue" > a template | No |
| Add a person | Settings > "Collaborators" (personal account) or "Collaborators and teams" (organization) | Admin |
| Pages deploy rules | Settings > Environments > `github-pages` | Admin |
| Pages source | Settings > Pages > Source "GitHub Actions" | Admin |

## Weekly and per-trade work

- **After a trade:** follow "Record a trade from the GitHub website". A new ticker needs the four
  edits in "A new ticker: four places".
- **Stop-loss levels:** see "Stop-loss values" above.
- **No price given:** the portfolio manager usually reports shares and time, not an exact fill.
  Use the market price at the trade time, set `"estimated": true`, `"fill_expected": false` and a
  `price_note` that says where the price came from. The pages mark it "EST".
- **Cash:** when the portfolio manager reports the account's cash balance, add a row to
  `cash_reports` in `positions.json` (README, "When the portfolio changes"). The newest balance is
  added to portfolio value.
- **Each week:** open the Actions tab and look for red runs.

## Yearly work

- `data/source/xnys-calendar.json` covers NYSE holidays through 2036. When NYSE announces a new
  year's holidays, compare them with the file; renew it with one command if a rule changed
  (README, "Yearly").
- Once a year, read the "Which feed" section of the README. The saved prices come from a Yahoo
  Finance snapshot, which is for personal use. A licensed feed (the Twelve Data non-profit program
  is the first one to try) is the correct long-term source for a public screen.

## When something looks wrong

| You see | Do this |
|---|---|
| Yellow banner "Prices are not updating" on a market day | Read "How fresh are the prices" first: after Kevin's backup stops, this can be normal until the club decides the refresh. Then open the Actions tab and read the last red `pages` run. Click "Run workflow" to try again. |
| Grey banner | The market is closed. Nothing is wrong. |
| An open issue "Site update failing" | A `pages` run failed. Open the run linked in the issue and read the red step. Click "Run workflow" to try again. Close the issue when a run passes. |
| An open issue "Price history stale" | The prices still update, but the charts and risk figures use old daily closes. Open the run linked in the issue and read the warning. Click "Run workflow" to try again. Close the issue when the history is current. |
| A wrong share count or fill price for a trade | Compare it with the trade as reported (or the brokerage record). If the trade row is wrong, fix it in `positions.json` through a pull request. Do not edit `opening_positions` or the statement CSV. |
| A wrong current market price | Do not edit any trade row. The price comes from the saved quote snapshot. Wait for the next refresh, or run the `pages` workflow by hand. If it stays wrong, open a "Display or site problem" issue. |
| A TV shows an old page | The page reloads itself every 6 hours and when the site changes. Restart the screen in Yodeck. |
| The `pages` workflow shows "disabled" | See "Start of each term". Click "Enable workflow" on the Actions tab. |
| The deploy step fails with a message that the branch is not allowed to deploy | Open Settings > Environments > `github-pages`. Under deployment branches, make sure that `main` is allowed. |
| Many runs fail at once, or the deploy step fails with a server error | Open https://www.githubstatus.com. When GitHub is working again, open the red run and click "Re-run jobs" > "Re-run failed jobs". |
| The calendar has no earnings or ex-dividend dates, or old ones | Open the last scheduled `pages` run, open the build job, and read the "Refresh saved prices" step for `WARNING` lines from `tools/snapshot_calendar.py`. It runs at most once a day; a failed source keeps the previous dates. To refresh by hand: `python3 tools/snapshot_calendar.py`, then a pull request. |
| The headlines panel is empty | Open the last scheduled `pages` run, open the build job, and read the "Refresh saved prices" step. Look for the line "... headlines from ... holdings; failed: ...". Yahoo can stop its feeds. A failure here never stops prices or the deploy. |
| NYSE announces a special closure (for example a national day of mourning) | Add the date (`YYYY-MM-DD`) to `weekday_holidays` in `data/source/xnys-calendar.json` through a pull request. Without it, the pages treat the day as open and can show the yellow banner. |
| The pages say "Market closed" on a weekday during market hours | Either a holiday after the calendar file ran out (see README, "Yearly"), or the prices stopped updating after the file ran out. Check the date against NYSE's holiday list. |
| A `pages` run fails at "Commit refreshed prices" with "push declined" or "rule violations" | The `main needs checks` ruleset (Settings > Rules > Rulesets) only lets the refresh push with the `price-refresh` deploy key. Check that Settings > Deploy keys still lists `price-refresh` with write access and that the secret `PRICE_REFRESH_DEPLOY_KEY` exists (Settings > Secrets and variables > Actions). To replace the key, make a new pair, add the public half as the deploy key and the private half as the secret. To unblock the prices right away, set the ruleset to Disabled, then fix the key. |

## Kevin's backup refresh (goes away at the handoff)

Until February, Kevin's own computers refresh the prices during market hours. Today they make almost
every market-hours refresh (see "How fresh are the prices"). This backup is not part of what the
club owns.

**Every computer that runs or ran a backup.** Each one must be uninstalled before the transfer.

| Computer | What runs there | Commit author | Remove with |
|---|---|---|---|
| kpc | `golisano-fleet-refresh` timer, offset 0, with the live-site check | `price-refresh[kpc]` | `tools/fleet_refresh_install.sh uninstall`, then delete `~/.local/share/golisano-refresh` |
| kpc | Older `golisano-refresh.timer` (disabled 2026-11-11). On 2026-12-01 its files (`~/.local/bin/golisano-refresh`, `~/.config/systemd/user/golisano-refresh.{service,timer}`) were not found on kpc or fnxl. | none of its own | Nothing to remove. Confirm it is still gone: `ls` the three paths (expect "No such file or directory"), then `systemctl --user list-unit-files \| grep golisano-refresh` (expect no `golisano-refresh.service` or `.timer` line). |
| fnxl | `golisano-fleet-refresh` timer, offset 7 | `price-refresh[fnxl]` | `tools/fleet_refresh_install.sh uninstall`, then delete `~/.local/share/golisano-refresh` |
| (older commits) | Commits with author `price-refresh[fractal-north-xl]` | `price-refresh[fractal-north-xl]` | Kevin confirms which computer this was and that it runs no backup. |

- **What it does:** `tools/fleet_refresh.sh` runs every 15 minutes in market hours, at different
  minutes on each computer. It reads `collected_at_utc` from the saved prices on GitHub. If the
  prices are less than 16 minutes old, it stops. If they are older, it refreshes the prices in its
  own copy of the repository, runs the checks, and pushes to `main`. The push starts the normal
  `pages` workflow, which deploys the site.
- **Live-site check (kpc only, `GOLISANO_SERVED_CHECK=1`):** when the saved prices on GitHub are
  fresh and the newest commit is at least 15 minutes old, it also reads the prices the live site
  serves (`api/quotes`). If those are over 45 minutes old (GitHub caches them for up to 10), the
  deploy failed, so it asks GitHub to run the `pages` workflow again (`gh workflow run`), or pushes
  an empty "Redeploy" commit if that request fails. At most one redeploy per 45 minutes. A deploy
  that fails after the last check on kpc (4:17 PM ET) waits for the next market day.
- **Credentials:** it pushes with the GitHub CLI login on each computer, which is Kevin's account.
  The freshness check and the push use git only, so the GitHub API rate limit cannot stop them.
- **Commits:** its commit messages end with the computer's name, for example
  "Price snapshot ... (kpc)". GitHub's own commits have no computer name.
- **Install:** `tools/fleet_refresh_install.sh install <offset-minutes>`. It installs systemd user
  units, so it works only on Linux. The computer needs git, Python 3.12, Node 22 or newer (set
  `GOLISANO_NODE` if `node` is older), and push access to the repository.
- **Check:** `tools/fleet_refresh_install.sh status`.

Do not reinstall this backup on a student's own computer as the long-term answer. That is the
open decision in "How fresh are the prices".

## Things only Kevin or the Institute can do

These items cannot be done by a change to this repository. Each needs a person with the right
account or the right authority.

| Item | Who decides or acts | By when |
|---|---|---|
| Name the faculty sponsor and add them as a collaborator. (The next portfolio manager and a student site maintainer were added as collaborators on 2026-12-09.) | Faculty sponsor and Kevin | Now. The plan's Phase 0 target (November 2026) was missed. |
| Create or get the club or Institute GitHub organization and transfer the repository, early enough to change Yodeck and Canvas while Kevin is here. | Faculty sponsor, Institute staff, Kevin | Plan target January 2027, before Feb 19, 2027 |
| Measure GitHub's schedule alone (stop kpc and fnxl for one market week), then choose the refresh: a club-owned trigger or end-of-day prices. | Kevin (measure); faculty sponsor and officer (choose) | Before Feb 19, 2027 |
| Uninstall the backup on kpc and fnxl, and confirm the old `golisano-refresh` files are still gone (not found on 2026-12-01). | Kevin | Before the transfer |
| Confirm the organization's Actions and Pages policy (INDEPENDENCE-PLAN, Step 1.1). | An organization owner | Before the transfer |
| Add the branch ruleset on `main` (INDEPENDENCE-PLAN, Step 2.3). | An organization owner | After the transfer, before Feb 19, 2027 |
| Set an owner and a decision date for the licensed price feed (Yahoo is personal-use data). | Faculty sponsor and officer | Owner and date before Feb 19, 2027 |
| Record which role holds the Cloudflare and Twelve Data accounts, if the club uses them (roles only, never keys). | Faculty sponsor and officer | When the feed is decided |
| Decide whether to ask for an occasional statement (decision O6). Only if it costs the broker contact little. | Portfolio manager | When useful |
| Choose a licence for the code (or a written assignment to the Institute). The repository has no LICENSE file. This is a legal question. | Kevin and the faculty sponsor | Before the transfer |
| Remove Kevin's access after the final independence test. | Faculty sponsor and officer | After the final test (INDEPENDENCE-PLAN, Step 4.2) |

## Appendix: work on your own computer (optional)

You need this only to add a new ticker, to refresh prices by hand, or to change code. Everything
else works on the GitHub website.

Install:

- Python 3.12: https://www.python.org/downloads/
- Node 22 or newer: https://nodejs.org/
- Git: https://git-scm.com/downloads
- Optional, the GitHub CLI: https://cli.github.com/

Steps:

1. Clone the repository: `git clone https://github.com/kevinhsykes/golisano-club-display.git`
   (use the new owner after the transfer).
2. Make a branch: `git switch -c trade-YYYY-MM-DD-SYMBOL`.
3. Edit `data/source/positions.json` (and the four places for a new ticker).
4. If you added a symbol, or the trade is newer than the saved prices, run
   `python3 tools/snapshot_quotes.py && python3 tools/snapshot_history.py`.
5. Run `python3 build.py` and `python3 build.py --public --out web/data/portfolio.public.json`.
6. Run `npm test` and `python3 -m unittest discover -s test -p 'test_*.py'`. Run the builds first:
   the tests read the payload that the build makes.
7. Commit, push the branch, and open a pull request on the website.
