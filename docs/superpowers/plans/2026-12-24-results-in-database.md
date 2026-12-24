# Results in the Database Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** The steps and pages keep the current results in `data/history.db` instead of `data/processed_data.xlsx`; Excel and CSV exist only as downloads.

**Architecture:** A new `src/store.py` holds two tables, `current_stocks` and `current_swings`, behind read and write functions that take and return the same pandas tables the code uses today. Each step swaps its workbook call for a store call. A one-time import copies the old workbook in and renames it.

**Tech Stack:** Python 3.13, pandas, sqlite3 (WAL), NiceGUI 3.16, pytest.

**Spec:** `docs/superpowers/specs/2026-12-24-results-in-database-design.md`

## Global Constraints

- Run tests with `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider`; lint with `.venv/Scripts/ruff.exe check .`.
- Every store function takes an optional `db_path`, defaulting to `database.DB_PATH`.
- No change to scoring, scans, settings, the run history, the watchlist, or what any page shows.
- The workbook is never deleted: it is renamed to `processed_data.imported.xlsx`.
- Edits keep each file's line endings (CRLF or LF).

## Review Focus

1. A page reading while a run writes: the read gets the old or the new table, never an error or a half table.
2. The daily run as the first thing after the upgrade: it must import the workbook before step 0 reads anything.
3. The workbook open in Excel: the copy is kept and only the rename retried; no second copy.
4. Column types after a round trip: `Classic Breakout` stays bool, `updated_at` stays datetime, an all-empty date column stays empty (NaN), text with `%` and quotes survives.
5. Clearing results while no table exists, and reading swings when there are none: empty tables with the right columns, no errors.

---

### Task 1: The store

**Files:**
- Create: `src/store.py`
- Modify: `src/database.py` (WAL in `get_connection`; docstring no longer calls the workbook the working copy)
- Test: `tests/test_store.py`

**Interfaces:**
- Produces: `has_results(db_path=None) -> bool`, `read_stocks(db_path=None) -> pd.DataFrame`, `write_stocks(df, db_path=None) -> None`, `read_swings(db_path=None) -> pd.DataFrame`, `write_swings(df, db_path=None) -> None`, `clear(db_path=None) -> None`, `export_workbook(db_path=None) -> bytes`, `SWING_COLUMNS: list[str]`.

- [ ] **Step 1: Write the failing tests** in `tests/test_store.py`, each with its own temporary `db_path`:
  - `test_stocks_round_trip`: a table with a bool column (`Classic Breakout` `[True, False]`), a datetime (`updated_at`), an all-NaN date (`Classic Breakout Date`), a float with NaN, text `'5% "net"'` and a `Signal: Positive ROA` column reads back equal (`pd.testing.assert_frame_equal`, `check_dtype=True`), same column order.
  - `test_swings_round_trip` and `test_no_swings_gives_empty_table_with_columns` (`list(read_swings().columns) == SWING_COLUMNS`).
  - `test_has_results`: False on a new database, True after `write_stocks`, False after `clear()`; `clear()` on a new database does not raise.
  - `test_a_failed_write_keeps_the_old_results`: write table A; patch the table swap to raise after the temporary table is written; write table B raises; `read_stocks()` equals A.
  - `test_export_workbook`: the bytes open with `pd.ExcelFile` with sheets `["Sheet1", "Swings"]` and all stock columns.
- [ ] **Step 2: Run them.** Expected: FAIL, `ModuleNotFoundError: src.store`.
- [ ] **Step 3: Implement `src/store.py`.** Write rows with `to_sql` into `<table>_new`, then in one transaction `DROP TABLE IF EXISTS <table>; ALTER TABLE <table>_new RENAME TO <table>;` and save the type record (`meta` key `<table>_types`: JSON `{"bool": [...], "datetime": [...]}`). Read with `pd.read_sql`, then restore bools and datetimes from the record. `SWING_COLUMNS` are the columns `pipeline.scan_swings` writes today. Turn on `PRAGMA journal_mode=WAL` in `database.get_connection`.
- [ ] **Step 4: Run them.** Expected: PASS. Run the whole suite: still green.
- [ ] **Step 5: Commit** `Add a database store for the current results`.

### Task 2: One-time import of the workbook

**Files:**
- Modify: `src/store.py`, `src/history.py`, `app.py`
- Test: `tests/test_store.py`

**Interfaces:**
- Consumes: Task 1's store functions.
- Produces: `store.import_workbook_once(workbook=None, db_path=None) -> None` (default workbook `config.PROCESS_DATA_FILE_PATH`), `store.remove_empty_old_database(path=None) -> bool` (default `DATA_DIR / "equity.db"`).

