"""Tests for the database store of the current results (no network)."""

import sqlite3
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import store


def sample_stocks() -> pd.DataFrame:
    return pd.DataFrame({
        "symbol": ["TCS.NS", "ITC.NS"],
        "name": ['5% "net"', "ITC Limited"],
        "current_price": [3500.5, np.nan],
        "volume": [1200, 3400],
        "updated_at": pd.to_datetime(["2026-12-24 16:15:01", "2026-12-23 10:00:00"]),
        "Classic Breakout": [True, False],
        "Classic Breakout Date": [np.nan, np.nan],
        "Signal: Positive ROA": ["pass", None],
        "F-Score": [8.0, 3.0],
    })


def sample_swings() -> pd.DataFrame:
    return pd.DataFrame({
        "symbol": ["TCS.NS", "TCS.NS"],
        "Date": pd.to_datetime(["2026-12-01", "2026-12-10"]),
        "Swing Type": ["swing_high", "swing_low"],
        "Swing Price": [3600.0, 3400.0],
    })


class StoreTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "history.db"


class TestRoundTrip(StoreTest):
    def test_stocks_round_trip(self):
        df = sample_stocks()
        store.write_stocks(df, db_path=self.db)
        back = store.read_stocks(db_path=self.db)
        pd.testing.assert_frame_equal(back, df, check_dtype=True)

    def test_mixed_columns_with_timestamps_and_numpy_values(self):
        df = pd.DataFrame({
            "symbol": ["A.NS", "B.NS", "C.NS"],
            "updated_at": pd.Series([pd.Timestamp("2026-12-24 16:15"), None, pd.Timestamp("2026-12-23")], dtype=object),
            "mixed": pd.Series([np.int64(3), "text", np.float64(1.5)], dtype=object),
            "numbers": pd.Series([np.int64(3), None, 2472.3], dtype=object),  # as gather_equity_info leaves them
        })
        store.write_stocks(df, db_path=self.db)
        back = store.read_stocks(db_path=self.db)
        self.assertEqual(back["updated_at"].tolist()[0], pd.Timestamp("2026-12-24 16:15"))
        self.assertTrue(pd.isna(back["updated_at"].tolist()[1]))
        self.assertEqual(back["mixed"].tolist(), ["3", "text", "1.5"])  # mixed text and numbers: text
        self.assertEqual(back["numbers"].dtype, "float64")
        self.assertEqual(back["numbers"].tolist()[::2], [3.0, 2472.3])

    def test_writing_again_replaces_the_table(self):
        store.write_stocks(sample_stocks(), db_path=self.db)
        smaller = sample_stocks().iloc[:1].drop(columns=["volume"])
        store.write_stocks(smaller, db_path=self.db)
        pd.testing.assert_frame_equal(store.read_stocks(db_path=self.db), smaller)

    def test_swings_round_trip(self):
        store.write_swings(sample_swings(), db_path=self.db)
        pd.testing.assert_frame_equal(store.read_swings(db_path=self.db), sample_swings(), check_dtype=True)

    def test_no_swings_gives_empty_table_with_columns(self):
        swings = store.read_swings(db_path=self.db)
        self.assertTrue(swings.empty)
        self.assertEqual(list(swings.columns), store.SWING_COLUMNS)

    def test_empty_swings_round_trip_keeps_columns(self):
        store.write_swings(pd.DataFrame(columns=store.SWING_COLUMNS), db_path=self.db)
        self.assertEqual(list(store.read_swings(db_path=self.db).columns), store.SWING_COLUMNS)


class TestHasResultsAndClear(StoreTest):
    def test_has_results(self):
        self.assertFalse(store.has_results(db_path=self.db))
        store.write_stocks(sample_stocks(), db_path=self.db)
        self.assertTrue(store.has_results(db_path=self.db))
        store.clear(db_path=self.db)
        self.assertFalse(store.has_results(db_path=self.db))
        self.assertTrue(store.read_stocks(db_path=self.db).empty)

    def test_clear_on_a_new_database(self):
        store.clear(db_path=self.db)
        self.assertFalse(store.has_results(db_path=self.db))

    def test_reading_with_no_results_gives_an_empty_table(self):
        self.assertTrue(store.read_stocks(db_path=self.db).empty)


