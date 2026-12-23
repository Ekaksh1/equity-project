# UI Redesign Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Replace the six generic pages with four simpler ones (Today, Stocks, Performance, Settings) in the dark grey Ledger look, without losing any feature.

**Architecture:** One `src/theme.py` owns colours, fonts, CSS, the header and chart styling. Pure, testable helpers that turn data into words and rows live in `src/views.py`. Each page is one module under `src/pages/`, built from existing logic modules (`results`, `changes`, `track`, `backtest`, `history`, `autorun`, `data_check`, `stock_lists`, `runner`). Old page code in `src/ui.py`, `src/results_page.py`, `src/track_page.py`, `src/backtest_page.py` is moved, not rewritten, where it already works.

**Tech Stack:** Python 3.13, NiceGUI 3.16 (Quasar, ECharts), pandas 3, unittest.

**Spec:** `docs/superpowers/specs/2026-12-23-ui-redesign-design.md` (read it with this plan; it has the page-by-page content and exact wording).

## Global Constraints

- Colours exactly: bg `#2A2A2C`, side `#323235`, raised `#38383C`, body `#DEDEE0`, headings `#F4F4F5`, secondary `#A3A3A8`, rules `#3E3E42`, accent `#E8798B`, gain/pass `#6CC79A`, loss/fail `#E8798B`.
- Fonts from `static/fonts/` only (`Newsreader.ttf`, `Newsreader-Italic.ttf`, `PublicSans.ttf`, `PublicSans-Italic.ttf`), no internet font requests.
- No new Python packages. NiceGUI 3.16 APIs only.
- Pass/fail always has ✓/✗ plus words; gains and losses always have a sign (+/−). Never colour alone.
- No made-up or placeholder data in the real app.
- Every current feature stays reachable (Settings > Advanced at worst).
- At most one filled (primary) button per screen.
- A long job that finishes after its page closed must check `element.is_deleted` and return before touching the page.
- Usable at about 800 px wide: side columns drop below the main one.
- All existing tests keep passing: `.venv/Scripts/python.exe -m unittest discover -s tests -t .`
- Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`. Files use CRLF where they already do.

## Review Focus

1. A breakout with no date (`breakout` true, `Classic Breakout Date` blank): table and verdict say "Breakout" without a date, never "NaT". Test in Task 3.
2. A watched stock that is no longer in the results: Today's Watching list and the Stocks "Watching" chip still show it, with "No longer on the list" and no price. Test in Task 3.
3. Nothing to show yet (no list chosen, list chosen but no run, only one run): each Today section shows its empty state, nothing crashes on an empty or missing workbook. Test in Task 3 (`today_state`).
4. The daily run holding the run lock while the page is open: run line says "Daily run in progress", Run now is disabled. Test in Task 3 (`run_line`) and Task 1 (`run_lock_held`).
5. A stock where every check is unknown or the score is missing (not scored, bank): verdict uses the "Not scored" or bank wording, no "0 of 9". Test in Task 3.

---

### Task 1: Shared look, fonts and lock probe

**Files:**
- Create: `src/theme.py`
- Modify: `app.py` (serve fonts, `dark=True`), `src/pipeline.py:78-100` (add lock probe)
- Test: `tests/test_theme.py`

**Interfaces:**
- Produces:
  - `theme.COLOURS: dict[str, str]` with keys `bg, side, raised, ink, head, soft, rule, accent, up, down`.
  - `theme.apply() -> None`: adds the `@font-face` rules and page CSS once per page (via `ui.add_css`/`ui.add_head_html`), sets `ui.dark_mode(True)` and Quasar brand colours (`ui.colors(primary=accent, ...)`).
  - `theme.page(active: str) -> ContextManager[ui.column]`: calls `apply()`, draws the header (app name "EquityFlow", menu Today `/`, Stocks `/stocks`, Performance `/performance`, Settings `/settings`, the active one underlined), and yields the main content column. `active` is one of `"today", "stocks", "performance", "settings"`.
  - `theme.chart(options: dict) -> dict`: returns a copy with background, text, axis, grid and tooltip colours from `COLOURS`; never changes series data.
  - CSS classes for pages to use: `ledger-table`, `ledger-note` (italic serif, secondary), `ledger-verdict` (serif heading), `ledger-side` (side column), `ledger-cols` (main + 280 px side, one column under 820 px), `score-bar` (bar with cutoff mark at 30%), `up`, `down`, `chip`, `chip-on`.
  - `pipeline.run_lock_held() -> bool`: tries the same lock as `_exclusive_run` without blocking and releases it at once; True when another process holds it.

- [ ] **Step 1: Write the failing tests**

```python
class ThemeTests(unittest.TestCase):
    def test_colours_match_the_spec(self):
        self.assertEqual(theme.COLOURS["bg"], "#2A2A2C")
        self.assertEqual(theme.COLOURS["accent"], "#E8798B")
        self.assertEqual(theme.COLOURS["up"], "#6CC79A")

    def test_fonts_are_in_the_repo(self):
        for name in ("Newsreader.ttf", "Newsreader-Italic.ttf", "PublicSans.ttf", "PublicSans-Italic.ttf"):
            self.assertTrue((theme.FONT_DIR / name).stat().st_size > 50_000, name)

    def test_css_uses_local_fonts_only(self):
        self.assertIn("@font-face", theme.CSS)
        self.assertIn("/fonts/Newsreader.ttf", theme.CSS)
        self.assertNotIn("googleapis", theme.CSS)

    def test_chart_keeps_data_and_sets_colours(self):
        options = {"series": [{"type": "bar", "data": [1, 2]}], "xAxis": {}, "yAxis": {}}
        styled = theme.chart(options)
        self.assertEqual(styled["series"][0]["data"], [1, 2])
        self.assertEqual(styled["textStyle"]["color"], theme.COLOURS["ink"])
        self.assertEqual(options, {"series": [{"type": "bar", "data": [1, 2]}], "xAxis": {}, "yAxis": {}})
        json.dumps(styled)

