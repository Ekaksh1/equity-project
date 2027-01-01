# TODO

Researched 2026-12-21 against the installed versions (yfinance 1.7.0, NiceGUI 3.16.0,
pandas 3.0.5, Python 3.13), live Yahoo data and outside sources (listed at the end).

- **Evidence tags:** `[reproduced]` seen by running the code, `[code]` read in the source,
  `[research]` from an outside source, `[idea]` a judgement call.
- **Size:** S = one small change, M = several files, L = a project of its own.
- **Order:** follow the roadmap below. The P0-P4 sections hold the details of each task.

## Roadmap: make it worth using every day

For one person on their own PC, so no accounts, hosting or marketing pages.

Goal: the app opens on a short list of what changed today and why each stock is on it.

**Do first**
- [x] P1.1 Git remote: public on GitHub, both branches pushed.

**Stage 1: pleasant to use**
- [x] P1.3 Run in the background with progress, so the app no longer freezes.
- [x] P3.1 and P3.3 Results page with breakouts, search, filters and sorting.
- [x] P3.2 and P3.5 Click a stock to see its nine signals, key figures and price chart.
- [x] P3.11 Fix the button icons.

**Before stage 2**
- [x] P0.6 Clear old breakout and swing results.
- [x] P0.7 Accept valid symbols such as `M&M`.
- [x] P0.8 Use only completed trading days, or the daily run can compare part-day volume.

**Stage 2: worth opening every day**
- [x] P1.4 Save every run. Done for history; moving working storage off Excel is still open.
- [x] P1.2, P1.5 and P1.6 Retries, weekly reuse of financials, and batched price downloads.
- [x] P3.12 Built-in stock lists.
- [x] P1.9 Automatic run after the market closes.
- [x] P3.13 "What changed" home page.

**Stage 3: something to trust**
- [x] P3.14 Watchlist with notes.
- [x] P2.5 Track record of each breakout against the Nifty 50.
- [x] P2.4 Honest backtest of the breakout rule.
- [x] UI redesign: four simpler pages (Today, Stocks, Performance, Settings) in a dark grey theme.

## P0: Wrong results or broken features

- [x] **P0.1 Fix CSV upload** (2026-12-21): uses the NiceGUI 3 `event.file` API and
  requires `nicegui>=3.0`. Tested with a real browser upload.

- [x] **P0.2 Restore the two efficiency points in the F-Score** (2026-12-21): accepts `Total Revenue` or
  `Operating Revenue`, using the same row for both years, and logs a warning when neither exists.

- [x] **P0.3 Stop saving failed downloads as good data** (2026-12-21): failed symbols are not saved, are retried on
  the next run, and are listed with reasons in the UI and log. Old blank rows are fetched again.

- [x] **P0.4 Separate "could not score" from "scored badly"** (2026-12-21): each signal is pass, fail or
  unknown, and the score uses known signals only. Fewer than 7 known gives no score. Reported zero debt
  in both years passes; a missing debt row falls back to debt plus leases, then to unknown.

- [x] **P0.5 Do not score banks, insurers and lenders with this formula** (2026-12-21): excluded by industry, because
  exchanges and asset managers report normal statements. Breakouts are still scanned for them, on price alone.

- [x] **P0.6 Clear old breakout and swing results** (2026-12-21): both scans always write their result, even
  an empty one. The scan date is left to the `runs` table in P1.4.

- [x] **P0.7 Accept every valid NSE symbol, and non-NSE ones** (2026-12-22): `&` is allowed, so
  `M&M` and `J&KBANK` work. Write US stocks as `AAPL.US`; Yahoo is asked for `AAPL`. The default
  suffix is the `DEFAULT_SYMBOL_SUFFIX` setting, and uploads list the symbols they skip. Checked live.
  Note: `F1_MCAP_THRESHOLD` is now in rupees for every stock (P3.6).

- [x] **P0.8 Use only completed trading days** (2026-12-22): today's bar is dropped until the day is
  final (16:00 in India, 16:30 in New York), and saved prices expire at that time. Checked live during
  NSE hours. Yahoo sometimes skips a day for one stock (Bajaj Auto had no 21 Dec bar).

## P1: Dependable data and runs

