# Every live address

Everything that points at this site, in one place. When the repository moves to the club
organization (decision O1) and is renamed (D11), the site address changes and **GitHub does not
redirect the old one**: every row below that names `kevinhsykes.github.io` must change on the same
day. When you add a page, a TV panel or a screen, add a row in the same pull request
(`test/test_decisions.py` checks the pages and panels). When something stops being used, move its
row to "No longer used" with the date and why.

Site today: `https://kevinhsykes.github.io/golisano-club-display/`, written `SITE/` below.

## Web pages

| Address | What it is | Who uses it |
|---|---|---|
| `SITE/index.html` | Portfolio page for phones and laptops: value with cash, day change, gain, beta, charts, holdings | Club members, through the Canvas link |
| `SITE/tv.html` | The cafe TV: rotating panels at 1920x1080 | Yodeck screens |
| `SITE/trades.html` | Every trade since the Sept 22 statement, with realized results and cost-basis steps | Members |
| `SITE/holding.html?s=NVDA` | One holding: price with our trades, lots, targets, beta, dividends, headlines (`?s=` any symbol) | Members (from the holdings table) |
| `SITE/performance.html` | What moved the return: contribution by holding, benchmarks, month by month, switch checks | Members |
| `SITE/allocation.html` | Where the money is: treemap, concentration, sector coverage against the S&P 500, SPY look-through | Members |
| `SITE/risk.html` | Beta, drawdown, volatility, correlation, market-vs-stock split, what-if | Members |
| `SITE/outlook.html` | Analyst targets and CAPM, scorecard (from Sept 22), range of outcomes | Members |
| `SITE/dividends.html` | Every dividend, calendar, income by month and by holding | Members |
| `SITE/calendar.html` | Earnings, ex-dividend and pay dates, trade days, market holidays; .ics download | Members |
| `SITE/report.html?m=2026-11` | Printable monthly report (`?m=` any month since Sept 2026) | Members, advisers |
| `SITE/methods.html` | How every number is made, and the glossary | Anyone checking a number |
| `SITE/feed.xml` | Atom feed of trade days (prices and symbols only) | Feed readers |
| `SITE/og/` | Share-card images for each page (`tools/og_images.py`) | Link previews |
| `SITE/screens.html` | Every TV address with a copy button, for whoever sets up Yodeck | Institute signage staff |
| `SITE/board.html` | Prices-only board (TradingView widgets, no portfolio math) | Fallback public screen while the feed is open (O2) |
| `SITE/api/quotes` | The saved quotes as JSON (static file) | The pages |
| `SITE/data/portfolio.json` | The full payload with dollar amounts | The pages |
| `SITE/data/portfolio.public.json` | The percent-only payload | `?data=data/portfolio.public.json` |

## TV panels

Add `?panel=NAME` to `SITE/tv.html` to pin one panel. Without it the TV rotates through the
panels that have data.

| Panel | Shows |
|---|---|
| `?panel=new` | Positions bought in the last 14 days, with any adopted stop-loss |
| `?panel=trades` | Recent trades |
| `?panel=h1` | Holdings, largest first (first page) |
| `?panel=h2` | Holdings (second page) |
| `?panel=movers` | Today's biggest moves |
| `?panel=hundred` | What $100 became: the club against the S&P 500 |
| `?panel=chart` | All saved history: club against the S&P 500, with trade markers |
| `?panel=months` | Club against the S&P 500, month by month |

Other options: `?amounts=hide` (percentages only), `?rotate=40` (seconds per panel).

## Screens and links outside GitHub

| Where | Address it uses | Who can change it |
|---|---|---|
| Yodeck Web Page item(s) for the cafe TV | `SITE/tv.html` (item names and count: UNKNOWN; record them) | Institute signage staff |
| Canvas course page | `SITE/index.html` (template: `canvas/portfolio-page.html`) | The course instructor |

## GitHub

| Address | What it is |
|---|---|
| `https://github.com/kevinhsykes/golisano-club-display` | The repository (moves to the club organization, O1) |
| `.../actions/workflows/pages.yml` | Deploys and refreshes prices; "Run workflow" retries a failed run |
| `.../issues/44` | Map of the moonshot work in progress and how to help (D1, D2) |
| `.../pull/34` and branches `spike/*` | Design spikes: never merged, distilled into small PRs (D2) |

## No longer used

| Address | Until | Why |
|---|---|---|
| (none yet) | | |
