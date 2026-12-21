# TODO

Researched 2026-12-21 against the installed versions (yfinance 1.7.0, NiceGUI 3.16.0,
pandas 3.0.5, Python 3.13), live Yahoo data and outside sources (listed at the end).

- **Evidence tags:** `[reproduced]` seen by running the code, `[code]` read in the source,
  `[research]` from an outside source, `[idea]` a judgement call.
- **Size:** S = one small change, M = several files, L = a project of its own.
- Work top to bottom. P0 makes results correct, P1 makes them dependable, P2 shows whether
  the strategy works, P3 improves the UI, P4 is housekeeping.

## Start here

1. P1.1 Git remote, because the only copy of the history is in this folder.
2. P0.4 and P0.5 Missing data and banks still pull F-Scores down.
3. P0.6 Old breakout and swing results stay after an empty scan.

## P0: Wrong results or broken features

- [x] **P0.1 Fix CSV upload** (2026-12-21): uses the NiceGUI 3 `event.file` API and
  requires `nicegui>=3.0`. Tested with a real browser upload.

- [x] **P0.2 Restore the two efficiency points in the F-Score** (2026-12-21): accepts `Total Revenue` or
  `Operating Revenue`, using the same row for both years, and logs a warning when neither exists.

- [x] **P0.3 Stop saving failed downloads as good data** (2026-12-21): failed symbols are not saved, are retried on
  the next run, and are listed with reasons in the UI and log. Old blank rows are fetched again.

- [ ] **P0.4 Separate "could not score" from "scored badly" (M)** `[code]`
  - Problem: errors set `f_score = 0.0`, and missing rows count as failed tests. TCS and INFY have
    no `Long Term Debt` row, and a debt-free company loses the leverage point `[reproduced]`.
  - Do: give each of the 9 signals pass / fail / unknown. Store the count of known signals and use
    `None` for a failed calculation. Decide how to treat "no debt in both years" and document it.
  - Done when: each stock shows its 9 signals, and incomplete scores are marked.

- [ ] **P0.5 Do not score banks and insurers with this formula (M)** `[reproduced]` `[research]`
  - Problem: HDFCBANK and ICICIBANK have no current assets, current liabilities or cost of revenue,
    so 3 or more signals can never pass. One screening guide says the score does not suit banks and
    insurers [2].
  - Do: detect `sector == "Financial Services"` and show "not applicable". Later, consider a
    separate bank score (return on assets, capital, bad loans); the search found no standard one.
  - Done when: banks are neither ranked against nor filtered with other companies.

- [ ] **P0.6 Clear old breakout and swing results (S)** `[reproduced]`
  - Problem: if no stock passes the F-Score cutoff, `scan_breakouts` returns early and yesterday's
    `True` flags stay. If no swings are found, the old `Swings_5` sheet stays.
  - Do: always write the result, including an empty one, with the scan date.
  - Done when: tests cover the empty case for both scans.

- [ ] **P0.7 Accept every valid NSE symbol, and non-NSE ones (S)** `[reproduced]`
  - Problem: `validate_stock_symbol` rejects `&`, so `M&M` and `J&KBANK` are silently dropped.
    `AAPL` becomes `AAPL.NS`, so US tickers cannot be entered.
  - Do: allow `&`, make the default suffix a setting, and add a way to say "no suffix". Report
    rejected symbols.
  - Done when: `M&M`, `BAJAJ-AUTO`, `RELIANCE.BO` and `AAPL` are all covered by tests.

- [ ] **P0.8 Use only completed trading days (S)** `[code]`
  - Problem: during market hours the last row is a part-day bar, so its volume is compared with
    full-day averages. The 24-hour cache can then keep that bar until the next day.
  - Do: drop today's bar before the exchange closes. Expire the cache by last completed trading day.
  - Done when: tests with a fixed clock cover before and after the close.

## P1: Dependable data and runs

- [ ] **P1.1 Add a private git remote and push (S)** `[reproduced]`
  - No remote exists. After that, move the project and `.venv` out of OneDrive.