- [x] **P1.1 Add a git remote and push** (2026-12-23): public repository
  https://github.com/Ekaksh1/equity-project, with `master` and `development` pushed and tracking
  `origin`. The history was checked first: no keys, tokens or passwords, and `data/` was never
  committed. Push after each commit to keep the copy current.

- [x] **P1.2 Retry downloads properly** (2026-12-22): yfinance retries dropped connections (2 tries).
  When Yahoo limits requests, the app waits 10, 30 and 90 s, then stops the whole run with a clear
  message instead of failing every stock. The run is saved as failed in the history.

- [x] **P1.3 Run the pipeline without freezing the UI** (2026-12-21): `src/runner.py` runs it in a background
  thread with per-symbol progress. A lock file in `data/` allows one run at a time across CLI and UI,
  and the workbook is swapped in whole, so pages never read a half-written file.

- [x] **P1.4 Move working storage to SQLite (L)** `[code]`
  - Done 2026-12-22: every run, from the dashboard or command line, is saved to `data/history.db`
    with its settings, result, failures and a copy of each stock's results and swing levels. The
    workbook is imported once as the first run. The Pipeline page lists past runs.
    - [x] Add a `runs` table (start time, settings, status, failures) and link results to it.
    - [x] Keep one row per symbol per run.
    - [x] Give swings a unique key.
    - [x] Add columns for the F-Score status and the nine signals.
    - [x] Create the schema on first use and store a schema version.
    - [x] Import the existing workbook once.
    - [x] Switch the pipeline and UI to read and write SQLite instead of the workbook (2026-12-24:
      `src/store.py`, tables `current_stocks` and `current_swings`; the workbook is copied in once
      and kept as `processed_data.imported.xlsx`).
    - [x] Keep Excel for downloads only (Settings → Advanced: Excel or CSV).
    - [x] Delete the empty, unused `data/equity.db` left by the old version of `database.py`.

- [x] **P1.5 Refresh financial statements** (2026-12-22): saved on disk and reused for 7 days
  (`STATEMENTS_MAX_AGE_DAYS`). Incomplete statements are not saved.

- [x] **P1.6 Download prices in batches** (2026-12-22): both scans download missing prices with
  `yf.download`, 100 stocks per request, before scanning. Measured on 50 Nifty stocks: a full run took
  74 s with nothing saved and 35 s the next time (company info fetched again, statements and prices
  reused). Company info is now the slowest part, about 0.5 s per stock; no threads added yet.

- [x] **P1.7 Alert when Yahoo changes its data** (2026-12-23): `src/data_check.py` checks TCS,
  Maruti and HDFC Bank for every info field, price column and statement row the app reads, and
  that statements have two years. The daily run does it weekly; the Pipeline page shows the result
  and has "Check now"; `run.py --mode check-data` exits 1 on problems.

- [x] **P1.9 Run automatically after the market closes** (2026-12-23): `src/autorun.py` and
  `run.py --mode scheduled`, turned on from the Pipeline page or `--install-schedule`. Windows Task
  Scheduler starts it on weekdays at 16:15 IST, hourly until 22:15, and after sign-in, catching up
  when the PC was off. It runs only if no full analysis has finished since the latest NSE session
  closed. That session is read from Yahoo (a day counts if any of five big symbols traded), so
  holidays need no list. The run lock stops it from overlapping a dashboard run. Not done:
  telling you when a scheduled run fails, apart from the Pipeline page and the log.

- [x] **P1.8 Validate settings (S)** `[code]`
  - Done 2026-12-23: number settings from the environment (`F1_MCAP_THRESHOLD`,
    `STATEMENTS_MAX_AGE_DAYS`, `INFO_MAX_AGE_HOURS`) are range-checked. A bad value no longer
    crashes at start: the default is used, a warning is logged and Settings lists it.
  - Done 2026-12-24: the F-Score cutoff, market-cap cutoff, both moving-average windows and the
    swing window are saved scan settings (`src/settings.py`, `data/settings.json`), range-checked,
    read fresh by every run. Set them under Settings → Advanced or with `run.py` options, which
    apply to one run unless `--save-settings` is given. Chart labels, the "4 or more" wording,
    "What changed", the score-bar mark and the backtest's default rule follow them. The swing
    sheet is now `Swings` (older `Swings_<n>` sheets still read). Run history records them.

