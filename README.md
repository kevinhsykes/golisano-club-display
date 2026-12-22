# Golisano Investment Club — portfolio display

**New here? Read [`START_HERE.md`](START_HERE.md)** (school laptop setup and working with Claude, no coding needed).

A cafe TV view and a web page (linked from the club's Canvas course) showing the club's
holdings (18 since the Dec 9, 2026 trades). Today the prices are a saved snapshot (see "Hosting
today"). GitHub's schedule asks for a refresh every 15 minutes while the market is open, but
GitHub rarely starts those runs on time; `docs/HANDOFF.md`, "How fresh are the prices", has the
measurements. The Cloudflare Worker below refreshes every minute once a licensed feed is connected.

| Page | Path | Use |
|---|---|---|
| Live board (interim) | `/board.html` | TV view that works today with no account or key: TradingView's free widget shows 15-minute-delayed prices for the holdings. No portfolio value. Also works opened as a local file. |
| TV view | `/tv.html` | Full-screen 16:9 display for the cafe: value, day change, return with dividends, and a set of rotating panels (`docs/addresses.md` lists them all, with each `?panel=` address). |
| Web view | `/` (`index.html`) | Phones and laptops. The Canvas page links here. Sortable holdings table. |
| Trades | `/trades.html` | Every buy and sale since the Sept 22 statement, with realized gains and stop-loss rules, and who pitched each holding. |
| Trade memo | `/moves.html` | One trade day: what was sold and bought, before and after, cash, results. The TV's QR code opens it. |
| More pages | `/holding.html`, `/performance.html`, `/day.html`, `/allocation.html`, `/risk.html`, `/outlook.html`, `/dividends.html`, `/calendar.html`, `/report.html`, `/methods.html` | One holding; what moved the return; any single day since Sept 22 (`?d=YYYY-MM-DD`); where the money is; risk; forecasts and the Sept 22 scorecard; dividends; dates; a printable monthly report; how each number is made. Every address is in `docs/addresses.md`. |
| Feed | `/feed.xml` | Atom feed of trade days (symbols and trade prices only). |
| Quotes API | `/api/quotes` | Latest complete set of quotes, one per holding (last good set if a refresh fails). |
| History API | `/api/history` | One closing snapshot per trading day. |
| Health | `/api/health` | Last refresh attempt, error text if it failed, newest quote time. |

## How prices get here

```
Cloudflare cron (every minute, weekdays)          browser (TV / web)
  -> NYSE calendar: open, or <=20 min after close    -> loads data/portfolio.json (holdings)
  -> one request to the quote feed for all symbols  -> polls /api/quotes every 60 s
  -> validate every symbol, never older than stored -> recomputes value, day change, weights
  -> KV "quotes:latest" (+ "history" after close)    -> shows "Prices delayed 15 minutes · source"
```

A failed or partial refresh never replaces good prices. The pages show a yellow banner when
prices stop updating during market hours, and a grey one when the market is closed.

## Display rules (why prices are delayed)

Exchanges do not charge for prices delayed at least 15 minutes, but every display must say so
at or near the top, and a scrolling ticker must repeat the notice at least every 90 seconds
(CTA, UTP, Nasdaq, NYSE and Cboe policies). Both pages do this from the feed's metadata.
Real-time prices on a public screen need exchange display licences that cost far more than
the club can justify. The feed vendor's own terms must also allow showing its data to other
people; most free and personal plans do not.

A finished trading day is valued at Yahoo's official daily close (after the closing auction), for
the holdings and the S&P 500 alike; saved prices stand in only for the day in progress (decision D15).

## Which feed

The feed's licence decides this, not its price. Checked 2026-10-21:

| Feed | Cost | Can it be shown on the TV and Canvas? |
|---|---|---|
| Twelve Data non-profit program | $0 if approved | Yes, if the granted plan covers external display. Apply in the Institute's name (it is a 501(c)(3)). |
| Twelve Data Venture | from $149/mo (610 credits/min; $499 top tier) | Yes for commercial display; confirm whether the "US Equities Add-On" is needed for a public TV. `PROVIDER=twelvedata`. |
| Tiingo EOD + IEX redistribution | $250/mo (startup) | Yes: display redistribution tier, sold through sales. `PROVIDER=tiingo`. |
| TradingView widgets | $0 | Prices only (no export, so no portfolio math). Used by `board.html`. |
| Twelve Data Basic/Grow, Finnhub, Alpaca, Massive (Polygon), Tiingo Starter/Power, Alpha Vantage, FMP, EODHD, Google Finance, Yahoo | various | No: personal or internal use only, or no redistribution. No adapter on purpose. |

Twelve Data's default US feed is real-time from venues covering about 5% of US volume, so the
pages label it "not sourced from all markets" (`MARKET_SCOPE=partial`).

## Public vs full data

`python3 build.py --public --out web/data/portfolio.public.json` writes a percent-only payload.
Its figures are **approximate on purpose**: exact percentages give the share counts back (share
counts are whole numbers, so exact weights or an exact return series can be solved for them).
When the holdings change, build.py rounds each weight to 1 point (a larger step if the portfolio
is small next to its highest share price), each holding's gain vs cost to 1%, and the portfolio's
gain and return to 0.1%, at prices fixed for that period. The pages move those rounded figures
with live prices and mark them "≈". `test/test_public_privacy.py` attacks the payload (an
integer-scale search, a share-ratio search, cost-basis recovery, a regression on a year of
closes); share counts, cost basis and dollar values cannot be recovered from it. It tells you each
weight to about a point, so it shows roughly how many shares of each holding there are relative
to the others, but not how many.

`python3 build.py` writes the full payload with exact share counts and dollar values. The
deployed site uses the full payload: Kevin Sykes decided on 2026-10-26 that showing dollar
amounts on the cafe TV is fine (decision D6). The share counts and costs are also in
`data/source/` in this public repository. So the public payload hides numbers only on a screen
that uses it; it does not make the club's holdings private. To switch a screen to percent only,
open `tv.html?amounts=hide` (exact percentages from the full payload), or point
`?data=data/portfolio.public.json` at the public payload.

## Hosting today: GitHub Pages (live since 2026-10-26)

The site is served from this repository by GitHub Pages: https://kevinhsykes.github.io/golisano-club-display/
(`/tv.html` for the cafe TV, `/index.html` for phones and laptops). `.github/workflows/pages.yml`
deploys `web/` on every push to `main`. On a schedule it refreshes the saved prices from a Yahoo
Finance snapshot and commits them back. The schedule asks for every 15 minutes during US market
hours, but measured on 2026-12-01 GitHub started almost none of those runs in market hours. Until
the handoff, Kevin's backup refresh on his computers kpc and fnxl makes almost every market-hours
refresh (`docs/HANDOFF.md`, "How fresh are the prices" and "Kevin's backup refresh"). That snapshot is personal-use data,
so the pages say "Saved prices, not a live feed"; the licensed feed below replaces it for the public
screen. The deployed `web/data/portfolio.json` is built in the workflow and carries dollar amounts;
use `?amounts=hide` on either page to show percentages only.

### Hand it to the school

`docs/HANDOFF.md` is the full handoff checklist for the next owner. Read
`docs/ARCHITECTURE.md` for the complete system and dependency inventory. Read
`docs/INDEPENDENCE-PLAN.md` for the phased move away from Kevin's accounts and computers. The steps below move the site.

1. In GitHub: Settings > General > Transfer ownership, to the Institute's or club's GitHub organization
   (or a faculty sponsor's account). History, the workflow and the Pages site move with it; the site
   address becomes `https://<org>.github.io/golisano-club-display/`.
2. In the new home: Settings > Pages > Source "GitHub Actions" (one click if it did not carry over),
   and Settings > Actions > allow workflows. Then open the Actions tab, click `pages`, and click
   "Run workflow". An organization owner must first confirm the organization's Actions and Pages
   policy (`docs/INDEPENDENCE-PLAN.md`, Step 1.1).
3. Point the TV devices at the new `/tv.html` address and the Canvas link at `/index.html`.
4. Add a second admin (faculty sponsor) so the site survives officer turnover.

## Deploy (club- or institute-owned Cloudflare account)

```sh
npm install --save-dev wrangler
npx wrangler login
npx wrangler kv namespace create QUOTES           # put the id in wrangler.jsonc
npx wrangler secret put TWELVEDATA_KEY            # or TIINGO_KEY with PROVIDER "tiingo"
python3 build.py --public --out web/data/portfolio.json
npm test
npx wrangler deploy
```

Then open `/api/health` during market hours; `last_attempt.ok` should be `true` and
`newest_quote_utc` within a few minutes of now.

## When the portfolio changes

`data/source/positions.json` keeps the Sept 22 statement frozen in `opening_positions` (checked
against `statement-20260922.csv`) and records every later trade in `transactions`. Do not edit
the opening positions or the CSV for a trade. Add one row per fill instead:

```json
{"id": "2026-11-11-buy-MU", "type": "buy", "symbol": "MU", "trade_date": "2026-11-11",
 "executed_at_utc": "2026-11-11T17:54:00Z", "shares": "7", "price": "824.70", "fees": null,
 "status": "confirmed", "source": "where the fill came from",
 "stop_loss": {"price": "659.76", "pct_below_buy": "20", "rule": "...", "kind": "..."}}
```

- `stop_loss.status` is `adopted` or `proposed`. Only an adopted stop shows on the TV and the
  portfolio page (level, distance, warnings). A proposed stop shows only on the trades page, marked
  "for club discussion". A missing status counts as adopted.
- Cash: when a member reports the account's cash balance, add a row to `cash_reports` with
  `balance`, `as_of_utc` and `source`. The newest row is added to portfolio value (full payload only);
  it is not gain or loss.
- `type` is `buy` or `sell`. A sell removes shares at average cost; its gain shows as realized.
- Set `"estimated": true` when the price is not the brokerage fill yet; the footer says so.
  Replace it with the fill when it arrives. If no fill will come and the club accepts the
  estimate, also set `"fill_expected": false` and a `price_note`; the page keeps the EST mark but
  stops saying a fill is pending.
- A new symbol needs edits in four places, in the same pull request:
  1. A row in `instruments` in `positions.json`, with `tv_symbol`, e.g. `NASDAQ:MU` (the build
     fails without it).
  2. A row in `data/source/instrument-profiles.json` (no check fails without it, but the pages
     show no profile).
  3. `SYMBOLS` in `worker/index.js` (a test fails until it matches the holdings).
  4. `SYMBOLS` in `web/board.html`, as `['EXCHANGE:SYMBOL', 'SYMBOL']`.
     `test/test_symbol_lists.py` checks both the board and Worker lists against the holdings.

  `tools/snapshot_quotes.py` and `tools/snapshot_history.py` pick it up by themselves.
- Then run `python3 tools/snapshot_quotes.py && python3 tools/snapshot_history.py`, both builds,
  and the tests, and commit.
- To record a trade from the GitHub website with no local tools, follow `docs/HANDOFF.md`,
  "Record a trade from the GitHub website". It maps each field of the "Record a trade" issue to
  the row and converts Eastern Time to UTC.

Each saved history point is valued with the holdings held at that moment, so a trade never moves
earlier points. The "All saved history" return (from our first saved statement, Sept 22, 2026) is
time-weighted: money a trade moves is not gain or loss.
Positions bought in the last 14 days get a NEW badge and the TV's "New positions" panel, with the
stop-loss level and its distance (amber within 5%, red at or below).

### Add a pitch

Who pitched which holding lives in `data/source/pitches.json`, one row per pitch (start with the
"Pitch" issue form). The holding page shows "Pitched by ..." and the trades page lists every pitch
with the holding's return since the club bought it, against the S&P 500 over the same days.

```json
{"id": "MU-1", "symbol": "MU", "pitched_on": null, "thesis": null, "vote": null, "deck_url": null,
 "presenters": [{"name": "Kevin Sykes",
                 "consent": {"given_by": "Kevin Sykes", "date": "2026-12-17", "source": "chat, Dec 17, 2026: ..."}}],
 "trade_ids": ["2026-11-11-buy-MU"], "source": "who told you, when, and what they said"}
```

- Name a member only with that member's own consent (decision D14), recorded in `consent`:
  `given_by` is the member themselves, plus the date and where they said it. Consent passed on by
  another member counts if `source` says who passed it on. Never record anything else about a member:
  no email, student ID, phone number or grade. `build.py` refuses a presenter without consent or
  with any field but `name` and `consent`.
- Leave `pitched_on`, `thesis`, `vote` (`{"result": "passed", "for": 9, "against": 2, "abstain": 1}`),
  `target_price` and `target_date` null until the deck, the meeting notes or the vote record say.
  The pages show "not recorded yet".
- `deck_url` is the deck's file on the club's Canvas course (members only). Do not copy a deck into
  this repository.
- `trade_ids` are rows in `positions.json` `transactions` with the same symbol. The return starts at
  the first linked buy; a holding already on the Sept 22 statement starts at the Sept 22 close.

## Yearly

`data/source/xnys-calendar.json` lists NYSE weekday holidays and early closes from 2026 through
2036 (issue #47). NYSE has announced dates through 2028; later years are worked out from today's
holiday rules by the `exchange_calendars` package. The file has four fields:

- `source`: the package version and calendar, for example `exchange_calendars 4.13.4 XNYS`.
- `range`: the first and last day the file covers, `["YYYY-01-01", "YYYY-12-31"]`.
- `weekday_holidays`: sorted `YYYY-MM-DD` weekdays when the market is closed.
- `early_closes`: `{"YYYY-MM-DD": "HH:MM"}`, the New York closing time on short days.

A new holiday or a one-off closure (for example a national day of mourning) goes into
`weekday_holidays` by hand, through a pull request. To make a new file (a new holiday rule, or
before the range ends), on any computer with Python:

```sh
python -m venv .venv-cal
.venv-cal/bin/python -m pip install exchange_calendars    # Windows: .venv-cal\Scripts\python
.venv-cal/bin/python tools/renew_calendar.py --through 2036
```

`tools/renew_calendar.py` keeps the current file's first day, because the club's history since
Sept 2026 is read against these dates, and refuses to write a file that starts later or ends sooner
than the current one. A date in the current file that the package does not know (a closure added by
hand) is kept and listed. Then check the new years against NYSE's own list (nyse.com, "Holidays &
Trading Hours") and run the tests. With version 4.13.2, `--start 2026-01-01 --through 2027`
reproduces the original 2026-2027 file byte for byte. `.venv-cal` is in `.gitignore`.

When the range runs out, nothing stops and no banner appears: the market clock in `web/core.js`
then treats every weekday as a trading day with a 4 PM close. `seenStatus` reads prices that stop
the way a holiday or an early close stops them as the market having closed: the newest price is the
previous weekday's close, or it is from the same day at or after 12:45 PM. The pages then say
"Market closed" (or "After hours" until 8 PM on an early close) with closing prices. Prices that
stop in the morning, or that are more than a day old, keep their usual warning (the red alarm while
the market is open), and inside the range nothing changes. The Worker keeps fetching on those days
(`shouldFetch` in `worker/index.js` does not check the range), which costs a few wasted requests
and nothing else.

## Headlines

Two snapshot scripts, run by the `pages` workflow on its schedule, feed the headline lists and the TV's news slide.
Each keeps its previous file when its feeds fail, and the pages leave out a file that is missing or whose
last check is more than 3 days old.

- `tools/snapshot_news.py` -> `web/data/news.json`: Yahoo Finance headlines that name a current holding.
- `tools/snapshot_market_news.py` -> `web/data/market-news.json`: market-wide risk headlines (Fed and
  rates, inflation, jobs, Treasury yields, oil, the dollar, recession and credit, geopolitics,
  volatility) from the Federal Reserve's monetary-policy press releases and Yahoo Finance's feeds for
  market symbols. The topics, keywords and feeds are in `data/source/market-topics.json`.

The web view lists both, linked and credited ("Headlines" and "Market-wide news"). Every web page except the
overview also has a headline bar under the notice line (`newsBar` in `web/site.js`) with the market-wide headlines,
each linked and credited, under "Headlines, not advice"; the overview opens with the portfolio's value and lists the
headlines further down. The bar scrolls on wide screens and pauses on hover, keyboard focus or its Pause button; on
phones and with reduced motion it stands still and scrolls sideways under a finger instead. The TV shows them on a
"Market news" slide in its rotation (`?panel=news`): up to five headlines, each with its source and age, under a
"Headlines, not advice" credit. The price tape stays prices only. With no fresh headline the slide is left out
of the rotation. Until open row O5 is decided, the TV shows Federal Reserve items only (Yahoo's RSS terms
ask for a link to each article, which a TV cannot give), so the slide appears for a few days after each Fed
monetary-policy release; `?news=all` previews the Yahoo ones too. Titles
are shown as the feeds give them, with no buy or sell tips (`TIP_TITLE` in `web/core.js` and `exclude` in
the topics file).

## Beta

`build.py` adds each holding's beta against SPY (`holdings[].beta`) and the market-value weighted
portfolio beta (`risk`), from the past year of daily closes in `web/data/history/`. The method is
in `tools/risk.py`. A holding with fewer than 120 daily returns has no beta and shows a dash. The
build warns about any one-day move above 40% that is not in `risk.REVIEWED_MOVES`: check it for a
missed split before trusting the beta.

## Dividends, lots, trade days and projections

`build.py` also writes these blocks. Each one comes from a file in `data/source/` or a saved price,
never from a guess.

| Block | What it is | Where the numbers come from |
|---|---|---|
| `dividends` | Every dividend the club earned since Sept 22: shares held at 9:30 AM ET on the ex-date x the amount per share, `paid` once the pay date has passed, `owed` before. | `data/source/dividends.json`, written by `python3 tools/snapshot_dividends.py` (Yahoo ex-dates and amounts; Nasdaq, then StockAnalysis, pay dates). The Sept 22 statement is the only one on record (D12), so there is no brokerage statement to check against. |
| `calendar_events` | Upcoming earnings dates and declared ex-dividend dates for the symbols held now, in the next 60 days. An earnings date is `confirmed` only when the company announced it; the others are estimates. These are dates only: a dividend counts as earned from `dividends` alone, after its ex-date. Both payloads carry it (public dates). | `data/source/calendar-events.json`, written by `python3 tools/snapshot_calendar.py` (Yahoo Finance quote pages for earnings, Nasdaq's earnings date as the fallback; Nasdaq's dividend calendar for declared ex-dates and amounts). Each event keeps its `source_url`. The scheduled `pages` run fetches it at most once a day. |
| `holdings[].lots` | Each purchase: a statement lot (purchase date not on record) or a recorded buy. A sale takes the same fraction of every lot (the average-cost rule). | `positions.json` (`tools/holdings.py`, `lots`). |
| `moves` | One block per trade day: what was sold and bought, positions before and after, cash before and after when a member reported it. | `positions.json` trades and `cash_reports` (`tools/extras.py`). |
| `watch` | Symbols sold out in the last 90 days, still priced, so a sale shows what the stock did next. | `tools/snapshot_quotes.py` marks them `"watch": true`. |
| `projections` | Dated forecasts that are never edited: the Sept 22 baseline, rebuilt from sources dated Sept 22 or earlier, and the Dec 9 checkpoint. Analyst targets and CAPM (1-year Treasury + beta x Damodaran's implied premium, one series for every record, `tools/erp.py`). | `data/source/projections.json`, written by `tools/snapshot_baseline.py` and `tools/snapshot_projection.py`. |
| `scorecard` | The club's return since Sept 22 against the pace of the baseline's forecasts. | `tools/scorecard.py`, from `history` and `projections`. Full payload only. |
| `daily` | One point per trading day since the statement, valued at the same closing prices as `history` wherever a saved closing snapshot exists. | `tools/daily.py`, from `web/data/history/`. Full payload only. |
| `history[].twr_total` | The time-weighted return with dividends added on their ex-date (`twr` stays price only). | `history` + `dividends`. Full payload only. |

Every fetch in the three `snapshot_*` scripts that fails prints `FETCH FAILED` and makes the script
exit with status 1, so a missing source is never silent. These sources have the same display-licence
question as the prices (open decision O2).

The public payload keeps only what cannot give the share counts back: dividends per share, lot dates
and trade prices, what each trade day did without sizes, and projections without weights. It has no
`daily` and no `scorecard` (`test/test_scorecard.py` and `test/test_public_privacy.py` check this).

## Checks

`npm test` and `python3 -m unittest discover -s test -p 'test_*.py'` run the math (Oct 9 figures to the cent), market clock (holidays, early close,
daylight saving), freshness rules, the public payload's privacy, and the Worker's refresh
logic against a fake feed and fake storage.

`python3 tools/screens.py` takes a screenshot of every page and every TV panel into `screens-out/`
(git-ignored): the TV pages (`tv.html`, one picture per panel, and `board.html`) at 1920x1080 only,
and the web pages at 1440x900 and 390x844, light and dark, with and without `?amounts=hide`. It
prints each page, its size and any console errors. It also measures the top bar of every web page
(at 1440 and 390, and at 1180 and 1280 without a picture): all 10 page links fully visible or folded
into the Menu button, no sideways scrolling, and the line under the bar starting with "Saved prices,
not a live feed", even before the data loads. At 390 it opens and closes the Menu. It needs Chromium or Chrome (on the PATH, or
`--chromium PATH`); run `python3 build.py` first. Options: `--only tv|web`, `--page index`,
`--out DIR`. The `checks` job runs it on every pull request: on the run's Summary page, the table
lists each page, and **Artifacts > screenshots** downloads the pictures. A page that logs a console
error or fails a layout check fails the checks; a picture that cannot be taken is only a warning.

`python3 tools/ui_audit.py` hovers every tooltip target on every page in `docs/addresses.md` (at
1440x900 with the mouse, at 390x844 with taps, `tv.html` panels and `board.html` at 1920x1080), plus a
5x5 grid of points over each chart and treemap. It flags broken tooltips: off-screen or clipped,
empty, NaN/undefined/`$-` text, text drawn over other text, the same tooltip on different targets,
no tooltip on a phone tap, font under 11px, contrast under 4.5:1, a tooltip that stays after the
pointer leaves, and numbers that disagree with the label next to the target. It writes
`report.json`, `report.md` and a cropped picture per hover to `~/snapshots/golisano-ui-audit/`
(`--out`). Options: `--base URL` (a site you already serve), `--page allocation`, `--size 390`. It
is a triage tool, not part of the `checks` job. `test/test_ui_audit.py` covers its flag rules.

`python3 tools/page_check.py` opens every page (and every TV panel) in the three data modes (full,
`?amounts=hide`, and percent-only `?data=data/portfolio.public.json`) and lists script errors and any
"NaN", "undefined" or "Infinity" a reader would see. `test/test_page_check.py` uses it with changed
copies of the payload (a trade day with no trade rows, a field left out) to check that a missing
figure prints as a dash and never blanks a section. Same browser needs as `tools/screens.py`.

## TV setup

The school's screens run **Yodeck**. Add each page as a Web Page media item (Media > Web Pages >
Add, paste the address), then show it on a screen or put it in a playlist or layout. Leave Yodeck's
"Refresh Web Page" off or set it to hours: the page refreshes its own prices every minute and
reloads itself every 6 hours. The site sends no frame-blocking headers. `/screens.html` lists every
template with its address and a copy button.

Any other device: open `https://<host>/tv.html` full screen in kiosk mode on the cafe TV's device.
Options: `?amounts=hide` (percent only), `?panel=NAME` (pin one panel; `docs/addresses.md` lists every name,
and h3 exists only when the holdings need a third page), `?safe=3` (percent of the screen kept clear on every
side for TVs that crop the edges; `?safe=0` fills the screen), `?calibrate=1` (coloured frames 1% to 8% in
from each edge, to measure how much a TV crops), `?chart=months` (the rotating chart slide
shows the month-by-month bars instead of the all-saved-history line, which is the default;
`?chart=line` is accepted and changes nothing), `?rotate=40` (seconds per panel), `?news=off` (no news
slide) and `?news=all` (the news slide adds Yahoo headlines, to preview open row O5; see "Headlines"). The month
bars are the last panel in the default rotation. The page reloads itself every 6 hours and survives network drops by
keeping the last prices with an age warning.

The web view's Club vs S&P 500 chart opens on "All saved history" (the line chart). Its buttons switch
to "This week" (when there is one) and "By month" (the bars). The address can pick the view:
`?chart=all` (the default; the old `?chart=since` still works), `?chart=week`, or `?chart=month`
(also `?chart=months`).
