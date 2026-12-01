# SFE recap slide (`sfe.html`)

The Wednesday **Speaking from Experience** (SFE) talk starts at about 9 AM ET. The speaker's
PowerPoint deck shows one slide with the club's update for that week. That slide is a web page:
`sfe.html` on this site (on GitHub Pages: `https://<owner>.github.io/golisano-club-display/sfe.html`).

The page picks the right week by itself. Nobody has to change it before a talk. The only regular
job is to add each new quarter to the calendar file (below), once a quarter.

## What the slide shows

- **Header:** the SFE date the recap is for, and the window in plain words, for example
  "Since last SFE: Jan 5 close to Jan 12 close". In a week with no SFE it also says why, for
  example "Next SFE: Wed, Jan 6 (holiday break until then)".
- **Club vs S&P 500 since the last SFE**, in large type, and how far ahead or behind the club is.
  - Club: the time-weighted return (`history[].twr`), so money moved by a trade is not gain or loss.
  - S&P 500: the SPY price at the same two saved snapshots. Dividends are not counted.
- **Since Sept 22** (the club's start) and **quarter to date** (from the close before the quarter's
  first day of classes).
- **Trades since the last SFE:** the recorded trades only (date, buy or sell, symbol, shares, price).
  Nothing is invented. An estimated price is marked.
- **Top 3 and bottom 3 stock moves** over the window (share price, split-adjusted daily closes from
  `web/data/history/`). SPY is left out. A stock bought inside the window is measured from its buy
  price and marked "BOUGHT <date>".