- [ ] **Step 1: Write the failing tests:**
  - `test_import_copies_and_renames`: a workbook with `Sheet1`, a stale `Swings_5` and `Swings`: stocks and the `Swings` sheet are stored; the file is now `processed_data.imported.xlsx`.
  - `test_import_takes_swings_n_when_there_is_no_swings_sheet`.
  - `test_a_failed_copy_keeps_nothing_and_leaves_the_file` (a workbook that is not a zip): `has_results()` False, file unchanged.
  - `test_a_failed_rename_keeps_the_data_and_retries_only_the_rename`: patch `Path.rename` to raise `PermissionError` once; data stored; the next call renames and does not copy again (patch `write_stocks` to fail if called).
  - `test_nothing_to_import` (no file) and `test_import_skips_when_results_exist`.
  - `test_runs_import_first`: with a workbook and an empty store, `history.recorded_run(...)` leaves the store filled before its body runs.
  - `test_remove_empty_old_database`: removes a database whose tables have 0 rows; keeps one with a row; False when there is none.
- [ ] **Step 2: Run them.** Expected: FAIL, missing functions.
- [ ] **Step 3: Implement.** Mark the import done in `meta` (`workbook_imported`, with the file's modified time) before the rename, so a failed rename only retries the rename. Call `store.import_workbook_once()` first in `history.recorded_run` (it runs inside the run lock). `history.import_workbook_once` checks `store.has_results()` instead of the file and takes its start time from the `workbook_imported` record. In `app.run_app`: the store import, then the history import, then `store.remove_empty_old_database()`, each logged and never stopping the app.
- [ ] **Step 4: Run them.** Expected: PASS; whole suite green.
- [ ] **Step 5: Commit** `Import the old workbook into the store once`.

### Task 3: Steps and results read the store

**Files:**
- Modify: `src/pipeline.py`, `src/results.py`, `src/history.py`
- Modify tests: the 12 files that patch `PROCESS_DATA_FILE_PATH` (`test_currency`, `test_dashboard_logic`, `test_downloads`, `test_f_score_signals`, `test_gather_and_f1`, `test_history`, `test_page_render`, `test_run_steps`, `test_stock_lists`, `test_storage_and_breakouts`, `test_swings`, `test_upload_revenue_failures`)

**Interfaces:**
- Consumes: Task 1's store functions.
- Produces: `tests/helpers.py: use_temp_store(test_case) -> Path` (patches `database.DB_PATH` to a temporary database and returns it).

- [ ] **Step 1: Switch the tests first.** Add `use_temp_store`; replace each test's `PROCESS_DATA_FILE_PATH` patch and `safe_write_excel(..., xlsx)` sample data with `use_temp_store` and `store.write_stocks` / `store.write_swings`, and reads of results with `store.read_stocks` / `store.read_swings`. Keep every assertion. The tests in `test_security_utils.py` that test the Excel helpers themselves stay as they are.
- [ ] **Step 2: Run the suite.** Expected: the switched tests FAIL, because the steps still use the workbook.
- [ ] **Step 3: Switch the code.** In `pipeline.py` the nine reads and writes become store calls, the `PROCESS_DATA_FILE_PATH.exists()` checks become `store.has_results()` (same error messages, saying "No results yet" in place of "No processed data file"), and `_lock_path()` becomes `DATA_DIR / ".run.lock"`. The swing scan's `drop_sheets` goes, as there are no sheets. `results.load_results()` returns `(with_standard_scores(store.read_stocks()), store.read_swings())` with the same added columns. `history.snapshot()` checks `store.has_results()`.
- [ ] **Step 4: Run the suite.** Expected: PASS, in both `TZ=UTC0` and local time.
- [ ] **Step 5: Commit** `Keep the current results in the database`.

### Task 4: Pages, downloads and docs

**Files:**
- Modify: `src/pages/today.py`, `src/pages/stocks.py`, `src/pages/settings.py`, `README.md`, `TODO.md`
- Test: `tests/test_page_render.py`, `tests/test_downloads.py`

**Interfaces:**
- Consumes: `store.has_results`, `store.clear`, `store.export_workbook`.

- [ ] **Step 1: Write the failing tests:** `test_page_render` sample data goes through the store and every page still renders; Settings shows two buttons, **Download all results (Excel)** and **(CSV)**; a test that the Excel download's bytes come from `store.export_workbook()`; Clear all results calls `store.clear()` and its dialog says "This clears the latest results." with no mention of a workbook.
- [ ] **Step 2: Run them.** Expected: FAIL.
- [ ] **Step 3: Implement.** Today and Stocks use `store.has_results()`. Settings: the two download buttons (CSV keeps today's `download_frame` shape; Excel is the full `export_workbook()`), and Clear calls `store.clear()`. README: results live in `data/history.db`; downloads are the way to Excel; the old workbook is kept as `processed_data.imported.xlsx`. TODO: tick P1.4's last three boxes and P1.4.
- [ ] **Step 4: Run the suite and lint.** Expected: PASS; browser check on a copy of the real data folder: the import runs once, Today, Stocks and Settings show the same as before, both downloads open, a full run works.
- [ ] **Step 5: Commit** `Show results from the database and offer Excel as a download`.