class RunLockProbeTests(unittest.TestCase):
    def test_free_then_held(self):
        self.assertFalse(pipeline.run_lock_held())
        with pipeline._exclusive_run():
            # same process: probing must not deadlock; a second handle sees it held on Windows
            self.assertTrue(pipeline.run_lock_held())
        self.assertFalse(pipeline.run_lock_held())
```

- [ ] **Step 2: Run, expect FAIL** — `.venv/Scripts/python.exe -m unittest tests.test_theme -v` → `ModuleNotFoundError: No module named 'src.theme'`.
- [ ] **Step 3: Implement `src/theme.py` and `pipeline.run_lock_held()`.** `FONT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"`. In `app.py`: `app.add_static_files("/fonts", theme.FONT_DIR)` before the pages, and `"dark": True` in the `ui.run` defaults. Check the chart colours (price line, averages, volume, support/resistance in `results.chart_options`, the green/red pair in `backtest_page.year_options`) with the dataviz validator: `node <dataviz skill>/scripts/validate_palette.js "<hexes>" --mode dark --surface #2A2A2C`; record the passing hexes in `theme.CHART_SERIES` and use them in `theme.chart`.
- [ ] **Step 4: Run, expect PASS** — same command → `OK`. Then the full suite → `OK`.
- [ ] **Step 5: Commit** — `git add src/theme.py app.py src/pipeline.py tests/test_theme.py static/fonts .gitignore` → `feat: add dark grey Ledger theme and local fonts`.

### Task 2: Day's change

**Files:**
- Modify: `src/models.py:220-232, 280-295` (save `previous_close`), `src/pipeline.py:104-107` (`INFO_COLUMNS`), `src/results.py:17-20, 107-130`
- Test: `tests/test_dashboard_logic.py` (add tests)

**Interfaces:**
- Produces: workbook column `previous_close`; `results.day_change(price: Any, previous_close: Any) -> Optional[float]` (fraction, e.g. 0.024; None when either is missing or previous close ≤ 0); `table_rows` rows gain `"day": Optional[float]` (percent, 2 decimals) and `"breakout_date": Optional[str]`.

- [ ] **Step 1: Write the failing tests**