class TestSafeWrites(StoreTest):
    def test_a_failed_write_keeps_the_old_results(self):
        old = sample_stocks()
        store.write_stocks(old, db_path=self.db)
        with patch.object(store, "_swap_in", side_effect=sqlite3.OperationalError("disk full")):
            with self.assertRaises(sqlite3.OperationalError):
                store.write_stocks(sample_stocks().iloc[:1], db_path=self.db)
        pd.testing.assert_frame_equal(store.read_stocks(db_path=self.db), old)

    def test_reads_work_while_another_connection_holds_a_write(self):
        store.write_stocks(sample_stocks(), db_path=self.db)
        writer = sqlite3.connect(self.db)
        self.addCleanup(writer.close)
        writer.execute("BEGIN IMMEDIATE")
        writer.execute("CREATE TABLE busy (x)")
        self.assertEqual(len(store.read_stocks(db_path=self.db)), 2)
        writer.rollback()


class TestExport(StoreTest):
    def test_export_workbook(self):
        store.write_stocks(sample_stocks(), db_path=self.db)
        store.write_swings(sample_swings(), db_path=self.db)
        with pd.ExcelFile(BytesIO(store.export_workbook(db_path=self.db))) as book:
            self.assertEqual(book.sheet_names, ["Sheet1", "Swings"])
            self.assertEqual(list(pd.read_excel(book, sheet_name=0).columns), list(sample_stocks().columns))
            self.assertEqual(len(pd.read_excel(book, sheet_name="Swings")), 2)


def write_workbook(path: Path, sheets: dict) -> None:
    with pd.ExcelWriter(path, engine="openpyxl") as writer:
        for name, df in sheets.items():
            df.to_excel(writer, sheet_name=name, index=False)


class TestImportWorkbook(StoreTest):
    def setUp(self):
        super().setUp()
        self.book = self.folder / "processed_data.xlsx"
        self.backup = self.folder / "processed_data.imported.xlsx"

    def run_import(self):
        store.import_workbook_once(workbook=self.book, db_path=self.db)

    def test_import_copies_and_renames(self):
        stale = sample_swings().iloc[:1].assign(**{"Swing Price": [1.0]})
        write_workbook(self.book, {"Sheet1": sample_stocks(), "Swings_5": stale, "Swings": sample_swings()})
        self.run_import()
        stocks = store.read_stocks(db_path=self.db)
        self.assertEqual(stocks["symbol"].tolist(), ["TCS.NS", "ITC.NS"])
        self.assertEqual(stocks["Classic Breakout"].tolist(), [True, False])
        self.assertEqual(store.read_swings(db_path=self.db)["Swing Price"].tolist(), [3600.0, 3400.0])
        self.assertFalse(self.book.exists())
        self.assertTrue(self.backup.exists())

    def test_import_takes_swings_n_when_there_is_no_swings_sheet(self):
        write_workbook(self.book, {"Sheet1": sample_stocks(), "Swings_5": sample_swings()})
        self.run_import()
        self.assertEqual(len(store.read_swings(db_path=self.db)), 2)

    def test_a_workbook_with_no_swing_sheet(self):
        write_workbook(self.book, {"Sheet1": sample_stocks()})
        self.run_import()
        self.assertTrue(store.has_results(db_path=self.db))
        self.assertTrue(store.read_swings(db_path=self.db).empty)

    def test_a_failed_copy_keeps_nothing_and_leaves_the_file(self):
        self.book.write_bytes(b"not a workbook")
        self.run_import()
        self.assertFalse(store.has_results(db_path=self.db))
        self.assertEqual(self.book.read_bytes(), b"not a workbook")
        self.assertFalse(self.backup.exists())

    def test_a_failed_copy_says_the_file_is_left_in_place(self):
        self.book.write_bytes(b"not a workbook")
        with self.assertLogs("src.store", level="ERROR") as logs:
            self.run_import()
        message = " ".join(logs.output)
        self.assertIn("left in place", message)
        self.assertNotIn("try again", message)

    def test_a_failed_rename_keeps_the_data_and_retries_only_the_rename(self):
        write_workbook(self.book, {"Sheet1": sample_stocks(), "Swings": sample_swings()})
        real_rename = Path.rename
        calls = {"n": 0}

        def rename_once_fails(path, target):
            calls["n"] += 1
            if calls["n"] == 1:
                raise PermissionError("open in Excel")
            return real_rename(path, target)

        with patch.object(Path, "rename", rename_once_fails):
            self.run_import()
            self.assertTrue(store.has_results(db_path=self.db))
            self.assertTrue(self.book.exists())
            with patch.object(store, "write_stocks", side_effect=AssertionError("copied twice")):
                self.run_import()
        self.assertFalse(self.book.exists())
        self.assertTrue(self.backup.exists())

    def test_nothing_to_import(self):
        self.run_import()
        self.assertFalse(store.has_results(db_path=self.db))

    def test_import_skips_when_results_exist(self):
        store.write_stocks(sample_stocks().iloc[:1], db_path=self.db)
        write_workbook(self.book, {"Sheet1": sample_stocks()})
        self.run_import()
        self.assertEqual(len(store.read_stocks(db_path=self.db)), 1)
        self.assertTrue(self.book.exists(), "a workbook that was not imported is left alone")

    def test_an_older_backup_is_not_overwritten(self):
        self.backup.write_bytes(b"older backup")
        write_workbook(self.book, {"Sheet1": sample_stocks()})
        self.run_import()
        self.assertEqual(self.backup.read_bytes(), b"older backup")
        self.assertFalse(self.book.exists())
        self.assertEqual(len(list(self.folder.glob("processed_data.imported*.xlsx"))), 2)


