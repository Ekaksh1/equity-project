# Promoter Pledge Warning Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Read each NSE stock's latest promoter pledge from its quarterly shareholding filing, store it, and warn at 25% or more.

**Architecture:** `src/pledges.py` parses NSE's shareholding XBRL files and talks to NSE. A
`pledges` table in `data/history.db` keeps every quarter read. A new full-run step 4
"Pledges" refreshes stocks due a new quarter and writes the latest share into a results column;
`src/views.py` turns it into a warning and a figures line.

**Tech Stack:** Python 3.13, urllib + http.cookiejar (as `src/stock_lists.py` uses urllib), SQLite, NiceGUI 3.16, unittest/pytest.

**Spec:** `docs/superpowers/specs/2026-12-25-promoter-pledge-design.md`

## Global Constraints

- NSE base `https://www.nseindia.in`; open `/companies-listing/corporate-filings-shareholding-pattern` first for cookies; browser User-Agent; filings list `/api/corporate-share-holdings-master?index=equities&symbol=X`; XBRL link is each row's `xbrl`.
- Only symbols ending `.NS`; NSE symbol is the part before `.NS`. `M&M.NS` must be URL-encoded.
- Promoter contexts: `ShareholdingOfPromoterAndPromoterGroup_ContextI` (new) or `ShareholdingOfPromoterAndPromoterGroupI` (old).
- Pledged tag: `NumberOfSharesEncumberedUnderPledged` (kind `"pledged"`), else `PledgedOrEncumberedNumberOfShares` (kind `"encumbered"`). Promoter shares: `NumberOfShares`.
- `HIGH_AT = 0.25`; `DUE_DAYS = 95`; stop after `MAX_REFUSALS = 3` NSE failures in a row.
- Results column `PLEDGE_COLUMN = "Promoter pledge"` (a fraction 0–1), plus `PLEDGE_QUARTER_COLUMN = "Pledge quarter"` and `PLEDGE_KIND_COLUMN = "Pledge kind"`.
- Never changes the F-Score, main pick, breakout or swing scans. A pledge failure never fails the run.
- The `pledges` table is never cleared with the results.
- Commit only files this plan names, by name. Commit messages end with `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.
- Tests: `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`; lint `.venv/Scripts/ruff.exe check .`.

## Review Focus

1. A stock with no promoters (promoter shares 0) or no XBRL link: no value, no warning, no crash.
2. NSE answering HTML or an error page instead of JSON (blocked session): counts as a refusal, not a crash.
3. A filing whose newest quarter is the same one stored: no XBRL download again.
4. Symbols with `&` (`M&M.NS`) are encoded in the request.
5. Results rewritten by an earlier step (Company info) must not lose the pledge columns between runs: step 4 rewrites them from the table every run.

---

### Task 1: Read a shareholding filing

**Files:**
- Create: `src/pledges.py`
- Create: `tests/fixtures/shp_new.xml`, `tests/fixtures/shp_old.xml` (trimmed from the scratchpad samples `nse/adani_shp.xml` and `nse/adani_2022.xml`: keep the root element with its namespaces and only the promoter-context facts for the three tags; values 974234554 / 7700000 new, 823963481 / 30989269 old)
- Test: `tests/test_pledges.py`

**Interfaces:**
- Produces: `@dataclass(frozen=True) class Filing: quarter: date; promoter_shares: float; pledged_shares: float; kind: str` and `def read_filing(xml: str, quarter: date) -> Optional[Filing]`; `def share(f: Filing) -> Optional[float]` (None when promoter shares ≤ 0).

- [ ] **Step 1: Write the failing tests**
  - `test_reads_new_layout`: fixture new → promoter 974234554, pledged 7700000, kind "pledged".
  - `test_reads_old_layout`: fixture old → 823963481, 30989269, kind "encumbered".
  - `test_missing_promoter_context_gives_none`: `"<xbrl/>"` → None.
  - `test_share_none_without_promoters`: `share(Filing(q, 0, 0, "pledged"))` is None; `share(Filing(q, 200, 50, "pledged")) == 0.25`.
- [ ] **Step 2: Run** `pytest tests/test_pledges.py -q` — Expected: FAIL, `ModuleNotFoundError: src.pledges`.
- [ ] **Step 3: Implement** with a regex per tag and context (as the scratchpad probe did); a missing pledged tag with a found promoter count means 0 pledged, kind "pledged".
- [ ] **Step 4: Run** the same — Expected: 4 passed.
- [ ] **Step 5: Commit** `src/pledges.py tests/test_pledges.py tests/fixtures/shp_*.xml` — "Read promoter pledges from NSE shareholding filings".

### Task 2: Store quarters and decide who is due

**Files:**
- Modify: `src/database.py` (SCHEMA gets the table; `SCHEMA_VERSION = 6`, comment "6 pledges")
- Test: `tests/test_pledges.py`

**Interfaces:**
- Produces in `src/database.py`: table `pledges(symbol TEXT, quarter TEXT, promoter_shares REAL, pledged_shares REAL, kind TEXT, read_at TEXT, PRIMARY KEY (symbol, quarter))`; `save_pledge(symbol: str, f: pledges.Filing, db_path=None) -> None` (upsert); `latest_pledges(db_path=None) -> pd.DataFrame` (one row per symbol, its newest quarter; columns symbol, quarter, promoter_shares, pledged_shares, kind); `stored_quarters(symbol, db_path=None) -> set[date]`.
- Produces in `src/pledges.py`: `def is_due(latest: Optional[date], today: date) -> bool` (True when None or `today - latest > DUE_DAYS` days).

- [ ] **Step 1: Write the failing tests** (temp db path like `tests/test_watchlist.py`): save two quarters → `latest_pledges` gives the newer; saving the same quarter twice keeps one row; `store.clear()` leaves `pledges` rows; `is_due(None, d)`, `is_due(d - 96 days, d)` True, `is_due(d - 95 days, d)` False.
- [ ] **Step 2: Run** — Expected: FAIL on missing `save_pledge`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** `tests/test_pledges.py tests/test_history.py tests/test_store.py` — Expected: all pass.
- [ ] **Step 5: Commit** `src/database.py src/pledges.py tests/test_pledges.py` — "Store promoter pledges by quarter".

### Task 3: Fetch from NSE

**Files:**
- Modify: `src/pledges.py`
- Test: `tests/test_pledges.py`

**Interfaces:**
- Produces: `class NseSession` with `filings(nse_symbol: str) -> list[dict]` and `text(url: str) -> str` (raise `NseRefused` on HTTP error, timeout or non-JSON list); `def refresh(symbols: list[str], today: date, session=None, db_path=None) -> dict` returning `{"read": n, "skipped": n, "failed": {symbol: reason}, "stopped": bool}`.
- `refresh` rules: skip non-`.NS`; skip when not `is_due(latest stored)`; take filings with an `.xml` `xbrl`, parse each row's `date` (`"30-SEP-2026"`, `%d-%b-%Y`); read only the newest quarter not in `stored_quarters`; save it. A failure is logged and recorded; three `NseRefused` in a row set `stopped` and return. 0.5 s pause between requests (patchable `_pause`).

- [ ] **Step 1: Write the failing tests** with a fake session object (no network): reads new quarter and saves it; due-check skips a fresh stock without calling `filings`; newest quarter already stored → no `text` call; `M&M.NS` → fake receives `"M&M"` and the real `NseSession` URL builder gives `symbol=M%26M`; three refusals → `stopped` True and fourth symbol untouched; one refusal then success → continues; row without `xbrl` → skipped, not failed.
- [ ] **Step 2: Run** — Expected: FAIL on missing `refresh`.
- [ ] **Step 3: Implement.**
- [ ] **Step 4: Run** — Expected: pass.
- [ ] **Step 5: Commit** — "Fetch promoter pledges from NSE when a new quarter is due".

### Task 4: Run step, warning, pages, docs

**Files:**
- Modify: `src/config.py` (three column names), `src/results.py` (PLEDGE_COLUMN in NUMBER_COLUMNS), `src/pipeline.py` (`scan_pledges() -> int`; `STEP_NAMES[4] = "Pledges"`; full run calls `_run_reported(4, scan_pledges)`, summary adds ", N pledges read"; `run_step` message "Must be 0-4"; result key `"step4_pledges"`), `src/runner.py` (summary text), `src/views.py`, `src/pages/stocks.py`, `src/pages/today.py` (watchlist shows `r["pledge"]` under `r["distress"]`), `README.md`, `TODO.md`
- Test: `tests/test_pledges.py`, `tests/test_run_steps.py`, `tests/test_pages.py`, `tests/test_page_render.py`, `tests/test_views.py`

**Interfaces:**
- `scan_pledges()`: calls `pledges.refresh(symbols, date.today())` inside `try/except Exception` (log, never raise), then writes the three columns for every stock from `database.latest_pledges()` and saves results; returns the number read.
- `views.pledge_warning(stock) -> str`: share ≥ 0.25 → `"Promoters have pledged 32% of their shares (Sep 2026)"`; kind "encumbered" → `"Promoters have pledged or otherwise tied up 32% of their shares (Sep 2026)"`; else "".
- `views.pledge_text(stock) -> str`: `"0.8% of promoter shares pledged (Sep 2026)"` (encumbered wording likewise), "" when unknown. Percent: one decimal below 10%, whole above.
- `watch_rows` rows gain `"pledge"`; stock details show `pledge_warning` next to the distress label; `_figures` adds `("Promoter pledge", views.pledge_text(stock))` after Altman.

- [ ] **Step 1: Write the failing tests**: warning at 0.249 → "", 0.25 → text, None → ""; both wordings; `pledge_text` 0.0079 → "0.8% …", 0.32 → "32% …"; `scan_pledges` with `refresh` patched to raise still returns and writes columns from the table; `STEP_NAMES` test updated to five names and run-step expectations add ("Pledges", "done", n); page render: details show the warning and figures line, Today's watchlist shows the warning.
- [ ] **Step 2: Run** those files — Expected: FAIL on missing names.
- [ ] **Step 3: Implement**; README: `pledges.py` in the tree and a "Promoter pledge" bullet beside the Altman one; TODO: tick the P5.6 "Later" pledge line with the date and first-run numbers, leave the backtest as a new open sub-item P5.6e.
- [ ] **Step 4: Run** full suite in India time and with `TZ=UTC0`, then ruff — Expected: all pass, ruff clean.
- [ ] **Step 5: Live check**: run `scan_pledges` once on the chosen list; note time, read/failed counts and the top five shares; open a high-pledge stock in the browser.
- [ ] **Step 6: Commit** — "Warn when promoters have pledged a quarter or more of their shares".