```python
def test_day_change(self):
    self.assertAlmostEqual(results.day_change(102.4, 100), 0.024)
    self.assertIsNone(results.day_change(None, 100))
    self.assertIsNone(results.day_change(100, float("nan")))
    self.assertIsNone(results.day_change(100, 0))

def test_previous_close_only_saved_with_a_live_price(self):
    # EquityTicker with info {"previousClose": 100} and no currentPrice
    # -> current_price 100, previous_close None (so no false 0.0%)
    # with {"currentPrice": 102, "previousClose": 100} -> previous_close 100

def test_rows_have_day_change_and_old_workbooks_still_load(self):
    # a frame without a previous_close column -> every row's "day" is None, no KeyError
```

- [ ] **Step 2: Run, expect FAIL** (`AttributeError: ... day_change`).
- [ ] **Step 3: Implement.** In `EquityTicker`: `self.previous_close = info.get("previousClose") if info.get("currentPrice") else None`; add to `to_dict`, `INFO_COLUMNS`, `NUMBER_COLUMNS`. `load_results` must add the column as blank when an old workbook lacks it.
- [ ] **Step 4: Run, expect PASS**, then full suite.
- [ ] **Step 5: Commit** — `feat: save previous close for day's change`.

### Task 3: View helpers (words and rows)

**Files:**
- Create: `src/views.py`
- Test: `tests/test_views.py`

**Interfaces:**
- Consumes: `results.signal_rows`, `results.filter_results`, `results.day_change`, `changes.RunChanges`, `runner.RunState`, `pipeline.run_lock_held`, `database.recent_runs`, `autorun.status()`.
- Produces:
  - `verdict(stock: pd.Series) -> str` — wording from the spec: score ≥ 70 "Strong finances", 30–69 "Mixed finances", < 30 "Weak finances", then `": {n} of 9 checks pass."` or `": {n} of 9 checks pass, {m} not known."`, then `" Breakout on 22 Dec."`, `" Breakout."` (no date) or `" No breakout."`. Status `F_SCORE_NOT_APPLICABLE` → `"Bank, insurer or lender: F-Score not used."`; no score otherwise → `"Not scored: {status}"`.
  - `table_label(stock: pd.Series) -> Optional[str]` — `"Not scored (bank, insurer or lender)"`, `"Not scored"` or None when scored.
  - `grouped_checks(rows: list[tuple[str, str, str]]) -> dict[str, list[tuple[str, str]]]` — keys `"failing", "passing", "unknown"`, each `(signal name, figures)`, in `SIGNALS` order.
  - `CHIPS = ("all", "breakouts", "score70", "watching")`; `chip_filter(df: pd.DataFrame, chip: str, watched: set[str]) -> pd.DataFrame`; `chip_counts(df, watched) -> dict[str, int]`.
  - `breakouts_today(df: pd.DataFrame, changes: Optional[RunChanges]) -> list[dict]` — every row with `breakout` true, keys `symbol, name, score, price, day, new: bool`; `new` only when `changes` lists it in `new_breakouts`.
  - `watch_rows(watchlist: pd.DataFrame, df: Optional[pd.DataFrame]) -> list[dict]` — keys `symbol, name, note, price, day, score, missing: bool`.
  - `run_line(state: RunState, last_run: Optional[dict], schedule: dict, daily_running: bool) -> tuple[str, bool]` — text and whether Run now is enabled. Order of precedence: page run going → `"Scoring 32 of 50"` (activity, done, total), disabled; `daily_running` → `"Daily run in progress since 16:15"` (start time of the latest `running` row), disabled; else `"Last run today at 16:15, Nifty 50, 50 stocks."` plus `" Cut off."`/`" Failed."` when so, plus `" Next run tomorrow at 16:15."` or `" Daily run is off."`, enabled.
  - `today_state(list_chosen: bool, has_results: bool, finished_runs: int) -> str` — `"no_list"`, `"no_results"`, `"one_run"` or `"ready"`.

- [ ] **Step 1: Write the failing tests** — one test per function, with these exact cases:

