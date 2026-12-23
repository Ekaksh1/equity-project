"""Tests for the watchlist (no network)."""

import sqlite3
import tempfile
import time
import unittest
from contextlib import closing
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import database
from src.results import filter_results, table_rows, watchlist_rows


class TestWatchlistStore(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(database, "DB_PATH", self.db)
        p.start()
        self.addCleanup(p.stop)

    def test_watch_note_and_unwatch(self):
        database.watch("TCS.NS", "  Strong cash flow  ")
        database.watch("INFY.NS")
        self.assertEqual(database.watched_symbols(), {"TCS.NS", "INFY.NS"})
        first = database.watchlist().set_index("symbol").loc["TCS.NS"]
        self.assertEqual(first["note"], "Strong cash flow")

        time.sleep(1.1)  # timestamps have one-second steps
        database.watch("TCS.NS", "Waiting for a breakout")
        again = database.watchlist().set_index("symbol").loc["TCS.NS"]
        self.assertEqual(again["note"], "Waiting for a breakout")
        self.assertEqual(again["added_at"], first["added_at"])  # still starred since the first time
        self.assertGreater(again["updated_at"], first["updated_at"])

        database.unwatch("TCS.NS")
        database.unwatch("NOPE.NS")  # not watched: nothing happens
        self.assertEqual(database.watched_symbols(), {"INFY.NS"})

    def test_an_older_history_file_gains_the_watchlist(self):
        with closing(sqlite3.connect(self.db)) as conn, conn:
            conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT)")
            conn.execute("INSERT INTO meta VALUES ('schema_version', '2')")
        database.watch("TCS.NS")
        with closing(sqlite3.connect(self.db)) as conn:
            self.assertEqual(conn.execute("SELECT value FROM meta").fetchone()[0], str(database.SCHEMA_VERSION))
        self.assertEqual(database.watched_symbols(), {"TCS.NS"})


class TestWatchedResults(unittest.TestCase):
    def setUp(self):
        self.df = pd.DataFrame({
            "symbol": ["TCS.NS", "INFY.NS", "ITC.NS"], "name": ["TCS", "Infosys", "ITC"],
            "sector": ["Technology", "Technology", "Consumer"], "current_price": [2500.0, 1100.0, 400.0],
            "Piotroski F1 Score": [60.0, None, 45.0], "F-Score Status": ["Scored", None, "Scored"],
            "breakout": [True, False, False], "Classic Breakout Date": ["2026-12-22", None, None],
            "pe_ratio": [20.0, 15.0, 25.0], "support": [None] * 3, "resistance": [None] * 3,
            "market_capitalization": [1e13, 5e12, 4e12],
        })

    def test_filter_and_star(self):
        self.assertEqual(list(filter_results(self.df, watched={"ITC.NS"})["symbol"]), ["ITC.NS"])
        self.assertEqual(len(filter_results(self.df, watched=None)), 3)
        rows = table_rows(self.df, {"INFY.NS"})
        self.assertEqual([r["watched"] for r in rows], [0, 1, 0])

    def test_watchlist_rows_show_latest_results_and_missing_stocks(self):
        saved = pd.DataFrame({"symbol": ["TCS.NS", "GONE.NS"], "note": ["Cash flow", ""]})
        tcs, gone = watchlist_rows(saved, self.df)
        self.assertEqual((tcs["price"], tcs["score"], tcs["breakout"], tcs["note"]), ("₹2,500.00", "60", True, "Cash flow"))
        self.assertFalse(gone["listed"])
        self.assertIsNone(gone["price"])
        self.assertTrue(watchlist_rows(saved, None)[0]["symbol"] == "TCS.NS")


if __name__ == "__main__":
    unittest.main()
