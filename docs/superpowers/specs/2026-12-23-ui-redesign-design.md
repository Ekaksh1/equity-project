# EquityFlow redesign: simpler pages, dark grey Ledger look

Date: 2026-12-23. Status: approved by the owner on 2026-12-23.
Mockups: `.superpowers/brainstorm/82-1798011489/content/` (`ledger-black-grey.html` for the
chosen colours, `new-structure.html` for Today and Stocks, `perf-settings.html` for
Performance and Settings). That folder is not in git.

## Why

The app works, but its look is generic (purple gradient, glass cards, a row of blue pill
buttons) and its pages are organised around how the code runs (Pipeline, step buttons)
rather than what the owner does. It is a personal, single-user app (no accounts, hosting or
marketing). The owner opens it in the evening after the daily 16:15 run to see what
changed, look at breakouts and the watchlist, and now and then check the track record or
backtest. The redesign should make that routine quick and the app feel calm and well made.

## Goals

- Every page restyled in the chosen look: the "Ledger" style on dark grey.
- Fewer pages, each built around one job: four pages instead of six.
- The evening check fits on the first screen: what changed, today's breakouts, the watchlist.
- A stock's verdict is readable in seconds: one sentence, then failing checks first.
- Running the analysis is one button with a clear status, not four step buttons.

## Non-goals

- No new analysis: scores, breakout rule, backtest and track record logic stay as they are.
- No news, analyst ratings, shareholding, alerts, live refresh, heat maps, query builder or
  peer comparison. Research of Screener.in, Tickertape, Trendlyne, Finviz, TradingView,
  Stockopedia, Zerodha Kite, Simply Wall St and Groww found these add clutter or need data
  the app does not have (Trendlyne is the most-cited example of clutter).
- No phone layout work beyond not breaking: it is used on a PC. Pages must still be usable
  at about 800 px wide (the side column drops below the main one).
- No light theme, and no theme switch.

## Anti-goals (a failure even if it works)

- Meaning shown by colour alone: pass/fail always has a ✓/✗ and words; gains and losses
  have a sign (+/−).
- Made-up or placeholder data anywhere in the real app.
- Losing anything the app can do today. Every current feature stays reachable, even if it
  moves under Settings > Advanced.
- A busy screen: colour is reserved for gains, losses and what needs attention.

## Approaches considered

1. Restyle only: new colours and fonts, same six pages. Quickest; the dashboard would not
   match the chosen mockup.
2. Restyle everything and rebuild only the dashboard. Matches the mockup on one page.
3. Redesign every page for easier use, informed by research of popular stock sites.
   **Chosen by the owner**, with "easier use and not complexity" as the guiding rule.

## Look

Colours (dark grey Ledger):

| Role | Value |
|---|---|
| Page background | `#2A2A2C` |
| Side column, panels | `#323235` |
| Selected row, raised | `#38383C` |
| Body text | `#DEDEE0` |
| Headings | `#F4F4F5` |
| Secondary text | `#A3A3A8` |
| Rules and dividers | `#3E3E42` |
| Accent (red): active menu item, header double rule, table header rule, primary button, cutoff mark | `#E8798B` |
| Gain / pass | `#6CC79A` |
| Loss / fail | `#E8798B` |

- Type: Newsreader (serif) for page and section headings, the app name and the one-line
  verdicts; Public Sans for everything else; tabular figures for all numbers. Both fonts are
  served from the app itself, so pages look right offline: `static/fonts/` holds
  `Newsreader.ttf`, `Newsreader-Italic.ttf`, `PublicSans.ttf` and `PublicSans-Italic.ttf`,
  variable fonts (any weight; Newsreader also has optical sizes) from github.com/google/fonts,
  about 1.1 MB in all. Both are under the SIL Open Font License, which each file carries in
  its name table.
- Structure: a header with the app name and the four menu items (active one underlined in
  red) above a double red rule. Ruled tables (a red rule under the header row, grey rules
  between rows), not boxed cards. Panels only where a side column is needed.
