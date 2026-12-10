# UI audit: tooltips and hover targets

Site: `http://127.0.0.1:39521/` · run 2026-12-10T08:32:02-0500 · 2529 hovers · 1 flags

Flag kinds: **bad-text** (high): tooltip text has NaN, undefined, null, Infinity, [object, $-, -- or a dangling % or $; **label-mismatch** (high): a number in the label next to the target is not in the tooltip; **offscreen** (high): tooltip is partly or fully outside the screen; **clipped** (high): tooltip is cut by a container with overflow hidden, auto or scroll; **text-overlap** (high): two pieces of tooltip text are drawn on top of each other; **empty** (high): tooltip shows with no text; **console-error** (high): the page logged a console error during the hover; **no-tap-tooltip** (high): phone: a tap shows no tooltip where the mouse shows one on desktop; **stale** (medium): the same tooltip text shows for different targets; **sticky** (medium): tooltip stays after the pointer leaves; **low-contrast** (medium): tooltip text contrast under 4.5:1; **small-font** (medium): tooltip text under 11px; **covers-cursor** (low): tooltip sits under the pointer; **hides-target** (low): tooltip covers most of a small target; **phone-title-only** (low): phone: the information is only in a title attribute, which phones never show; **unreachable** (low): another element covers the whole target, so it cannot be hovered

## Per page

| Page | Size | Hovers | Tooltips seen | Flags | Kinds |
|---|---|---:|---:|---:|---|
| `index.html` | 1440x900 | 56 | 38 | 0 | - |
| `index.html` | 390x844 | 39 | 39 | 0 | - |
| `tv.html?panel=overview` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=moves` | 1920x1080 | 27 | 2 | 0 | - |
| `tv.html?panel=new` | 1920x1080 | 50 | 0 | 0 | - |
| `tv.html?panel=chart` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=months` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=score` | 1920x1080 | 25 | 0 | 0 | - |
| `tv.html?panel=outlook` | 1920x1080 | 25 | 0 | 0 | - |
| `holding.html?s=META` | 1440x900 | 36 | 26 | 0 | - |
| `holding.html?s=META` | 390x844 | 37 | 22 | 0 | - |
| `moves.html` | 1440x900 | 25 | 0 | 0 | - |
| `moves.html` | 390x844 | 1 | 1 | 0 | - |
| `trades.html` | 1440x900 | 33 | 28 | 0 | - |
| `trades.html` | 390x844 | 34 | 29 | 0 | - |
| `performance.html` | 1440x900 | 156 | 122 | 0 | - |
| `performance.html` | 390x844 | 157 | 123 | 0 | - |
| `allocation.html` | 1440x900 | 105 | 100 | 1 | hides-target 1 |
| `allocation.html` | 390x844 | 106 | 106 | 0 | - |
| `risk.html` | 1440x900 | 563 | 515 | 0 | - |
| `risk.html` | 390x844 | 564 | 524 | 0 | - |
| `outlook.html` | 1440x900 | 90 | 90 | 0 | - |
| `outlook.html` | 390x844 | 91 | 91 | 0 | - |
| `dividends.html` | 1440x900 | 74 | 64 | 0 | - |
| `dividends.html` | 390x844 | 75 | 70 | 0 | - |
| `calendar.html` | 1440x900 | 15 | 15 | 0 | - |
| `calendar.html` | 390x844 | 16 | 16 | 0 | - |
| `report.html` | 1440x900 | 26 | 26 | 0 | - |
| `report.html` | 390x844 | 27 | 27 | 0 | - |
| `methods.html` | 390x844 | 1 | 1 | 0 | - |

## Worst 10

1. **hides-target** (low) `allocation.html` 1440x900 #54 `#tmap`: covers 50% of the target  
   picture: `~/snapshots/gua100-final/allocation-1440/54.png`

## Flags by page and kind

### allocation.html

**hides-target** (low): 1

| # | Size | Target | Detail | Picture |
|---:|---|---|---|---|
| 54 | 1440x900 | `#tmap` | covers 50% of the target | `~/snapshots/gua100-final/allocation-1440/54.png` |