- **Portfolio beta** (from the build's `risk` block, past year of daily prices) with one line on
  what it means.
- A small chart of the club against the S&P 500 over the window.
- "Saved prices, not a live feed" (or the feed's delay notice), the same wording as the other pages.
- A small amber note "SFE calendar ends <date> — update data/source/sfe-calendar.json" only when the
  calendar ends within 45 days.

## How the week is chosen

`build.py` runs `tools/sfe.py` every time prices are saved (every 15 minutes in market hours) and
writes the result to the payload's `sfe` block. "Today" is the build time in New York.

1. **SFE dates.** Every Wednesday during classes is an SFE, except:
   - a Wednesday in the first 7 days of classes (date earlier than first day of classes + 7 days);
   - the last Wednesday on or before the last day of classes (finals week);
   - a Wednesday in a break or on a closed day.

   Then the `remove` list takes dates out and the `add` list puts dates in.
2. **Target SFE:** the first SFE on or after today. On the SFE Wednesday itself, the slide shows
   that day's talk all day.
3. **Previous SFE:** the SFE before the target (it can be in the quarter before).
4. **Window start:** the close of the last NYSE trading day before the previous SFE. If the previous
   SFE is before the club's first saved prices (Sept 22, 2026), the window starts there.
5. **Window end:** the close of the last NYSE trading day before the target SFE. Until that close
   has happened, the end is the latest saved prices, marked "so far".
6. Saved prices can have two snapshots on one day (the later one counts) and days with no saved
   prices (the latest earlier snapshot is used). The slide always prints the dates actually used.

The 2026-27 dates the rule gives (checked by `test/test_sfe.py`):

| Quarter | SFE dates |
|---|---|
| Fall 2026 | Sept 16, 23, 30; Oct 7, 14, 21, 28; Nov 4 |
| Winter 2026-27 | Dec 16; Jan 6, 13, 20, 27; Feb 3, 10 |
| Spring 2027 | Mar 17, 24, 31; Apr 7, 14, 21, 28; May 5 |
| Summer 2027 | Jun 9, 16, 23, 30; Jul 7, 14, 21, 28 |

## Update the calendar (once a quarter)

The file is `data/source/sfe-calendar.json`. The build prints a warning when fewer than 4 future
SFE dates are left or when the last quarter ends within 45 days. The build never fails because of
this calendar: a failing build would also stop the price updates.

1. Open the school's academic calendar: https://golisanoinstitute.org/academic-calendar.
2. In GitHub, open `data/source/sfe-calendar.json` and click the pencil (Edit).
3. At the end of the `quarters` list, add the new quarter. Copy the shape of the quarter above it:

   ```json
   {
    "name": "Fall 2027",
    "classes_start": "2027-09-08",
    "classes_end": "2027-11-16",
    "breaks": [{"start": "2027-11-17", "end": "2027-12-01", "label": "quarter break"}],
    "closed_days": [{"date": "2027-11-25", "label": "Thanksgiving"}],
    "notes": []
   }
   ```

   These dates are only an example. Use the dates from the school's calendar. Write every date
   as YYYY-MM-DD. Put a comma between this quarter and the one before it.
4. Put each break in `breaks` and each day the school is closed in `closed_days`. A holiday with
   classes in session needs no entry (you can write it in `notes`).
5. If the club cancels or moves a talk, add the date to `remove`, and add a new date to `add`:
   `{"date": "2027-10-13", "reason": "moved for the career fair (decided by <who>, <date>)"}`.
6. Click "Commit changes...", choose "Create a new branch for this commit and start a pull request",
   then open the pull request. The `checks` job builds and tests it. A second
   member reviews it, then merge it.
   The tests pin their dates to a frozen copy (`test/fixtures/sfe-calendar-2026-27.json`), so a new
   quarter or an override does not break them. Do not edit that copy. The live file is checked only
   for a JSON mistake and for a quarter with no SFE date: that check fails the pull request, but it
   never stops the scheduled price updates.
7. After the merge, open `sfe.html` and check the date in the top right corner.

To check dates on your own computer: `python3 tools/sfe.py` prints the SFE dates of every quarter.
`python3 build.py --now 2027-01-12T23:00:00Z` builds the payload as if it were that time (for
checking the slide; run `python3 build.py` again afterwards).

## Put the slide in a PowerPoint deck (once)

### What the research found (checked 2026-12-01)

- **Microsoft's own "Web Viewer" add-in no longer works.** Microsoft retired it on December 2,
  2024 and removed it from the add-in store, on Windows, Mac and the web. Existing presentations
  still open, but the web page in the slide stops working. Sources: Microsoft 365 Message Center
  notice MC921112, read through the mirror https://mc.merill.net/message/MC921112 (I could not open
  Microsoft's own Message Center page), and the Microsoft Q&A threads
  https://learn.microsoft.com/en-us/answers/questions/5393677/new-version-of-the-web-viewer-add-in
  and https://learn.microsoft.com/en-us/answers/questions/5390831/please-continue-to-support-the-web-viewer-add-in
  (moderators there say there is no Microsoft replacement).
- **"Web Viewer 2.0" is a different add-in from another company (1990Quebec).** It is in the
  Microsoft add-in store. It needs a paid subscription after a free trial (the vendor says all plans
  have a 60-day refund). You paste an `https://` address and click Load. The add-in saves the
  address and zoom in the presentation. The vendor says that people who open the shared deck do not
  need to install the add-in, and it says to test every page in Slide Show before presenting.
  Sources: https://1990quebec.com/web-viewer-office/about and
  https://1990quebec.com/blog/how-to-replace-the-retired-powerpoint-web-viewer-addin.
- **HTTPS:** Microsoft says an add-in that runs in Office on the web must use HTTPS
  (https://learn.microsoft.com/en-us/office/dev/add-ins/concepts/requirements-for-running-office-add-ins).
  Web Viewer 2.0 takes only `https://` addresses. GitHub Pages serves this site over HTTPS.
- **Which PowerPoint:** Microsoft says content add-ins run in PowerPoint on Windows, Mac, iPad and in
  a browser (https://learn.microsoft.com/en-us/office/dev/add-ins/powerpoint/powerpoint-add-ins). The
  minimum versions are Office 2016 on Windows (with Microsoft Edge installed) and PowerPoint 15.24 on
  Mac (requirements page above).
- **Slide Show and refresh:** Microsoft's add-in documentation says that in PowerPoint on the web,
  Slide Show starts a new session of the add-in, so the page loads again when the show starts
  (PowerPoint add-ins page above). This page also checks every minute for a new build and reloads
  itself when there is one, and it reloads every 6 hours.
- **Framing:** the site sends no `X-Frame-Options` or `Content-Security-Policy` header (checked with
  `curl -I` on 2026-12-01), so an add-in can show it in a frame. GitHub Pages sends
  `cache-control: max-age=600`, so a fresh deploy can take up to 10 minutes to reach a viewer.

**What I could not verify:** the price of Web Viewer 2.0; whether people who only view the deck
need a licence; whether it reloads the page every time the slide appears on Windows and Mac
desktop; whether it works in Slide Show on every platform (the vendor shows it on Mac); and whether
the school's managed Office lets members install store add-ins (an administrator can block them).
The vendor pages are the vendor's own claims.

### Steps with Web Viewer 2.0 (if the club or the speaker has it)

1. In the deck, add a blank slide where the club update goes.
2. Home > Add-ins, search "Web Viewer 2.0", and click Add. Accept the prompts.
3. In the add-in, click the `www` button, paste the address of `sfe.html` (open
   `screens.html` on the site and click "Copy address" on the SFE card), and click Load.
4. Drag the add-in to fill the whole slide. The page keeps 16:9 and scales to any size.
5. Start Slide Show and check that the slide shows the coming Wednesday's date.
6. Save the deck. From now on the slide picks the right week by itself.

### Fallback (always have one)

Microsoft's add-in is gone and the replacement is a paid product from another company, so keep
a plan that does not depend on it:

1. **A link on the slide.** Put the address of `sfe.html` on the slide as a hyperlink. In Slide
   Show, click it to open the page in the browser, then press F11 for full screen.
2. **A screenshot slide.** Before the talk (after the Tuesday close), open `sfe.html` in a
   browser, press F11, and take a screenshot (Windows: Win+Shift+S; Mac: Cmd+Shift+4). Paste it
   on the slide. A screenshot does not update by itself.

## Files

| File | What it does |
|---|---|
| `data/source/sfe-calendar.json` | The academic calendar and the SFE overrides (edit once a quarter). |
| `tools/sfe.py` | The SFE rule and the recap numbers. `python3 tools/sfe.py` prints the dates. |
| `build.py` | Puts the `sfe` block in `web/data/portfolio.json` (and the public payload, without share counts). |
| `web/sfe.html` | The 16:9 slide. `?data=data/portfolio.public.json` shows the public payload. |
| `test/test_sfe.py` | The rule, the window on different days, gaps, trades and movers (against the frozen fixture). |