- Buttons: one filled red primary button per screen at most; others are outlined.
- Quasar dark mode on, so NiceGUI's built-in tables, menus, dialogs and inputs match.
- Charts (ECharts): same background, grey grid, the colours above. Price, average and volume
  colours must be re-checked for contrast on `#2A2A2C`
  (the dataviz skill's `validate_palette.js --mode dark --surface #2A2A2C`).

## Pages

The menu has four items: Today, Stocks, Performance, Settings. Old addresses keep working
and go to the new page: `/dashboard` and `/classic` to `/`; `/results` to `/stocks`
(keeping `?sector=` and `?stock=`); `/track` to `/performance`; `/backtest` to
`/performance?tab=backtest`; `/symbols` and `/pipeline` to `/settings`.

### Today (`/`), replaces Dashboard

```
EquityFlow                              Today  Stocks  Performance  Settings
═══════════════════════════════════════════════════════════════════════════
Last run today at 16:15, Nifty 50, 50 stocks. Next run tomorrow 16:15. [Run now]
───────────────────────────────────────────────────────────────────────────
Since the last run                           | Watching
1 new breakout. Infosys rose from 72.5 ...   | Asian Paints   ₹2,511.00
Breakouts today (table)                      | note in italics   −0.8%
Biggest score changes (table, with why)      | Breakouts so far
                                             | (track record summary)
```

- Run line: last run (time, list, stock count, and "cut off" or "failed" if so), next daily
  run or "Daily run is off", and one Run now button (full analysis). While a run is going,
  the line shows progress ("Scoring 32 of 50") and the button is disabled. A finished or
  failed run says so on the line. If the daily run is going in its own process (a `runs` row
  still marked running while the run lock is held), the line says "Daily run in progress since
  16:15" with no step count, and Run now is disabled; no new stored data is needed. The run
  lock already stops two runs at once *(builder's call)*.
- Since the last run: the existing "What changed" content, rewritten as one summary sentence
  followed by short tables. "Breakouts today" lists every stock with a current breakout from
  the latest results (so it works after a single run), marked "New" when the comparison with
  the previous run says it is new *(builder's call)*. Then breakouts that ended,
  biggest score changes with the signals that changed, stocks added or removed, and stocks
  that could not be fetched (folded). Watched stocks first, as now. Each stock name opens it
  on the Stocks page.
- Watching: each watched stock with price, day's change, F-Score and the note. A watched
  stock no longer on the list says so.
- Breakouts so far: the track record headline for the 20-day horizon, or "0 measured yet".
- Empty states: no stock list chosen → "Pick a stock list to start" with a button to
  Settings; list chosen but no run yet → "No results yet" with Run now; only one run →
  "Run again tomorrow to see what changed".
- Gone from this page: Quick Actions, Recent Analysis, the three summary charts (F-Score
  spread, sectors, signal pass rates). The charts move to Stocks (see below).

### Stocks (`/stocks`), replaces Results

- Quick filters as chips above the table, each with its count: All, Breakouts, F-Score 70+,
  Watching. Plus a search box and the sector filter as a dropdown. One chip is active at a
  time; search and sector combine with it. A folded "More filters" keeps today's minimum
  F-Score slider and the breakouts-only and watched-only switches, which combine freely with
  everything else, so no filter the app has today is lost *(builder's call)*.
- Table, six columns: Stock (name, with symbol in secondary text), F-Score (bar with the
  cutoff-30 mark, then the number; see the wording below for stocks without one), Price, Day
  (change since the previous close, coloured with sign), Breakout (date or blank), ★ (watched). Sortable.
  Paginated as now.
- Clicking a row opens the stock in a side panel on the right (not a pop-up); the table
  stays in view and the row is highlighted. `/stocks?stock=INFY.NS` opens it directly.
- Side panel, top to bottom: name and price; one-line verdict in the serif; price chart (the
  existing one, restyled, a little shorter); a compact two-column block of the figures the
  table no longer shows: sector, industry, market cap (cr), P/E, dividend yield, beta, support
  and resistance *(builder's call, so nothing the app shows today is lost)*; "Failing" checks, each a ✗, the check name and
  its figures; "Passing (n)" checks with ✓, the first two shown and "Show all" for the rest;
  "Not known (n)", folded, for checks Yahoo gave no figures for;
  the breakout as a sentence if there is one; Watch button and note.
- Verdict wording (owner's call to adjust later): F-Score 70+ "Strong finances", 30 to 69
  "Mixed finances", under 30 "Weak finances", then ": n of 9 checks pass." and "Breakout on
  22 Dec." or "No breakout."; when some checks are not known, "n of 9 checks pass, m not
  known."; banks, insurers and lenders "Bank, insurer or lender: F-Score not used."; not
  scored "Not scored: <reason>". In the table, those rows say "Not scored (bank, insurer or
  lender)" or "Not scored".
- The three summary charts from today's dashboard go under the table in a folded
  "Charts" section, closed by default. Clicking a sector bar still filters the table.
- Download (CSV or Excel) moves here from the Symbols page, as a small button by the filters.
  It exports all columns, as the Symbols page download does today.

### Performance (`/performance`), replaces Track record and Backtest

- Two tabs: Track record (default) and Backtest; `?tab=backtest` opens the second.
- Track record tab: the current page's content, restyled. Headline sentence first for each
  horizon (5, 20, 60 days), then the signals table.
- Backtest tab: controls in one row (stocks, hold, "Run on 2016-2022"; the kept-aside
  2023-onwards run as a text button with its existing confirm step), then the latest report:
  verdict as a serif heading, one sentence of explanation, four figures (trades, average
  after costs, Nifty 50 same days, Nifty 50 buy-and-hold a year), the by-year chart (green
  above zero, red below), the caveats, and "All n trades" folded. The kept-aside report, if
  any, shows above the development one, as now.

### Settings (`/settings`), replaces Symbols and Pipeline

One page of rows; each row has a label, its current state and at most one or two buttons.

- Stock list: the index dropdown with "Use this list", the current list's count and
  download date, and "Download again".
- Daily run: on or off with its schedule and next run, and Turn on / Turn off.
- Yahoo data check: last result (✓ or the problems) and Check now.
- Run history: recent runs (time, kind, how it ended), as now.
- Advanced, folded and closed by default: run one step on its own (the four step buttons),
  upload your own CSV, create a sample CSV, and Clear all results (with its existing confirm
  step).

## New data needed

- Day's change: save Yahoo's `previousClose` for each stock when company info is fetched
  (new workbook column, e.g. `previous_close`), and show
  `current_price / previous_close − 1`. Blank until the next run fills it, and blank when
  Yahoo gave no `currentPrice` (the app then stores the previous close as the price, which
  would show a false 0.0%).

## Constraints

- NiceGUI 3.16 and the current libraries; no new Python packages. Font files are added to
  the repo and served with NiceGUI's static files.
- Behaviour and saved data stay as they are, apart from the new column. The 166 tests keep
  passing; page tests are added or updated where page code moves.
- Long jobs keep the guard added today: a job that finishes after its page closed must not
  touch the page.

## Left to the builder

- How to split `src/ui.py` (about 1,050 lines) into one module per page, and the shared
  look (CSS, colours, header) into one place.
- Exact spacing, sizes and chart styling within the look above.
- Whether the side panel on Stocks is a NiceGUI splitter, a drawer or a two-column layout,
  as long as the table stays visible and it works at about 800 px.
- Wording of empty states and messages, following the app's plain style.
