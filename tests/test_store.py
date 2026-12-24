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


if __name__ == "__main__":
    unittest.main()
