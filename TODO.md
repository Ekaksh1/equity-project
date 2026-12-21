# TODO

## 1. Core Functionality Improvements
- [x] **Avoid redundant `yfinance` info calls across steps**: Steps 1–3 use `EquityTicker(symbol, fetch=False)`.
- [x] **Refresh stale company info in Step 0**: rows older than `INFO_MAX_AGE_HOURS` (24h) are re-fetched; F-Score and breakout columns are kept.
- [ ] **Make pipeline parameters configurable in CLI & UI (`src/pipeline.py`, `src/ui.py`, `run.py`)**: `F1_MCAP_THRESHOLD` now lives in config (env-overridable); still expose it, `F1_THRESHOLD` (`30.0`), SMA windows (`20`, `50`), and swing window (`5`) as CLI flags and UI controls/sliders on `/pipeline`.
- [ ] **Non-blocking pipeline execution with live progress (`src/ui.py`)**: Wrap `run_full_pipeline()` and `run_step()` in `nicegui.run.io_bound()` with a spinner/progress bar, disable duplicate clicks while running, and auto-refresh metrics/tables on completion.
- [ ] **Display breakout & swing results in the UI (`src/ui.py`)**: `/results` currently only renders 5 columns and the first 50 rows. Surface `current_price`, `pe_ratio`, `Classic Breakout`, breakout dates, and the `Swings_5` support/resistance levels.
- [ ] **Interactive stock filtering, search & sorting (`src/ui.py`)**: Add search by symbol/company name, sector dropdown filter, "Breakouts only" toggle, F-Score range slider, and sortable `ui.table` columns on `/results`.
- [ ] **Stock detail drawer / modal (`src/ui.py`)**: Clicking any row in `/results` should open a detail view showing full fundamentals (`pe_ratio`, `dividend_yield`, `beta`, `market_capitalization`) and the Piotroski score breakdown (`profitability`, `leverage`, `efficiency`).
- [ ] **Interactive price & indicator charts (`src/ui.py`)**: Add Plotly or ECharts (`ui.plotly` / `ui.echart`) candlestick/line charts for selected stocks showing `Close`, `SMA20`, `SMA50`, `EMA20`, `Volume`, and detected swing high/low markers.
- [ ] **Export & data management polish (`src/ui.py`)**: Add "Remove selected symbol" or "Re-run failed symbols" on `/symbols`, and show which symbols failed to fetch (and why) instead of silently skipping them.

## 2. UI & Visual Design ("Looks")
- [ ] **Fix Quasar button & navbar styling overrides (`src/ui.py`)**: NiceGUI `ui.button` defaults to Quasar's solid primary color unless `props("flat")` or `color=None` is passed, which clashes with `.modern-button` and `.nav-link` custom CSS. Clean up button variants (primary, secondary/ghost, danger) consistently.
- [ ] **Refine color palette & typography (`src/ui.py`)**: Replace the generic purple template gradient (`#667eea -> #764ba2`) and placeholder copy ("AI-powered stock analysis") with a crisp financial-terminal aesthetic (clean slate/light or dark mode toggle, subtle borders, tabular numbers `font-variant-numeric: tabular-nums` for prices/scores/market cap).
- [ ] **Active route state & responsive navbar (`src/ui.py`)**: Highlight the active page in `modern_navbar()` (using the unused `.nav-link.active` style), make the brand logo link to `/`, and add a mobile drawer/menu for narrow screens.
- [ ] **Portfolio visual summaries on `/dashboard` (`src/ui.py`)**: Add a sector breakdown donut/bar chart, F-Score distribution histogram, and breakout candidates highlight card instead of repeating the same 4 stat cards on `/dashboard` and `/results`.
- [ ] **Live `/pipeline` status & log viewer (`src/ui.py`)**: Replace the static last-20-lines log snapshot with an auto-refreshing log panel (`ui.timer`), a "Clear Logs" button, and visual step-by-step status badges (Pending / Running / Done / Failed).
- [ ] **Safe numeric rendering in UI cards (`src/ui.py`)**: Guard `df["Piotroski F1 Score"]` and `df["market_capitalization"]` with `pd.to_numeric(..., errors="coerce")` and handle INR vs USD/mixed currency formatting cleanly instead of hardcoding `₹` for all tickers.

## 3. Architecture, Performance & Storage
- [ ] **Replace Excel working storage with SQLite (`src/pipeline.py`, `src/utils.py`)**: `src/database.py` has a tested schema + upsert layer but nothing calls it yet. Switch the pipeline to it so multi-step updates are atomic and Excel is used solely for user downloads.
- [x] **Vectorize `scan_swings()` (`src/pipeline.py`)**: uses rolling max/min masks.
- [ ] **Concurrent `yfinance` fetching with retry/backoff (`src/models.py`, `src/pipeline.py`)**: Add bounded `ThreadPoolExecutor` concurrency (respecting `api_rate_limiter`) and retry handling for transient Yahoo Finance rate limits/timeouts.
- [x] **Cache historical OHLCV data locally (`src/models.py`)**: pickled per symbol in `temp/ohlcv_cache/`, 24h TTL.

## 4. Testing & Developer Experience
- [ ] **Add pipeline & UI upload unit tests (`tests/`)**: `gather_equity_info`, `calculate_f1_scores` and `scan_breakouts` now covered; still need `scan_swings` and CSV upload validation.
- [x] **Verify live CLI run**: `python run.py --mode cli --csv-file sample_stocks.csv` succeeded on 2026-12-20 (5 gathered, 5 scored, 0 breakouts, 84 swings).
- [ ] **Verify live GUI run**: `python run.py`.
- [ ] **Install dev extras & lint (`pyproject.toml`)**: `pytest` is not installed in `.venv`. Run `pip install -e .[dev]` and check `ruff check .` / `ruff format --check .`.

## 5. R&D Roadmap (Comprehensive)
### Phase 1: Storage & Reliability (1-2 weeks)
- [ ] Migrate intermediate state from Excel to SQLite with atomic transactions and migration script.
- [ ] Add schema versioning and backup/restore utilities.
- [ ] Replace Excel read/write helpers with DB access layer in `src/utils.py`.

### Phase 2: Performance & Resilience (2-3 weeks)
- [ ] Implement bounded `ThreadPoolExecutor` in `gather_equity_info` and `calculate_f1_scores`.
- [ ] Add retry/backoff for transient Yahoo Finance errors.
- [ ] Centralize OHLCV cache with invalidation (basic 24h TTL cache exists).

### Phase 3: UI Responsiveness (2-3 weeks)
- [ ] Wrap pipeline calls in `nicegui.run.io_bound()` with progress events.
- [ ] Add live log panel with `ui.timer` and step status badges.
- [ ] Disable duplicate actions during execution.

### Phase 4: Analytics & UX (3-4 weeks)
- [ ] Add Plotly/ECharts charts for price and indicators.
- [ ] Implement filtering, search, sorting, and detail drawer.
- [ ] Add sector/F-Score visual summaries.

### Phase 5: Quality & Observability (1-2 weeks)
- [ ] Fix ruff lint issues and enforce in CI.
- [ ] Add integration tests with mocked network.
- [ ] Add structured logging and error reporting.