```python
def test_verdict_wording(self):
    self.assertEqual(views.verdict(stock(score=80, passes=7, unknown=0, breakout=False)),
                     "Strong finances: 7 of 9 checks pass. No breakout.")
    self.assertEqual(views.verdict(stock(score=57.5, passes=5, unknown=1, breakout=True, date="2026-12-22")),
                     "Mixed finances: 5 of 9 checks pass, 1 not known. Breakout on 22 Dec.")
    self.assertEqual(views.verdict(stock(score=20, passes=2, breakout=True, date=None)),
                     "Weak finances: 2 of 9 checks pass. Breakout.")
    self.assertEqual(views.verdict(stock(score=None, status=F_SCORE_NOT_APPLICABLE)),
                     "Bank, insurer or lender: F-Score not used.")
    self.assertTrue(views.verdict(stock(score=None, status="Not enough data")).startswith("Not scored: "))

def test_checks_grouped_in_signal_order(self): ...   # failing / passing / unknown, SIGNALS order kept
def test_chips_and_counts(self): ...                  # score70 keeps >= 70 only; watching uses the set
def test_breakouts_today_marks_new(self): ...         # 2 breakouts, changes lists one -> one new=True
def test_watch_row_for_stock_off_the_list(self): ...  # missing=True, price None
def test_run_line_precedence(self): ...               # page run > daily run > last run; enabled flags
def test_today_state(self): ...                       # four states
```

- [ ] **Step 2: Run, expect FAIL** (`No module named 'src.views'`).
- [ ] **Step 3: Implement `src/views.py`.** Pure functions only: no `ui` import. Dates as `f"{d.day} {d:%b}"` ("22 Dec", "5 Jan").
- [ ] **Step 4: Run, expect PASS**, then full suite.
- [ ] **Step 5: Commit** — `feat: add view helpers for verdicts, filters and run status`.

### Task 4: Today page