class TestRunsImportFirst(StoreTest):
    def test_a_run_imports_the_workbook_before_it_starts(self):
        from src import config, database, history

        book = self.folder / "processed_data.xlsx"
        write_workbook(book, {"Sheet1": sample_stocks()})
        seen = {}
        with patch.object(database, "DB_PATH", self.db), patch.object(config, "PROCESS_DATA_FILE_PATH", book):
            with history.recorded_run("F-Scores", "schedule") as run:
                seen["had_results"] = store.has_results()
                run["summary"] = "test"
        self.assertTrue(seen["had_results"])
        self.assertFalse(book.exists())


class TestOldDatabase(StoreTest):
    def make(self, rows: int) -> Path:
        path = self.folder / "equity.db"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE processed_data (symbol TEXT)")
        conn.execute("CREATE TABLE swings (symbol TEXT)")
        conn.executemany("INSERT INTO processed_data VALUES (?)", [("A",)] * rows)
        conn.commit()
        conn.close()
        return path

    def test_an_empty_old_database_is_removed(self):
        path = self.make(0)
        self.assertTrue(store.remove_empty_old_database(path))
        self.assertFalse(path.exists())

    def test_one_with_rows_is_kept(self):
        path = self.make(1)
        self.assertFalse(store.remove_empty_old_database(path))
        self.assertTrue(path.exists())

    def test_none_there(self):
        self.assertFalse(store.remove_empty_old_database(self.folder / "equity.db"))


if __name__ == "__main__":
    unittest.main()


class TestSettingsResults(StoreTest):
    def setUp(self):
        super().setUp()
        from src import database
        p = patch.object(database, "DB_PATH", self.db)
        p.start()
        self.addCleanup(p.stop)

    def test_downloads_need_results(self):
        from src.pages import settings as page
        with self.assertRaisesRegex(ValueError, "No results yet"):
            page.all_results_file("xlsx")

    def test_excel_download_is_the_full_export(self):
        from src.pages import settings as page
        store.write_stocks(sample_stocks(), db_path=self.db)
        store.write_swings(sample_swings(), db_path=self.db)
        data, name = page.all_results_file("xlsx")
        self.assertTrue(name.startswith("equity_results_") and name.endswith(".xlsx"))
        # Compare the sheets, not the bytes: an Excel file also stores the time it was made.
        got = pd.read_excel(BytesIO(data), sheet_name=None)
        want = pd.read_excel(BytesIO(store.export_workbook(db_path=self.db)), sheet_name=None)
        self.assertEqual(list(got), list(want))
        for sheet, frame in want.items():
            self.assertFalse(frame.empty, sheet)
            pd.testing.assert_frame_equal(got[sheet], frame)

    def test_csv_download_has_the_stocks(self):
        from src.pages import settings as page
        store.write_stocks(sample_stocks(), db_path=self.db)
        data, name = page.all_results_file("csv")
        self.assertTrue(name.endswith(".csv"))
        self.assertEqual(pd.read_csv(BytesIO(data))["symbol"].tolist(), ["TCS.NS", "ITC.NS"])

    def test_clear_results(self):
        from src.pages import settings as page
        store.write_stocks(sample_stocks(), db_path=self.db)
        page.clear_results()
        self.assertFalse(store.has_results(db_path=self.db))
        self.assertNotIn("workbook", page.CLEAR_TEXT)
        self.assertIn("This clears the latest results.", page.CLEAR_TEXT)

    def test_clear_waits_for_a_run(self):
        from src import runner
        from src.pages import settings as page
        store.write_stocks(sample_stocks(), db_path=self.db)
        with patch.object(runner, "get_state", return_value=runner.RunState(running=True)):
            with self.assertRaisesRegex(RuntimeError, "Wait for the analysis"):
                page.clear_results()
        self.assertTrue(store.has_results(db_path=self.db))