## P2: Does the strategy work?

- [x] **P2.1 Match the published F-Score definition (M)** `[research]`
  - The original adds nine equal points for a 0-9 score [1]. This project weights groups 50/30/20,
    so an efficiency point is worth 10 and a profitability point 12.5.
  - Do: show the standard 0-9 score first and keep the weighted one as an option. Check the
    denominators (opening versus closing assets) against Piotroski's 2000 paper before changing them.
  - Done 2026-12-24: pages show the 0-9 count; ROA and turnover use start-of-year assets, the debt
    ratio average assets. The weighted score stays in the workbook as `Weighted F-Score`. On the 41
    saved statements the spread is 1:1, 3:2, 4:5, 5:10, 6:9, 7:8, 8:5. NESTLEIND has no usable checks:
    Yahoo gives no Net Income or revenue row for its latest year.

- [x] **P2.2 Add a value filter (M)** `[research]`
  - The Indian results are mostly for value stocks: a 2015 study found high-scoring value stocks beat
    the whole value group by about 18.4% a year [3], and a 2025 thesis linked each point to about 3.7%
    higher one-year return [4]. These come from abstracts; read the full papers first.
  - This project has no value measure, and its 50e9 cutoff removes small companies, where the thesis
    found the effect was stronger.
  - Do: add price-to-book. Convert currencies first: INFY reports in USD but trades in INR `[reproduced]`.
  - Done 2026-12-24: Yahoo's `priceToBook` is saved per stock; it is already in the trading currency
    (INFY: 1,085 / 240.59 = 4.51), so no conversion is needed. "Value" is the cheapest fifth of the
    list by P/B. On the Nifty 50 that is 10 stocks, P/B 0.68-1.89; ONGC and NTPC also score 7+.
    Reading the two papers in full is still to do.

- [x] **P2.3 Review the cutoffs (S)** `[code]`
  - A cutoff of 30 is about 3 points out of 9, while a 2009 Indian study defined strong as 7-9.
    Re-check the cutoff after P0.2, P0.4 and P2.1, because all three change the scores.
  - Done 2026-12-24: Strong is 7-9, Mixed 4-6, Weak 0-3; the breakout scan takes 4 or more.

- [x] **P2.7 Add a separate score for banks and lenders (L)** `[idea]`
  Done 2026-12-26 for banks: "Bank health" 0-5 (`src/bank_health.py`, run step 5), from the quarterly
  results on NSE. All 26 Nifty 500 banks give every figure. The 35 other lenders (Bajaj Finance and
  the like) file no bad loans or capital there, so they stay unscored; they need another source.
  In September 2026 every bank passed the falling-bad-loans and capital checks, so those two are
  warnings for worse times rather than ways to tell banks apart. Cutoffs are not backtested.
  - They have no quality check today. Candidates: return on assets, capital ratio and bad loans, but
    Yahoo does not provide the last two, so this needs another data source.

