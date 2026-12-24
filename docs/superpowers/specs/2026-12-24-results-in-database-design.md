# Results in the database instead of the workbook (P1.4, rest)

Status: approved by the owner on 2026-12-24. Decisions marked *(builder check, my call)* were
settled after a reviewer's read and do not change what was approved.

## Why

`data/processed_data.xlsx` is the app's working data: the four steps read and write it nine
times a run, and Today, Stocks, Settings and the run history read it. Each write rebuilds the
whole file, which is slow, fails while Excel has it open ("Close it in Excel and try again"),
and has left stale sheets behind (`Swings_5`). The run history in `data/history.db` already
holds a copy of every run. The owner opens results only through the app's download buttons,
never the workbook itself.

## Goals

- The steps and pages read and write the current results in `data/history.db`.
- A page never sees half-written results: each write is one transaction.
- Excel and CSV exist only as downloads, built when a button is pressed.
- The existing workbook's results carry over once, with nothing lost; the file is kept as a
  backup.
- The empty `data/equity.db` from the old `database.py` is deleted.

## Non-goals

- No change to scoring, scans, settings, the run history or the watchlist.
- No change to what any page shows.
- The command-line and daily run behave as now.

## Anti-goals

- Losing the current results or the run history during the switch.
- A run failing because a page is reading at the same moment, or the other way round.

## Approaches

1. **Two "current" tables in `history.db`, behind a small store module** (picked). Functions
   take and return the same pandas tables the code uses today, so each step swaps
   `safe_read_excel` / `safe_write_excel` for a store call and otherwise stays as it is.
2. **The latest run's rows in the run history as the current data.** One copy instead of two,
   but every step would be rewritten around runs, and running one step on its own, which edits
   the current data in place, gets awkward. Far more change and risk.
3. **Keep the workbook and harden it.** Writes already swap the file in whole; little to gain,
   and P1.4 stays open.

## Design

### Storage

- Two tables in `data/history.db`: `current_stocks` (one row per stock, the same 31 columns
  the workbook's first sheet has, under the same names) and `current_swings` (the swing
  levels, the same columns as the `Swings` sheet).
- Written so the old table is replaced in full or not at all. pandas `to_sql` commits on its
  own on a plain sqlite3 connection, so the rows go into a temporary table first, and one
  transaction then drops the old table and renames the new one into place. The tables' columns follow the table
  written, as the workbook's did, so new columns need no migration.
- Types that SQLite does not keep are recorded per table in `meta`
  (`current_stocks_types`, `current_swings_types`): which columns are true/false and which are
  dates, so they read back as `bool` and `datetime`. A date column that is entirely empty
  reads back as empty values, as the workbook gave it (float NaN), not as an error.
- The connection uses SQLite's WAL journal, so a page can read while a run writes.

### `src/store.py`

- `has_results() -> bool`: there is a `current_stocks` table with at least one row.
- `read_stocks() -> pd.DataFrame` and `write_stocks(df)`.
- `read_swings() -> pd.DataFrame` (empty with the right columns when there are none) and
  `write_swings(df)`.
- `clear()`: drops both tables and their type records.
- `export_workbook() -> bytes`: an Excel file with every stored stock column (all 31, the
  same as today's workbook) as the first sheet and `Swings` as the second, for downloads. It
  doubles as a full backup. *(builder check, my call)*
- `import_workbook_once()`: if there are no current tables and `processed_data.xlsx` exists,
  copies its first sheet and its swing sheet (`Swings`, else any `Swings_<n>`) in, then
  renames the file to `processed_data.imported.xlsx`. If the copy fails, nothing is kept, the
  file is left where it is and the error logged; the next start tries again. If the copy works
  but the rename fails (Excel has the file open), the copied results are kept, a `meta` record
  notes the import is done, and only the rename is retried at each start; an imported file is
  never copied in twice. *(builder check, my call)*
- Every function takes an optional `db_path`, like `database.py`, defaulting to
  `database.DB_PATH`.

### Who changes

- `pipeline.py`: the nine workbook reads and writes become store calls; "no processed data
  file" checks become `store.has_results()`. The run lock moves beside the database
  (`DATA_DIR / ".run.lock"`).
- `results.load_results()`: reads from the store.
- `history.snapshot()`: unchanged in what it saves; it reads through `load_results()`.
- Today and Stocks pages: "no results yet" checks use `store.has_results()`.
- Settings: **Download all results** offers Excel (stocks and swing levels, from
  `export_workbook()`) and CSV (stocks). **Clear all results** calls `store.clear()`; its text
  says it clears the latest results, not "the workbook".
- `store.import_workbook_once()` runs at the start of every run, inside the run lock (the
  daily run and the command line never go through `app.run_app`), and at app start. The run
  history's own one-time import reads through `load_results()`, so it runs after the store
  import. *(builder check, my call)*
- `app.run_app`: at start, the store import, then the run history import, then deletes
  `data/equity.db` if it holds no rows.
- `config.PROCESS_DATA_FILE_PATH` stays, used only by the one-time import.
- The docstring of `database.py` and the README stop calling the workbook the working copy.

### Tests

- New `tests/test_store.py`: round trip of stocks and swings with bools, dates and missing
  values; a write that fails part-way leaves the old results; the one-time import and its
  rename; a failed copy leaving the file and nothing stored; a failed rename keeping the data
  and retrying only the rename; the import running before a scheduled or command-line run;
  `clear()`; `export_workbook()` opens with both sheets and all columns.
- Tests that patch `PROCESS_DATA_FILE_PATH` today patch the store's database path instead.
  Tests keep their throwaway data folder from `tests/__init__.py`.

## Left to the builder

- Helper names inside `store.py`, and how the type records are encoded.
- Whether test helpers that write sample results move to a shared function.