class TestWholeTableOrOld(StoreTest):
    """A write swaps the whole table in one go, and a read never mixes two versions."""

    def traced(self, on_statement, skip=0):
        """Patch the store's connections: ``on_statement(sql)`` runs before each statement of one of them.

        ``skip`` passes over that many connections first. An error inside ``on_statement`` is
        swallowed by SQLite, so a reader that fails there simply records nothing.
        """
        from contextlib import contextmanager

        from src import database
        real = database.get_connection
        opened = {"n": 0}

        @contextmanager
        def connection(db_path=None):
            with real(db_path) as conn:
                opened["n"] += 1
                if opened["n"] == skip + 1:
                    conn.set_trace_callback(on_statement)
                yield conn
        return patch.object(database, "get_connection", connection)

    def test_reader_never_sees_the_gap_between_drop_and_rename(self):
        store.write_stocks(pd.DataFrame({"symbol": ["OLD.NS"]}), db_path=self.db)
        seen = []

        def mid_swap(sql):
            if sql.lstrip().upper().startswith("ALTER TABLE"):
                seen.append((store.has_results(db_path=self.db), store.read_stocks(db_path=self.db)["symbol"].tolist()))
        with self.traced(mid_swap, skip=1):  # the first connection writes the side table
            store.write_stocks(pd.DataFrame({"symbol": ["NEW.NS"]}), db_path=self.db)
        self.assertEqual(seen, [(True, ["OLD.NS"])])
        self.assertEqual(store.read_stocks(db_path=self.db)["symbol"].tolist(), ["NEW.NS"])

    def test_a_failure_after_the_drop_keeps_the_old_results(self):
        store.write_stocks(pd.DataFrame({"symbol": ["OLD.NS"], "n": [1]}), db_path=self.db)
        with patch.object(store.json, "dumps", side_effect=ValueError("boom")):
            with self.assertRaises(ValueError):
                store.write_stocks(pd.DataFrame({"symbol": ["NEW.NS"], "n": [2]}), db_path=self.db)
        back = store.read_stocks(db_path=self.db)
        self.assertEqual(back["symbol"].tolist(), ["OLD.NS"])
        self.assertEqual(back["n"].tolist(), [1])

    def test_a_read_uses_one_version_of_table_and_types(self):
        store.write_stocks(pd.DataFrame({"symbol": ["A.NS", "B.NS"], "x": ["a", "b"]}), db_path=self.db)
        fired = []

        def between(sql):
            if "FROM meta" in sql and not fired:
                fired.append(1)
                store.write_stocks(pd.DataFrame({"symbol": ["A.NS", "B.NS"], "x": [1, 2]}), db_path=self.db)
        with self.traced(between):
            back = store.read_stocks(db_path=self.db)
        self.assertEqual(fired, [1])
        self.assertEqual(back["x"].tolist(), ["a", "b"])


class TestAppStart(unittest.TestCase):
    def test_app_start_leaves_the_copy_to_a_run_in_progress(self):
        import app as equity_app
        from src import pipeline
        with patch.object(pipeline, "run_lock_held", return_value=True), \
                patch.object(store, "import_workbook_once") as copy_in, \
                patch.object(equity_app.history, "import_workbook_once") as history_in, \
                patch.object(store, "remove_empty_old_database") as old_db:
            equity_app.start_up()
        copy_in.assert_not_called()
        history_in.assert_not_called()
        old_db.assert_called_once()

    def test_app_start_copies_the_workbook_in_when_no_run_is_going(self):
        import app as equity_app
        from src import pipeline
        with patch.object(pipeline, "run_lock_held", return_value=False), \
                patch.object(store, "import_workbook_once") as copy_in, \
                patch.object(equity_app.history, "import_workbook_once") as history_in, \
                patch.object(store, "remove_empty_old_database"):
            equity_app.start_up()
        copy_in.assert_called_once()
        history_in.assert_called_once()