**Files:**
- Create: `src/pages/__init__.py`, `src/pages/today.py`
- Modify: `src/ui.py` (move `what_changed_card`, `watchlist_card`, `_stock_link`, `_watched_*` into `today.py`, restyled)
- Test: `tests/test_pages.py` (the repo uses unittest, not NiceGUI's pytest fixtures: page logic is tested through `views`; page modules get an import smoke test; the page itself is checked in the browser)

**Interfaces:**
- Consumes: `theme.page("today")`, `views.run_line`, `views.today_state`, `views.breakouts_today`, `views.watch_rows`, `changes.latest_changes()`, `track.summary(...)`, `runner.start()`, `runner.get_state()`, `pipeline.run_lock_held()`, `autorun.status()`.
- Produces: `today.today_page() -> None` (route `/`); stock names link to `/stocks?stock=<symbol>`.

- [ ] **Step 1: Write the failing smoke test** — `from src.pages import today; self.assertTrue(callable(today.today_page))`.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Build the page** per spec "Today": run line (refresh every 1 s while a run is going, `ui.timer`, stop updating if `is_deleted`), main column "Since the last run" (watched stocks first in every list, as now; summary sentence, Breakouts today table, ended breakouts, score changes with why, added/removed, not fetched folded), side column (Watching, Breakouts so far for 20 days). Empty states from `today_state` with buttons to `/settings` or Run now.
- [ ] **Step 4: Run all tests, expect PASS.** Start the app on scratch data and look at `/` in the browser pane at full width and at 800 px.
- [ ] **Step 5: Commit** — `feat: add Today page`.

### Task 5: Stocks page

**Files:**
- Create: `src/pages/stocks.py`
- Modify: move `_open_details`, `_watch_controls`, `_columns` from `src/results_page.py`; move `summary_charts` and `_download_csv/_download_excel` from `src/ui.py`
- Test: `tests/test_pages.py`

**Interfaces:**
- Consumes: `views.chip_filter`, `views.chip_counts`, `views.verdict`, `views.table_label`, `views.grouped_checks`, `results.filter_results` (More filters), `results.table_rows`, `results.chart_options`, `theme.chart`.
- Produces: `stocks.stocks_page(sector: Optional[str] = None, stock: Optional[str] = None) -> None` (route `/stocks`).

- [ ] **Step 1: Failing smoke test** — import and callable.
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Build the page** per spec "Stocks": chips with counts, search, sector dropdown, folded "More filters" (min score slider 0–100 step 5, breakouts only, watched only), six-column table (Stock, F-Score bar, Price, Day, Breakout, ★), side panel on row click (verdict, chart, figures block: sector, industry, market cap (cr), P/E, dividend yield, beta, support, resistance; Failing; Passing (n) with first two then "Show all"; Not known (n) folded; breakout sentence; watch button and note), folded "Charts" under the table (sector bar click sets the sector filter), Download CSV/Excel of the filtered rows with all columns via `download_frame`.
- [ ] **Step 4: Run all tests, expect PASS.** Browser check: click a row, panel opens, table stays; `?stock=INFY.NS` opens it; 800 px layout.
- [ ] **Step 5: Commit** — `feat: add Stocks page with side panel`.

### Task 6: Performance page

**Files:**
- Create: `src/pages/performance.py`
- Modify: `src/track_page.py`, `src/backtest_page.py` (turn page bodies into `track_tab()` / `backtest_tab()` drawn inside a container; keep `year_options`, `trade_rows`, `signal_rows`, `summary_text` where tests import them)
- Test: existing `tests/test_backtest.py`, `tests/test_track*.py` keep passing; smoke test

**Interfaces:**
- Produces: `performance.performance_page(tab: str = "track") -> None` (route `/performance`, `?tab=backtest`); `track_page.track_tab() -> None`; `backtest_page.backtest_tab() -> None`.

- [ ] **Step 1: Failing smoke test.**
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Build** with `ui.tabs`/`ui.tab_panels`, restyle per spec "Performance" (verdict as serif heading, four figures, year chart through `theme.chart`, trades folded). Keep the existing `is_deleted` guards.
- [ ] **Step 4: Run all tests, expect PASS.** Browser: start a backtest, switch to Track record tab mid-run, no traceback in the log.
- [ ] **Step 5: Commit** — `feat: add Performance page with track record and backtest tabs`.

### Task 7: Settings page

**Files:**
- Create: `src/pages/settings.py`
- Modify: move `stock_list_card`, `schedule_card`, `run_history_card`, upload/sample/clear handlers from `src/ui.py`
- Test: smoke test; existing schedule and stock list tests keep passing

**Interfaces:**
- Produces: `settings.settings_page() -> None` (route `/settings`).

- [ ] **Step 1: Failing smoke test.**
- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Build** per spec "Settings": rows for Stock list, Daily run, Yahoo data check, Run history; folded "Advanced" with the four step buttons, Upload CSV, Create sample CSV, Clear all results (existing confirm dialog).
- [ ] **Step 4: Run all tests, expect PASS.** Browser: pick a list (it saves to `temp/current_list.json` in the scratch data folder), Check now, open Advanced.
- [ ] **Step 5: Commit** — `feat: add Settings page`.

### Task 8: Routes, redirects, clean-up and docs

**Files:**
- Modify: `app.py`, `src/ui.py` (delete what moved; keep only helpers still imported, or delete the file if empty and fix imports), `README.md`, `TODO.md`
- Test: `tests/test_routes.py`

**Interfaces:**
- Produces: routes `/`, `/stocks`, `/performance`, `/settings`; redirects `/dashboard`, `/classic` → `/`; `/results` → `/stocks` (query kept); `/track` → `/performance`; `/backtest` → `/performance?tab=backtest`; `/symbols`, `/pipeline` → `/settings`. `app.REDIRECTS: dict[str, str]` holds the old→new map.

- [ ] **Step 1: Failing test**

```python
def test_redirect_map(self):
    self.assertEqual(app.REDIRECTS["/results"], "/stocks")
    self.assertEqual(app.REDIRECTS["/backtest"], "/performance?tab=backtest")
    self.assertEqual(set(app.REDIRECTS), {"/dashboard", "/classic", "/results", "/track", "/backtest", "/symbols", "/pipeline"})
```

- [ ] **Step 2: Run, expect FAIL.**
- [ ] **Step 3: Implement** redirects with `RedirectResponse` (FastAPI, via `nicegui.app.get`), keeping the query string; remove moved code; run `grep -rn "src.ui\|results_page\b" src tests app.py run.py` and fix every import. Update README page list and screenshots text; tick the redesign in TODO.
- [ ] **Step 4: Full suite PASS.** Final browser pass on every page and every old address, at full width and 800 px; no errors in the log.
- [ ] **Step 5: Commit** — `feat: switch to the four new pages and redirect old addresses`.
