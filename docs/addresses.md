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
| `SITE/holding.html?s=SYMBOL` | One holding: price with our trades and the average cost, lots, who pitched it, targets, beta, dividends, headlines | Members, from the portfolio page |
| `SITE/moves.html?d=YYYY-MM-DD` | The memo for one trade day; the TV's QR code opens it. Without `?d`, the latest trade day | Anyone who scans the TV, and members |
| `SITE/trades.html` | Every trade since the Sept 22 statement, with realized results and cost-basis steps; `#pitches` lists who pitched each holding and how it has done against the S&P 500 | Members |
| `SITE/performance.html` | What moved the return: contribution by holding, benchmarks, month by month, switch checks | Members |
| `SITE/day.html?d=YYYY-MM-DD` | One trading day since Sept 22, picked from a month grid of every day (club and S&P 500 per day, compounded by week and month): the club against the S&P 500, and what each holding added or took away (bars that add up to the club's price return, the figure Performance ranks, with dividends apart, and a table). Without `?d`, the newest day (today so far while the market is open) | Members |
| `SITE/allocation.html` | Where the money is: treemap, concentration, sector coverage against the S&P 500, SPY look-through | Members |
| `SITE/risk.html` | Beta, drawdown, volatility, correlation, market-vs-stock split, what-if | Members |
| `SITE/outlook.html` | Analyst targets and CAPM, the Sept 22 scorecard, range of outcomes | Members |
| `SITE/dividends.html` | Every dividend from public records, calendar, income by month and by holding | Members |
| `SITE/calendar.html` | Earnings, ex-dividend and pay dates, trade days, market holidays; .ics download | Members |
| `SITE/report.html?m=YYYY-MM` | Printable monthly report (`?m=` any month since Sept 2026) | Members, advisers |
| `SITE/methods.html` | How every number is made, and the glossary | Anyone checking a number |
| `SITE/feed.xml` | Atom feed of trade days (symbols and trade prices only; relative links) | Feed readers |
| `SITE/og/` | Share-card images for each page, no portfolio numbers (`tools/og_images.py`) | Link previews |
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
| `?panel=overview` | Portfolio value, today, return since Sept 22 with dividends, gain, dividends earned, beta, and what $100 became against the S&P 500 |
| `?panel=cal` | Screen check: coloured frames 1% to 8% in from each edge, to measure from a photo how much a TV crops. It is not in the normal rotation: it shows only at this address or with `?calibrate=1`. To check a screen, open this address on it (a laptop on the TV's HDMI, or briefly in Yodeck); the Institute TV keeps the main address |
| `?panel=next` | Next up: the soonest earnings date, ex-dividend date or dividend payday of a holding in a big card (earnings first on the same day), then the next 60 days of them, with sources |
| `?panel=moves` | The latest trade day: one sentence, what was sold and bought, the money flow, average cost before and after, realized results, and a QR code to the memo page |
| `?panel=new` | Positions bought in the last 14 days, with any adopted stop-loss. With none, the latest new positions, labelled with their age |
| `?panel=trades` | Every trade with what the stock did since, and each switch: what we bought against what we sold |
| `?panel=h1` | Holdings, largest first (first page) |
| `?panel=h2` | Holdings (second page) |
| `?panel=heat` | Today across the portfolio: a heatmap sized by weight, with leaders and laggards |
| `?panel=days` | The club's 10 best and 10 worst trading days since Sept 22, with today always shown and ranked. The ranking changes each pass: club return, points against the S&P 500, then dollars (skipped with `?amounts=hide`). Add `&rank=ret`, `gap` or `usd` to pin one |
| `?panel=movers` | Today's biggest moves (the same slide as `?panel=heat`) |
| `?panel=hundred` | What $100 became: the club against the S&P 500 (the same full panel as `?panel=overview`, an older address) |
| `?panel=chart` | All saved history: club against the S&P 500, with trade markers |
| `?panel=months` | Club against the S&P 500, month by month |
| `?panel=score` | Are we beating the forecasts: actual since Sept 22 against the pace of analysts' targets and CAPM recorded from Sept 22 sources |
| `?panel=outlook` | Analysts' targets and CAPM by holding, with rating counts (Dec 9 record) |
| `?panel=news` | Market news: up to five recent headlines, each with its source and age. Federal Reserve releases only until open row O5 is decided. In the rotation only while there is a fresh headline |

Other options: `?amounts=hide` (percentages only), `?news=off` (no news slide), `?news=all` (the news slide adds Yahoo headlines; preview only while open row O5 is decided), `?rotate=40` (each panel 18 to 30 seconds by default; 40 doubles them), `?safe=3` (percent of the screen kept clear on every side, because many TVs crop the edges; 3 is the default, `?safe=0` fills the screen), `?calibrate=1` (coloured frames 1% to 8% in from each edge: photograph the TV, and the smallest number fully visible on every side is the `?safe=` value that screen needs).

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