- [x] **P2.4 Backtest the breakout rule honestly** (2026-12-23): `src/backtest.py`, the
  Backtest page and `run.py --mode backtest`. The scan and the backtest share one rule
  (`pipeline.breakout_flags`), checked against the old code on 19,460 stock-days with no
  difference. Must-haves:
    - [x] Buy at the next day's open; sell at the close `hold` sessions later.
    - [x] 0.10% cost each way.
    - [x] Nifty 50 over the same days for every trade, and buy-and-hold for the period.
    - [x] 2023 onwards kept aside behind a confirm step; earlier uses are counted in the report.
    - [x] Every run logged; the report counts distinct variations.
    - [ ] Delisted companies: not included (today's index members only). The report says so.
    - [ ] F-Score filter: left out; Yahoo has 4-5 years of statements and no publication dates.
  - First result, Nifty 100, 2016-2022, 20-session hold: 957 trades, +1.61% a trade after costs
    against +0.81% for the Nifty 50 over the same days. Grouped by month (trades overlap in
    time) the gap is t = 1.82 over 83 months, so it may be luck. A 5-session hold gave +0.01%.
  - Later: a fairer stock list (past index members), and comparing variations side by side.

- [x] **P2.5 Track live signals** (2026-12-23): `src/track.py` and the Track record page. Each
  breakout is saved in a `signals` table at the first run that found it, bought at the first open
  after that, and measured 5, 20 and 60 sessions later against the Nifty 50 (Yahoo skips some index
  days, so the previous close fills in). Updated after every finished run. Also fixed: breakouts
  were dated by the time the scan ran, not by the price bar. Not done: costs, and breakouts on
  days the PC was off (the scan only checks the latest bar).

- [ ] **P2.6 Check data rights and rules before sharing (S)** `[research]`
  - yfinance's own notes say the Yahoo API is for personal use. SEBI requires registration to act as a
    research analyst unless an exemption applies [7].
  - Personal use needs no work here. Before publishing picks or hosting this for others, check the
    current rules or get professional advice.

## P3: UI

- [x] **P3.1 Show what the pipeline finds** (2026-12-21): `/results` shows price, breakout date, nearest
  support and resistance, P/E and market cap, for all stocks instead of the first 50.
- [x] **P3.2 Explain each score** (2026-12-21): click a stock for its nine signals with the figures behind them.
- [x] **P3.3 Search, filter and sort** (2026-12-21): symbol or name, sector, breakouts only and minimum
  score. Downloads contain the filtered stocks.
- [x] **P3.4 Show failures and data age** (2026-12-23): failed symbols and the last update time
  are shown, and Today's "Could not fetch" list has a "Try these again" button that starts a run.
  Saved data is reused, so mostly the failed stocks are downloaded. The old `/dashboard` and its
  `except: pass` are gone with the redesign.
- [x] **P3.5 Price chart** (2026-12-21): price, SMA20, SMA50, EMA20 (hidden until clicked), volume, swing
  points, support and resistance.
- [x] **P3.6 Currency and number display (S)** (2026-12-24): signs come from each stock's saved
  currency, the market-cap cutoff is in rupees with other currencies converted at Yahoo's rate, and
  number columns were already coerced when results load.
- [x] **P3.7 Live log and step status (M, after P1.3)** (2026-12-24): during a run started in the
  app, Today lists the four steps as waiting, running, done, failed or not run, with each step's
  time and result, and a Log section with the run's last 15 lines (warnings and errors in colour),
  refreshed every second. The list stays for 30 minutes after the run. The daily run is a
  separate program, so Today still shows only that it is running.
- [x] **P3.8 Dashboard summaries** (2026-12-22): graphs of the F-Score spread, stocks by sector (click a
  sector to open its stocks) and how often each signal passes. Still to do: a current breakouts list,
  and removing the cards these repeat.
- [x] **P3.9 Visual clean-up** (2026-12-23): done as part of the UI redesign below: one button
  style, a dark grey theme, aligned digits, the active page underlined, and pages that stack on
  narrow windows.
- [x] **UI redesign** (2026-12-23): four pages instead of six, after looking at how Zerodha Kite,
  Screener, Tickertape, TradingView, Simply Wall St, Stockopedia and Finviz lay theirs out. Today
  (what changed, breakouts, top F-Scores, watchlist), Stocks (one table, quick filters, a side
  panel with a one-line verdict and failing checks first), Performance (track record and
  backtest tabs) and Settings (Advanced holds the rarer tools). Fonts are kept in the app; old
  addresses redirect. Design: `docs/superpowers/specs/2026-12-23-ui-redesign-design.md`.
- [x] **P3.11 Fix button icons** (2026-12-21): the font rule now applies to `body` only.
- [x] **P3.12 Built-in stock lists** (2026-12-22): the Symbols page and `--list` pick a Nifty index
  (50, Next 50, 100, 200, 500, Midcap 150, Smallcap 250). Lists come from niftyindices.com, are saved
  in `temp/` with their download date, and are downloaded again when chosen once a month old; a
  failed download falls back to the saved copy. The results now hold only the stocks on the chosen
  list (earlier results stay in the history). Not done: lists of other exchanges, and noticing when
  NSE changes an index between downloads.
- [x] **P3.13 "What changed" home page** (2026-12-22): the top of the dashboard compares the latest two
  finished runs: new and ended breakouts, added and removed stocks, F-Score changes with the signals
  that flipped and whether the score crossed the breakout cutoff, and stocks that could not be fetched.
  It says so when nothing changed. Each stock links to its details. Still to do: pick which two runs
  to compare, and show price moves.
- [x] **P3.14 Watchlist with notes** (2026-12-23): Watch and a note in each stock's details; a
  Watchlist card at the top of the dashboard; a star column and "Watched only" filter on Results;
  watched stocks first, with a star, in "What changed". Stored in a `watchlist` table in
  `data/history.db` (schema version 3), which "Clear All Data" does not touch. Watched stocks
  that leave the list stay on the watchlist, marked "Not in the current list".
- [x] **P3.10 Small fixes**: the sample list uses HDFCBANK, not `HDFC`, which merged into it in 2023.

## P4: Tests and housekeeping

- [x] **P4.1 Fill the test gaps** (2026-12-24): `tests/test_hand_worked_f_score.py` works one company
  through all nine checks by hand; `test_swings.py` checks swing levels on hand-worked prices, ties
  included; `test_upload.py` covers CSV upload, now `stock_lists.save_upload`; `test_page_render.py`
  opens every page with sample data and with none, using NiceGUI's simulated user (pytest only).
  Each new test was checked by breaking the code it guards and watching it fail.
- [x] **P4.2 Pin versions** (2026-12-23): `pyproject.toml` has upper limits on every dependency;
  `requirements.txt` lists the exact versions last tested, and a test keeps the two in step.
- [x] **P4.3 Set the minimum Python version to 3.11** (2026-12-23): pandas 3 needs it anyway.
- [x] **P4.4 Install dev tools and add CI** (2026-12-23): ruff 0.17.8 and pytest 9.2.0 are in
  `.venv` and pinned in `requirements-dev.txt`. `.github/workflows/ci.yml` runs `ruff check` and
  the tests on Windows after every push. Ruff checks pyflakes, bugbear and import order only;
  type-hint rewrites, `zip(strict=)` and reformatting are left out as style churn.
- [x] **P4.5 Remove unused code** (2026-12-23): `psutil`, `pytz`, `python-dateutil` and the unused
  imports were already gone (ruff finds no unused names). `LATEST_FINANCIAL_YEAR`,
  `get_latest_financial_year`, `check_file_size`, `ValidationError` and the `MCAP_THRESHOLD_*`
  settings are removed, with their tests and doc mentions.
- [x] **P4.6 Limit log size** (2026-12-23): the log is moved aside at start-up past 2 MB, keeping
  three old ones. Not a size-based handler, because Windows cannot rename a log another process
  has open. Tests now write their log to a throwaway folder.
- [x] **P4.7 Split `src/ui.py`** (2026-12-23): replaced by one file per page in `src/pages/`.

## P5: Sharper signals and more than the F-Score

Researched 2026-12-24 (sources listed under each item). Build in this order; test every new
signal with the backtest before it changes what the Today page shows.

- [x] **P5.1 Back up the database (S)** `[code]`
  - Everything now lives in `data/history.db`. Keep a weekly copy (SQLite's backup API, safe while
    the app runs) in `data/backups/`, keep the last 8, and show the latest backup date on Settings.
  - Done 2026-12-24: `src/backup.py`. The daily run backs up once a week (holidays too); Settings
    has a Database backup row with "Back up now". To restore, close the app and copy a backup over
    `data/history.db`.
  - Changed 2026-12-28: once a day, after the run so it has that day's results. Keeps the newest 7, and one a week for 8 weeks.

- [x] **P5.2 Nifty 500 list with a trading-volume floor (M)** `[code]`
  - The F-Score edge in Indian studies is largest outside the biggest companies, so the bigger list
    is where every signal below matters most.
  - Drop stocks whose 20-day average traded value is below a floor (start at ₹5 crore a day), so
    stocks too thin to trade never show up. Measure how long the daily run takes on 500 stocks.
  - Done 2026-12-24: Nifty 500 was already a built-in list. New scan setting "Volume floor"
    (₹5 crore a day, 0 turns it off; `--volume-floor-crore`). The Breakouts step works out each
    stock's `avg_traded_value` (close × volume, last 20 sessions, in rupees) and marks `thin`
    stocks: still scored, never flagged as breakouts, shown on Stocks only under "Thin trading"
    and Watching, left out of Today's F-Score changes. Market-cap cutoff default lowered from
    ₹5,000 to ₹1,000 crore.
  - Timed on a copy of the data, Nifty 500 (499 fetched; BAGMANE.NS has no Yahoo data):
    first run 11.5 min (company info 230 s, F-Scores 378 s, breakouts 69 s, swings 11 s);
    a normal day about 6 min (company info refreshes daily, prices about 70 s); the weekly
    statement refresh day about 11.5 min. 421 scored, 70 financial firms not applicable.
  - Finding: no Nifty 500 stock is thin at ₹5 crore (the least traded, UTIAMC, does ₹5.2 crore a
    day; 5% are under ₹12 crore, 10% under ₹17 crore), and none is below ₹5,700 crore market cap.
    The floor only bites on smaller lists (Smallcap 250 members also sit in the 500) or uploads;
    raise it to ₹10-20 crore if the Nifty 500 should be thinned.
  - Default raised to ₹10 crore on 2026-12-25 because of that: 16 of the 499 stocks in the timed
    run fall under it (none was a breakout).

- [x] **P5.3 Near the 52-week high (S)** `[code]` `[research]`
  - In India, closeness to the 52-week high gave a steadier extra return than plain momentum
    (SSRN 4587697, 2004-2023). Mark stocks within 10% of their 52-week high; prices already come in.
  - Done 2026-12-24: `src/high52.py`. The breakout scan saves `high_52w` and `below_52w_high` for
    every stock; Stocks has a Near high chip and a From high column, Today lists the closest ten
    (thin stocks left out). On the Nifty 50, 22 of 50 were near their high.

- [x] **P5.4 Value plus momentum: the main pick (M)** `[research]`
  - Studies found F-Score screening improves value stocks, and adding momentum improves it further,
    with smaller drawdowns (Tikkanen & Aijo 2018; Patari et al. 2018).
  - Pick: F-Score 7+, and either in the cheapest fifth by P/B or near the 52-week high.
  - Show weak stocks (F-Score 0-3) as a warning on watched stocks: they lagged in every Indian study.
  - Done 2026-12-25: `views.main_pick` (thin stocks left out). Stocks has a Main pick chip and a
    reason line in the panel; weak stocks get a red note. Kept off Today until P5.5 tests the rule.
    On the Nifty 50, 7 stocks passed.

- [x] **P5.5 Compare the signals in one backtest (M)** `[code]`
  - Breakout rule, 52-week high and the P5.4 pick, against the Nifty 50, after costs. (The
    breakout rule already needs breakout-day volume above its 20-day average, so that volume
    check is in it; the 52-week high and the P5.4 pick could be tried with and without one.)
  - Switch the Today page's main list to whichever holds up, and record why.
  - Done 25 Dec 2026. Nifty 500, 2016-2022, 20 sessions, after costs, against the average stock:
    breakout -0.40% (t -1.21), near 52-week high +0.28% (t 0.54), the same on high volume +0.07%
    (t -0.83). None reached t 2, so Today's list is unchanged and 2023 onwards is still unused.
  - The main pick can't be tested on Yahoo's statements, so new ones are recorded and measured live
    on the Track record tab; judge it there before putting it on Today.

- [x] **P5.6 Beyond the F-Score (L)** `[research]`: closed 2026-12-28.
  - Each is a second opinion to show beside the F-Score, not a replacement. Researched 2026-12-25:
    Yahoo statements cover 40-41 of 41 stocks for every statement-based measure below, but only
    4-5 years, so none of those can be backtested properly. Only low volatility can.
  - [x] **P5.6a Low price swings (low volatility)**: strongest India evidence (top 500 NSE stocks,
    2004-2018, holds after size, value and momentum controls). Tested 2026-12-25 as a monthly
    basket of the calmest fifth (`src/lowvol.py`) on the Nifty 500, 2016-2022: -0.42% a month
    behind the average stock, t = -1.11, so it fails the pass mark. Smoother, though: 15% swings
    a year against 22%, worst fall -19% against -37%. 2023 onwards still unused. Not added to
    the screener.
  - [x] **P5.6b Gross profitability** (gross profit / total assets): skipped 2026-12-25. Built
    and tested, then dropped: the best Indian test (Sharma & Dinesh 2026, NSE non-financials
    2002-2025, https://journals.e-palli.com/home/index.php/ajfti/article/view/9071) found the
    top-minus-bottom fifth earned 0.24% a month, t = 0.65, while the F-Score earned 0.82%,
    t = 3.69. The IIM Ahmedabad source tests a quality mix, not this measure alone. Not worth
    the extra clutter beside the F-Score.
  - [x] **P5.6c Altman Z-Score warning** ("weak balance sheet", moderate evidence): done 2026-12-25
    (`src/distress.py`), shown below 1.1 in a stock's details and the watchlist; it never changes
    the pick. Financial, power and property companies are left out. On the Nifty 500 it is known
    for 355 of the 363 scored companies it applies to, and flags 26, including 3 of 49 main picks.
  - [x] **P5.6d Beneish M-Score warning** ("figures may be massaged"): skipped 2026-12-28. The
    Indian evidence is weak and unstable (Jain & Bose 2023), and with only 4-5 years of Yahoo
    statements it could not be backtested. Not worth another unproven flag beside the F-Score.
  - Skipped: Magic Formula (practitioner backtests only) and accruals (contradictory in India; the F-Score already checks cash flow vs profit).
  - [x] **Promoter pledge warning** (strong risk evidence, Chauhan, Mishra & Spahr 2021): done
    2026-12-25 (`src/pledges.py`, run step 4 "Pledges"). Read from each NSE stock's quarterly
    shareholding filing (XBRL), since NSE's own pledge page now returns nothing. Warns at 25% or
    more in a stock's details and the watchlist; never changes the pick. First read of the Nifty
    500: 12.5 minutes, 472 stocks with a figure, 23 with no promoters (HDFC Bank, ITC, L&T...),
    4 blank (2 REITs, and Abbott India and MCX, whose newest NSE filing is from 2018). 12 warn,
    led by Mphasis 100%, Afcons 100%, Cohance 95%, JP Power 73%.
  - [x] **P5.6e Backtest the pledge warning**: done 2026-12-28 (`src/pledge_test.py`), a monthly
    basket of stocks whose newest public filing shows 25% or more pledged. Filings for 499 of
    500 Nifty 500 stocks (15,007, from 2018; BSE's are never served), read once in about 4 hours.
    On 2016-2022 (56 months, 13-25 stocks a month) they did not do worse: +0.72% a month ahead of
    the average stock, t = 1.25, so not a reliable gap either way. Worse in 2018-2019 (-0.6%,
    -1.5% a month), better in the 2020-2021 rebound. But they swung 30% a year against 24%, and
    fell 51% at worst against 35%. So the warning stays as a risk flag, not a return signal.
    1,493 filings were corrected later and NSE serves only the corrected figures; 2023 onwards
    still unused.
  - India sources: [Joshipura & Joshipura 2020](https://www.businessperspectives.org/images/pdf/applications/publishing/templates/article/assets/13547/IMFI_2020_02_Joshipura.pdf),
    [NSE low-risk paper 2012](https://nsearchives.nseindia.com/research/content/RP_1_Feb2012.pdf),
    [IIMA quality factor](https://www.iima.ac.in/publication/performance-quality-factor-indian-equity-market),
    [Das, gross profitability](https://mse.ac.in/wp-content/uploads/2022/06/Rupkatha-Das-.pdf),
    [Singh & Singla 2023](https://ideas.repec.org/a/sae/vision/v27y2023i3p347-359.html),
    [Jain & Bose 2023](https://www.abacademies.org/articles/are-returns-conditional-upon-the-beneish-m-score-15680.html),
    [Chauhan, Mishra & Spahr 2021](https://digitalcommons.memphis.edu/facpubs/11664),
    [Dayanandan & Sra 2018](https://ideas.repec.org/a/eme/jaeepp/jaee-08-2016-0073.html).

- Sources: [Singh & Kaur 2015](https://www.emerald.com/insight/content/doi/10.1108/IJLMA-09-2014-0055/full/html),
  [ISB thesis](https://eprints.exchange.isb.edu/2415/1/Fundamental%20Analysis%20Evidence%20from%20India.pdf),
  [IIM Calcutta](https://ir.iimcal.ac.in:8443/jspui/handle/123456789/4128?mode=full),
  [SSRN 4587697](https://www.scribd.com/document/694152012/SSRN-id4587697),
  [Tikkanen & Aijo 2018](https://ideas.repec.org/a/pal/assmgt/v19y2018i7d10.1057_s41260-018-0098-3.html),
  [Patari et al. 2018](https://ideas.repec.org/a/kap/rqfnac/v51y2018i3d10.1007_s11156-017-0689-y.html),
  [Cardiff 2025](https://orca.cardiff.ac.uk/id/eprint/189413/1/thesis-1616442.pdf).

- [x] **P5.7 Paper portfolio and daily WhatsApp message (M)** `[code]`
  - ₹10 lakh of pretend money trades the main picks by fixed rules, with costs, on its own Performance tab.
    Judge it after 6 to 12 months; the first sales come 60 sessions after the first buys.
- [x] **P5.8 Second paper portfolio: uptrend and 20% limit (S)** `[code]`
  - Same main picks, its own money. Buys only in an uptrend and sells 20% down, to compare with P5.7 live.
  - Past prices, 2016-2022, moves close to the 52-week high held 60 sessions: waiting for an uptrend cost 0.44% a pick (t -1.48).
    Limits of 8, 10, 15 and 20% cost 2.76, 2.20, 1.12 and 0.65% a purchase, but cut the average of the
    worst 5% from -33% to -10, -12, -17 and -21%.
- [x] **P5.9 Third paper portfolio: the trend model (M)** `[code]`
  - A linear model on 28 price clues, made on the `ml-trend-test` branch. It passed marks fixed beforehand on 2021-2022 (+4.28% a
    purchase over all rising stocks, t 3.17) and, once, on 2023-2026 (+3.40%, t 3.54). It is no better than jumpiness at spotting falls.
  - The unseen years are used up, so do not tune it. Today's index members flatter the test; judge it live after 6 to 12 months.

- [x] **P5.10 Fewer picks on Today (S)** `[code]`
  - Done 2027-01-01: `views.today_picks`. Today opens with Picks today: F-Score 8+ and near the 52-week high, watched
    first, then the 5 closest. Near-high list and breakouts fold under More. On the 31 Dec Nifty 500 run: 13 pass.
  - Counted first: the main pick passed 46-51 a day; F-Score 7+, cheap and near high passed 1 (a REIT).
  - Track record: each run saves `today_pick` for every stock that passes (all of them, not just the 5 shown);
    a stock is recorded as Picks today the first day it passes (`record_today_picks`). Judge it about 1 Feb 2027.

## Not now

- User accounts, cloud hosting or a mobile app: settle P2.6 first.
- More machine learning: P5.9 must first hold up live.
- Automatic trading: nothing here has been shown to make money.

## Sources

1. [Piotroski F-score, Wikipedia](https://en.wikipedia.org/wiki/Piotroski_F-score): the nine signals.
2. [Quant Investing guide](https://www.quant-investing.com/blog/piotroski-f-score-complete-guide/):
   limits for banks and insurers (search summary).
3. [Singh and Kaur, 2015](https://www.emerald.com/insight/content/doi/10.1108/IJLMA-09-2014-0055/full/html):
   F-Score on Indian value stocks (search summary).
4. [Fundamental Analysis: Evidence from India, ISB](https://eprints.exchange.isb.edu/id/eprint/2415/):
   2013-2022 data (search summary). The 7-9 range in P2.3 is from an
   [IIM Calcutta paper](https://ir.iimcal.ac.in:8443/jspui/handle/123456789/4128?mode=full).
5. [yfinance issue 2422](https://github.com/ranaroussi/yfinance/issues/2422): rate-limit reports
   (search summary).
6. [Yadav and Shewale, 2026](https://www.irejournals.com/paper-details/1725814): trading rules on Indian
   indices (abstract read; journal quality not assessed).
7. [SEBI Research Analysts Regulations, 2014](https://www.sebi.gov.in/media/press-releases/nov-2014/commencement-of-sebi-research-analysts-regulations-2014_28475.html):
   registration rule (search summary).