- [ ] **P1.2 Retry downloads properly (S)** `[code]` `[research]`
  - yfinance 1.7 has `yf.config.network.retries`, which defaults to 0. Rate-limit errors are widely
    reported [5].
  - Do: turn retries on, catch `YFRateLimitError`, wait longer after each failure, and stop the run
    with a clear message if the limit persists.

- [ ] **P1.3 Run the pipeline without freezing the UI (M)** `[code]`
  - `_run_full`, `_run_step` and `run_analysis` are ordinary functions that block the whole app.
  - Do: use `nicegui.run.io_bound`, show progress per symbol, disable the buttons during a run, and
    refresh the page after it. Allow only one run at a time across CLI and UI.

- [ ] **P1.4 Move working storage to SQLite (L)** `[code]`
  - `src/database.py` is tested but unused. Do these in order:
    - [ ] Add a `runs` table (start time, settings, status, failures) and link results to it.
    - [ ] Keep one row per symbol per run. Today each run overwrites the last, so there is no history.
    - [ ] Give swings a unique key, since `append_swings` duplicates rows when run twice.
    - [ ] Call `init_schema()` at startup and store a schema version.
    - [ ] Switch the pipeline and UI over, and import the existing workbook once.
    - [ ] Keep Excel for downloads only.

- [ ] **P1.5 Refresh financial statements in long sessions (S)** `[code]`
  - `lru_cache` on `_fetch_financial_data` never expires and holds only 32 stocks. Replace it with a
    dated on-disk cache, refreshed about weekly.

- [ ] **P1.6 Download prices in batches (M)** `[code]`
  - Use `yf.download` with a list of symbols instead of one request each. Measure time and failures
    on about 200 symbols before adding any threads.

- [ ] **P1.7 Alert when Yahoo changes its data (S)** `[idea]`
  - P0.2 went unnoticed because nothing checked the format. Add a separate live check, outside the
    normal tests, that the expected rows exist for one IT stock, one manufacturer and one bank.

- [ ] **P1.8 Validate settings (S)** `[code]`
  - A bad `F1_MCAP_THRESHOLD` value crashes at import. Expose the market-cap cutoff, F-Score cutoff,
    moving-average windows and swing window as CLI options with range checks, then in the UI.

## P2: Does the strategy work?

- [ ] **P2.1 Match the published F-Score definition (M)** `[research]`
  - The original adds nine equal points for a 0-9 score [1]. This project weights groups 50/30/20,
    so an efficiency point is worth 10 and a profitability point 12.5.
  - Do: show the standard 0-9 score first and keep the weighted one as an option. Check the
    denominators (opening versus closing assets) against Piotroski's 2000 paper before changing them.

- [ ] **P2.2 Add a value filter (M)** `[research]`
  - The Indian results are mostly for value stocks: a 2015 study found high-scoring value stocks beat
    the whole value group by about 18.4% a year [3], and a 2025 thesis linked each point to about 3.7%
    higher one-year return [4]. These come from abstracts; read the full papers first.
  - This project has no value measure, and its 50e9 cutoff removes small companies, where the thesis
    found the effect was stronger.
  - Do: add price-to-book. Convert currencies first: INFY reports in USD but trades in INR `[reproduced]`.

- [ ] **P2.3 Review the cutoffs (S)** `[code]`
  - A cutoff of 30 is about 3 points out of 9, while a 2009 Indian study defined strong as 7-9.
    Re-check the cutoff after P0.2, P0.4 and P2.1, because all three change the scores.

- [ ] **P2.4 Backtest the breakout rule honestly (L)** `[research]`
  - A 2026 paper tested 74 simple rules on Indian indices. On Nifty Bank, the best rule's
    risk-adjusted return (Sharpe ratio) fell from 1.08 to 0.37 on later data, and only 7 of 74 beat
    buy-and-hold [6]. It covers indices, not single stocks, and only the abstract was read.
  - Must have:
    - [ ] Buy at the next day's open, never at the signal day's close.
    - [ ] Trading costs (the paper used 0.10% per side).
    - [ ] A Nifty 50 buy-and-hold comparison.
    - [ ] A later time period kept aside and used once.
    - [ ] A count of every variation tried.
    - [ ] Delisted companies included, or the gap stated.
    - [ ] Financials used only after their publication date. Yahoo gives period-end dates and only
          4-5 years, so an F-Score backtest needs another data source.
  - Done when: a report shows results after costs against buy-and-hold, good or bad.

