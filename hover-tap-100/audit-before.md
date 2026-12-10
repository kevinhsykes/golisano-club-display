# UI audit: tooltips and hover targets

Site: `http://127.0.0.1:44423/` · run 2026-12-10T07:54:49-0500 · 2525 hovers · 68 flags

Flag kinds: **bad-text** (high): tooltip text has NaN, undefined, null, Infinity, [object, $-, -- or a dangling % or $; **label-mismatch** (high): a number in the label next to the target is not in the tooltip; **offscreen** (high): tooltip is partly or fully outside the screen; **clipped** (high): tooltip is cut by a container with overflow hidden, auto or scroll; **text-overlap** (high): two pieces of tooltip text are drawn on top of each other; **empty** (high): tooltip shows with no text; **console-error** (high): the page logged a console error during the hover; **no-tap-tooltip** (high): phone: a tap shows no tooltip where the mouse shows one on desktop; **stale** (medium): the same tooltip text shows for different targets; **sticky** (medium): tooltip stays after the pointer leaves; **low-contrast** (medium): tooltip text contrast under 4.5:1; **small-font** (medium): tooltip text under 11px; **covers-cursor** (low): tooltip sits under the pointer; **hides-target** (low): tooltip covers most of a small target; **phone-title-only** (low): phone: the information is only in a title attribute, which phones never show; **unreachable** (low): another element covers the whole target, so it cannot be hovered

## Per page

| Page | Size | Hovers | Tooltips seen | Flags | Kinds |
|---|---|---:|---:|---:|---|
| `index.html` | 1440x900 | 56 | 38 | 1 | stale 1 |
| `index.html` | 390x844 | 39 | 39 | 5 | phone-title-only 4, stale 1 |
| `tv.html?panel=overview` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=moves` | 1920x1080 | 27 | 2 | 0 | - |
| `tv.html?panel=new` | 1920x1080 | 50 | 0 | 0 | - |
| `tv.html?panel=chart` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=months` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=score` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=outlook` | 1920x1080 | 25 | 0 | 0 | - |
| `holding.html?s=META` | 1440x900 | 36 | 26 | 0 | - |
| `holding.html?s=META` | 390x844 | 37 | 22 | 5 | no-tap-tooltip 5 |
| `moves.html` | 1440x900 | 25 | 0 | 0 | - |
| `moves.html` | 390x844 | 1 | 1 | 0 | - |
| `trades.html` | 1440x900 | 33 | 28 | 0 | - |
| `trades.html` | 390x844 | 34 | 29 | 0 | - |
| `performance.html` | 1440x900 | 156 | 122 | 1 | stale 1 |
| `performance.html` | 390x844 | 157 | 123 | 6 | no-tap-tooltip 5, stale 1 |
| `allocation.html` | 1440x900 | 105 | 100 | 1 | hides-target 1 |
| `allocation.html` | 390x844 | 106 | 106 | 0 | - |
| `risk.html` | 1440x900 | 563 | 515 | 4 | stale 4 |
| `risk.html` | 390x844 | 564 | 524 | 14 | stale 7, no-tap-tooltip 6, phone-title-only 1 |
| `outlook.html` | 1440x900 | 88 | 63 | 0 | - |
| `outlook.html` | 390x844 | 89 | 64 | 16 | phone-title-only 16 |
| `dividends.html` | 1440x900 | 74 | 63 | 8 | label-mismatch 7, unreachable 1 |
| `dividends.html` | 390x844 | 75 | 70 | 7 | label-mismatch 7 |
| `calendar.html` | 1440x900 | 15 | 15 | 0 | - |
| `calendar.html` | 390x844 | 16 | 16 | 0 | - |
| `report.html` | 1440x900 | 26 | 26 | 0 | - |
| `report.html` | 390x844 | 27 | 27 | 0 | - |
| `methods.html` | 390x844 | 1 | 1 | 0 | - |

## Worst 10

1. **label-mismatch** (high) `dividends.html` 1440x900 #6 `#cal > div.cal > div.d:nth-of-type(12) > a.ev:nth-of-type(2)`: label 54.12$ not in tooltip (1.64$) (label: UPS $54.12)  
   picture: `~/snapshots/gua100-before/dividends-1440/6.png`
2. **no-tap-tooltip** (high) `holding.html?s=META` 390x844 #28 `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > div.card`: desktop #27 shows: Mon, Sep 28, 2026 $715.62 META $593.88 our average cost then  
   picture: `~/snapshots/gua100-before/holding-s-META-390/28.png`
3. **no-tap-tooltip** (high) `performance.html` 390x844 #118 `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card`: desktop #117 shows: Mon, Sep 28, 2026 +0.05 pts LIN −0.00 pts BRK.B −0.03 pts UPS −0.07 pts AMD −0.2  
   picture: `~/snapshots/gua100-before/performance-390/118.png`
4. **no-tap-tooltip** (high) `risk.html` 390x844 #445 `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)`: desktop #444 shows: Fri, Oct 23, 2026 15.2% a year Club 9.8% a year S&P 500  
   picture: `~/snapshots/gua100-before/risk-390/445.png`
5. **stale** (medium) `performance.html` 1440x900 #3 `#sum3 > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term`: same text as #2 (main.wrap > div.ph:nth-of-type(3) > div > p > span.term:nth-of-type(2), label 'time-weighted return'): Time-weighted return Growth of the portfolio with the effect of money moved in o  
   picture: `~/snapshots/gua100-before/performance-1440/3.png`
6. **stale** (medium) `risk.html` 1440x900 #5 `#wi-note > span.term`: same text as #1 (#kpis > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term, label 'BETA, HOLDINGS'): Beta How much a stock has tended to move when the S&P 500 moves 1%. Beta 1.5 mea  
   picture: `~/snapshots/gua100-before/risk-1440/5.png`
7. **stale** (medium) `index.html` 1440x900 #9 `#kpis > div:nth-of-type(2) > div.lab:nth-of-type(1) > span.term`: same text as #8 (#perf-legend > span:nth-of-type(1) > span.term, label 'time-weighted'): Time-weighted return Growth of the portfolio with the effect of money moved in o  
   picture: `~/snapshots/gua100-before/index-1440/9.png`
8. **hides-target** (low) `allocation.html` 1440x900 #54 `#tmap`: covers 50% of the target  
   picture: `~/snapshots/gua100-before/allocation-1440/54.png`
9. **phone-title-only** (low) `index.html` 390x844 #4 `#c-bench > button.chip:nth-of-type(1)`: title text: SPY; with dividends when "Dividends" is on  
   picture: `~/snapshots/gua100-before/index-390/4.png`
10. **phone-title-only** (low) `risk.html` 390x844 #5 `#wi`: title text: −6.8% −$6,659  
   picture: `~/snapshots/gua100-before/risk-390/5.png`

## Flags by page and kind

### index.html

**stale** (medium): 2

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 9 | 1440x900 | `#kpis > div:nth-of-type(2) > div.lab:nth-of-type(1) > span.term` | same text as #8 (#perf-legend > span:nth-of-type(1) > span.term, label 'time-weighted'): Time-weighted return Growth of the portfolio with the effect of money moved in o | `~/snapshots/gua100-before/index-1440/9.png` |
| 10 | 390x844 | `#kpis > div:nth-of-type(2) > div.lab:nth-of-type(1) > span.term` | same text as #9 (#perf-legend > span:nth-of-type(1) > span.term, label 'time-weighted'): Time-weighted return Growth of the portfolio with the effect of money moved in o | `~/snapshots/gua100-before/index-390/10.png` |

**phone-title-only** (low): 4

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 4 | 390x844 | `#c-bench > button.chip:nth-of-type(1)` | title text: SPY; with dividends when "Dividends" is on | `~/snapshots/gua100-before/index-390/4.png` |
| 5 | 390x844 | `#c-bench > button.chip:nth-of-type(2)` | title text: QQQ, price only | `~/snapshots/gua100-before/index-390/5.png` |
| 6 | 390x844 | `#c-bench > button.chip:nth-of-type(3)` | title text: IWM small companies, price only | `~/snapshots/gua100-before/index-390/6.png` |
| 7 | 390x844 | `#c-bench > button.chip:nth-of-type(4)` | title text: RSP, price only | `~/snapshots/gua100-before/index-390/7.png` |

### holding.html?s=META

**no-tap-tooltip** (high): 5

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 28 | 390x844 | `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > ` | desktop #27 shows: Mon, Sep 28, 2026 $715.62 META $593.88 our average cost then | `~/snapshots/gua100-before/holding-s-META-390/28.png` |
| 29 | 390x844 | `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > ` | desktop #28 shows: Fri, Oct 16, 2026 $709.33 META $593.88 our average cost then | `~/snapshots/gua100-before/holding-s-META-390/29.png` |
| 30 | 390x844 | `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > ` | desktop #29 shows: Wed, Nov 4, 2026 $630.00 META $593.88 our average cost then | `~/snapshots/gua100-before/holding-s-META-390/30.png` |
| 31 | 390x844 | `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > ` | desktop #30 shows: Mon, Nov 23, 2026 $597.60 META $593.88 our average cost then | `~/snapshots/gua100-before/holding-s-META-390/31.png` |
| 32 | 390x844 | `#page > div.w21:nth-of-type(3) > div.stack > section:nth-of-type(1) > ` | desktop #31 shows: Wed, Dec 9, 2026 $651.17 META $593.88 our average cost then | `~/snapshots/gua100-before/holding-s-META-390/32.png` |

### performance.html

**no-tap-tooltip** (high): 5

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 118 | 390x844 | `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card` | desktop #117 shows: Mon, Sep 28, 2026 +0.05 pts LIN −0.00 pts BRK.B −0.03 pts UPS −0.07 pts AMD −0.2 | `~/snapshots/gua100-before/performance-390/118.png` |
| 119 | 390x844 | `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card` | desktop #118 shows: Mon, Oct 19, 2026 +0.17 pts LIN +0.13 pts BRK.B +0.07 pts UPS −0.51 pts SPY −0.7 | `~/snapshots/gua100-before/performance-390/119.png` |
| 120 | 390x844 | `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card` | desktop #119 shows: Fri, Nov 6, 2026 +0.39 pts UPS +0.31 pts BRK.B +0.21 pts LIN −1.36 pts DOCN −1.5 | `~/snapshots/gua100-before/performance-390/120.png` |
| 121 | 390x844 | `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card` | desktop #120 shows: Fri, Nov 27, 2026 +0.57 pts UPS +0.35 pts BRK.B +0.28 pts LIN −1.34 pts DOCN −1. | `~/snapshots/gua100-before/performance-390/121.png` |
| 122 | 390x844 | `main.wrap > div.w2:nth-of-type(6) > section:nth-of-type(1) > div.card` | desktop #121 shows: Wed, Dec 9, 2026 +0.61 pts UPS +0.31 pts BRK.B +0.23 pts LIN −1.24 pts DOCN −1.6 | `~/snapshots/gua100-before/performance-390/122.png` |

**stale** (medium): 2

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 3 | 1440x900 | `#sum3 > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term` | same text as #2 (main.wrap > div.ph:nth-of-type(3) > div > p > span.term:nth-of-type(2), label 'time-weighted return'): Time-weighted return Growth of the portfolio with the effect | `~/snapshots/gua100-before/performance-1440/3.png` |
| 4 | 390x844 | `#sum3 > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term` | same text as #3 (main.wrap > div.ph:nth-of-type(3) > div > p > span.term:nth-of-type(2), label 'time-weighted return'): Time-weighted return Growth of the portfolio with the effect | `~/snapshots/gua100-before/performance-390/4.png` |

### allocation.html

**hides-target** (low): 1

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 54 | 1440x900 | `#tmap` | covers 50% of the target | `~/snapshots/gua100-before/allocation-1440/54.png` |

### risk.html

**no-tap-tooltip** (high): 6

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 445 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | desktop #444 shows: Fri, Oct 23, 2026 15.2% a year Club 9.8% a year S&P 500 | `~/snapshots/gua100-before/risk-390/445.png` |
| 446 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | desktop #445 shows: Thu, Nov 5, 2026 26.3% a year Club 20.1% a year S&P 500 | `~/snapshots/gua100-before/risk-390/446.png` |
| 447 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | desktop #446 shows: Wed, Nov 18, 2026 29.9% a year Club 22.9% a year S&P 500 | `~/snapshots/gua100-before/risk-390/447.png` |
| 448 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | desktop #447 shows: Tue, Dec 1, 2026 42.5% a year Club 32.2% a year S&P 500 | `~/snapshots/gua100-before/risk-390/448.png` |
| 449 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | desktop #448 shows: Wed, Dec 9, 2026 36.8% a year Club 26.5% a year S&P 500 | `~/snapshots/gua100-before/risk-390/449.png` |
| 466 | 390x844 | `#scat` | desktop #465 shows: UPS · beta 0.71 +18.7% price change since Sept 22 −4.5% market part (beta × S&P  | `~/snapshots/gua100-before/risk-390/466.png` |

**stale** (medium): 11

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 5 | 1440x900 | `#wi-note > span.term` | same text as #1 (#kpis > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term, label 'BETA, HOLDINGS'): Beta How much a stock has tended to move when the S&P 500 moves 1%. Beta  | `~/snapshots/gua100-before/risk-1440/5.png` |
| 24 | 1440x900 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(1) > div.` | same text as #3 (#kpis > div:nth-of-type(4) > div.lab:nth-of-type(1) > span.term, label 'WORST DRAWDOWN'): Drawdown How far the portfolio is below its highest point so far. The max | `~/snapshots/gua100-before/risk-1440/24.png` |
| 26 | 1440x900 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2) > div.` | same text as #2 (#kpis > div:nth-of-type(3) > div.lab:nth-of-type(1) > span.term, label 'VOLATILITY'): Volatility How much returns swing from day to day, scaled to a year (standard | `~/snapshots/gua100-before/risk-1440/26.png` |
| 63 | 1440x900 | `main.wrap > section.g2:nth-of-type(4) > div.card:nth-of-type(1) > div.` | same text as #1 (#kpis > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term, label 'BETA, HOLDINGS'): Beta How much a stock has tended to move when the S&P 500 moves 1%. Beta  | `~/snapshots/gua100-before/risk-1440/63.png` |
| 6 | 390x844 | `#wi-note > span.term` | same text as #2 (#kpis > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term, label 'BETA, HOLDINGS'): Beta How much a stock has tended to move when the S&P 500 moves 1%. Beta  | `~/snapshots/gua100-before/risk-390/6.png` |
| 25 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(1) > div.` | same text as #4 (#kpis > div:nth-of-type(4) > div.lab:nth-of-type(1) > span.term, label 'WORST DRAWDOWN'): Drawdown How far the portfolio is below its highest point so far. The max | `~/snapshots/gua100-before/risk-390/25.png` |
| 27 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2) > div.` | same text as #3 (#kpis > div:nth-of-type(3) > div.lab:nth-of-type(1) > span.term, label 'VOLATILITY'): Volatility How much returns swing from day to day, scaled to a year (standard | `~/snapshots/gua100-before/risk-390/27.png` |
| 64 | 390x844 | `main.wrap > section.g2:nth-of-type(4) > div.card:nth-of-type(1) > div.` | same text as #2 (#kpis > div:nth-of-type(1) > div.lab:nth-of-type(1) > span.term, label 'BETA, HOLDINGS'): Beta How much a stock has tended to move when the S&P 500 moves 1%. Beta  | `~/snapshots/gua100-before/risk-390/64.png` |
| 415 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(1)` | same text as #4 (#kpis > div:nth-of-type(4) > div.lab:nth-of-type(1) > span.term, label 'WORST DRAWDOWN'): Drawdown How far the portfolio is below its highest point so far. The max | `~/snapshots/gua100-before/risk-390/415.png` |
| 416 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(1)` | same text as #4 (#kpis > div:nth-of-type(4) > div.lab:nth-of-type(1) > span.term, label 'WORST DRAWDOWN'): Drawdown How far the portfolio is below its highest point so far. The max | `~/snapshots/gua100-before/risk-390/416.png` |
| 441 | 390x844 | `main.wrap > section.g2:nth-of-type(2) > div.card:nth-of-type(2)` | same text as #3 (#kpis > div:nth-of-type(3) > div.lab:nth-of-type(1) > span.term, label 'VOLATILITY'): Volatility How much returns swing from day to day, scaled to a year (standard | `~/snapshots/gua100-before/risk-390/441.png` |

**phone-title-only** (low): 1

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 5 | 390x844 | `#wi` | title text: −6.8% −$6,659 | `~/snapshots/gua100-before/risk-390/5.png` |

### outlook.html

**phone-title-only** (low): 16

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 8 | 390x844 | `#odots > svg > circle.an:nth-of-type(1)` | title text: MU: analysts 102.9% (28 ratings) | `~/snapshots/gua100-before/outlook-390/8.png` |
| 9 | 390x844 | `#odots > svg > circle.an:nth-of-type(2)` | title text: NVDA: analysts 71.1% (45 ratings) | `~/snapshots/gua100-before/outlook-390/9.png` |
| 10 | 390x844 | `#odots > svg > circle.an:nth-of-type(3)` | title text: AMD: analysts 52.9% (32 ratings) | `~/snapshots/gua100-before/outlook-390/10.png` |
| 11 | 390x844 | `#odots > svg > circle.an:nth-of-type(4)` | title text: SOFI: analysts 51.2% (16 ratings) | `~/snapshots/gua100-before/outlook-390/11.png` |
| 12 | 390x844 | `#odots > svg > circle.an:nth-of-type(5)` | title text: MKSI: analysts 45.6% (8 ratings) | `~/snapshots/gua100-before/outlook-390/12.png` |
| 13 | 390x844 | `#odots > svg > circle.an:nth-of-type(6)` | title text: CEG: analysts 42.7% (14 ratings) | `~/snapshots/gua100-before/outlook-390/13.png` |
| 14 | 390x844 | `#odots > svg > circle.an:nth-of-type(7)` | title text: CAT: analysts 41.5% (15 ratings) | `~/snapshots/gua100-before/outlook-390/14.png` |
| 15 | 390x844 | `#odots > svg > circle.an:nth-of-type(8)` | title text: GOOGL: analysts 40.3% (35 ratings) | `~/snapshots/gua100-before/outlook-390/15.png` |
| 16 | 390x844 | `#odots > svg > circle.an:nth-of-type(9)` | title text: NFLX: analysts 39.6% (36 ratings) | `~/snapshots/gua100-before/outlook-390/16.png` |
| 17 | 390x844 | `#odots > svg > circle.an:nth-of-type(10)` | title text: MSFT: analysts 38.2% (39 ratings) | `~/snapshots/gua100-before/outlook-390/17.png` |
| 18 | 390x844 | `#odots > svg > circle.an:nth-of-type(11)` | title text: META: analysts 30.6% (43 ratings) | `~/snapshots/gua100-before/outlook-390/18.png` |
| 19 | 390x844 | `#odots > svg > circle.an:nth-of-type(12)` | title text: AMZN: analysts 26.2% (45 ratings) | `~/snapshots/gua100-before/outlook-390/19.png` |
| | | | and 4 more (report.json) | |

### dividends.html

**label-mismatch** (high): 14

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 6 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(12) > a.ev:nth-of-type(2)` | label 54.12$ not in tooltip (1.64$) (label: UPS $54.12) | `~/snapshots/gua100-before/dividends-1440/6.png` |
| 7 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(13) > a.ev` | label 3.42$ not in tooltip (0.427$) (label: CEG $3.42) | `~/snapshots/gua100-before/dividends-1440/7.png` |
| 9 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(16) > a.ev:nth-of-type(2)` | label 1.50$ not in tooltip (0.250$) (label: MKSI $1.50) | `~/snapshots/gua100-before/dividends-1440/9.png` |
| 10 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(19) > a.ev` | label 4.90$ not in tooltip (0.980$) (label: MSFT $4.90) | `~/snapshots/gua100-before/dividends-1440/10.png` |
| 11 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(23) > a.ev:nth-of-type(1)` | label 1.54$ not in tooltip (0.220$) (label: GOOGL $1.54) | `~/snapshots/gua100-before/dividends-1440/11.png` |
| 13 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(26) > a.ev` | label 6.40$ not in tooltip (1.60$) (label: LIN $6.40) | `~/snapshots/gua100-before/dividends-1440/13.png` |
| 14 | 1440x900 | `#cal > div.cal > div.d:nth-of-type(32) > a.ev` | label 3.00$ not in tooltip (0.250$) (label: NVDA $3.00) | `~/snapshots/gua100-before/dividends-1440/14.png` |
| 7 | 390x844 | `#cal > div.cal > div.d:nth-of-type(12) > a.ev:nth-of-type(2)` | label 54.12$ not in tooltip (1.64$) (label: UPS $54.12) | `~/snapshots/gua100-before/dividends-390/7.png` |
| 8 | 390x844 | `#cal > div.cal > div.d:nth-of-type(13) > a.ev` | label 3.42$ not in tooltip (0.427$) (label: CEG $3.42) | `~/snapshots/gua100-before/dividends-390/8.png` |
| 10 | 390x844 | `#cal > div.cal > div.d:nth-of-type(16) > a.ev:nth-of-type(2)` | label 1.50$ not in tooltip (0.250$) (label: MKSI $1.50) | `~/snapshots/gua100-before/dividends-390/10.png` |
| 11 | 390x844 | `#cal > div.cal > div.d:nth-of-type(19) > a.ev` | label 4.90$ not in tooltip (0.980$) (label: MSFT $4.90) | `~/snapshots/gua100-before/dividends-390/11.png` |
| 12 | 390x844 | `#cal > div.cal > div.d:nth-of-type(23) > a.ev:nth-of-type(1)` | label 1.54$ not in tooltip (0.220$) (label: GOOGL $1.54) | `~/snapshots/gua100-before/dividends-390/12.png` |
| | | | and 2 more (report.json) | |

**unreachable** (low): 1

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 2 | 1440x900 | `main.wrap > div.ph:nth-of-type(3) > div > p > span.term:nth-of-type(2)` | no point of the target reaches it; covered by main.wrap > div.ph:nth-of-type(3) > div > p | `~/snapshots/gua100-before/dividends-1440/2.png` |