- [ ] **P2.5 Track live signals (M, after P1.4)** `[idea]`
  - Record each signal's price and date, then its 5, 20 and 60-day return against the Nifty 50.
    This is free of hindsight, so start early.

- [ ] **P2.6 Check data rights and rules before sharing (S)** `[research]`
  - yfinance's own notes say the Yahoo API is for personal use. SEBI requires registration to act as a
    research analyst unless an exemption applies [7].
  - Personal use needs no work here. Before publishing picks or hosting this for others, check the
    current rules or get professional advice.

## P3: UI

- [ ] **P3.1 Show what the pipeline finds (M)**: add price, P/E, breakout flag and date, and swing
  levels to `/results`, which now shows 5 columns and 50 rows.
- [ ] **P3.2 Explain each score (M, after P0.4)**: open a stock to see its 9 signals and the numbers
  behind them, plus its fundamentals.
- [ ] **P3.3 Search, filter and sort (M)**: symbol or name, sector, breakouts only, score range.
- [ ] **P3.4 Show failures and data age (S, after P0.3)**: failed symbols with reasons, a "retry failed"
  button, and a "last updated" time. Page errors on `/dashboard` are now hidden by `except: pass`.
- [ ] **P3.5 Price chart (M)**: close, SMA20, SMA50, EMA20, volume and swing markers with `ui.echart`,
  which comes with NiceGUI.
- [ ] **P3.6 Currency and number display (S)**: replace the hard-coded `₹`, never add different
  currencies together, and guard the number columns on `/results` and `/symbols`.
- [ ] **P3.7 Live log and step status (M, after P1.3)**: auto-refreshing log and
  pending / running / done / failed badges.
- [ ] **P3.8 Dashboard summaries (M)**: sector split, score distribution and current breakouts in place
  of the repeated cards.
- [ ] **P3.9 Visual clean-up (M)**: consistent buttons, calmer colours, aligned digits, active page
  highlight, mobile menu. Remove claims such as "AI-powered", which the app does not do.
- [ ] **P3.11 Fix button icons (S)** `[reproduced]`: the global `* { font-family: 'Inter' }` rule in
  `setup_global_styles` overrides the icon font, so names like `upload_file` show as text over the buttons.
- [ ] **P3.10 Small fixes (S)**: replace `HDFC` in the sample list, since it merged into HDFCBANK in
  2023. Build Excel downloads in memory instead of writing to the launch folder.

## P4: Tests and housekeeping

- [ ] **P4.1 Fill the test gaps (M)**: `scan_swings`, CSV upload, each page with sample data, and each
  F-Score signal checked against a hand-worked example.
- [ ] **P4.2 Pin versions (S)**: P0.1 came from an unpinned major upgrade. Add upper limits or a lock
  file, and keep one list of dependencies instead of two.
- [ ] **P4.3 Set the minimum Python version to 3.11 (S)**: `tests/test_code_quality.py` needs
  `tomllib`, but `pyproject.toml` allows 3.9. Update the docs too.
- [ ] **P4.4 Install dev tools and add CI (S, after P1.1)**: `pip install -e .[dev]`, then run ruff and
  the tests on each push. `pytest` and `ruff` are not installed in `.venv`.
- [ ] **P4.5 Remove unused code (S)**: `psutil`, `pytz`, `python-dateutil`, the unused imports in
  `app.py`, `LATEST_FINANCIAL_YEAR`, `check_file_size`, `ValidationError` and the
  `MCAP_THRESHOLD_*` settings, unless a task above needs them.
- [ ] **P4.6 Limit log size (S)**: use a rotating log file.
- [ ] **P4.7 Split `src/ui.py` (M)**: one file per page, while doing the P3 work.

## Not now

- User accounts, cloud hosting or a mobile app: settle P2.6 first.
- Machine-learning predictions: P2.4 must first show there is something to improve.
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
