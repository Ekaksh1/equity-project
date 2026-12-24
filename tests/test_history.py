"""Tests for the run history database (no network)."""

import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import database, history, pipeline, results
from src.config import DATA_DIR
from src.models import EquityTicker
from src.utils import safe_write_excel

WEIGHTED = "Weighted F-Score"


class HistoryTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "history.db"
        self.xlsx = self.folder / "processed_data.xlsx"
        patches = [patch.object(database, "DB_PATH", self.db)]
        patches += [patch.object(m, "PROCESS_DATA_FILE_PATH", self.xlsx) for m in (pipeline, results, history)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def write_workbook(self, score=57.5, standard=5):
        safe_write_excel(pd.DataFrame({
            "symbol": ["TCS.NS", "HDFCBANK.NS"], "name": ["TCS", "HDFC Bank"], "current_price": [2500.0, 870.0],
            "F-Score": [standard, None], WEIGHTED: [score, None], "F-Score Status": ["5 of 9 passed", "Not applicable (bank, insurer or lender)"],
            "Signal: Positive ROA": ["pass", None], "Signal Details": [json.dumps({"Positive ROA": "27.0%"}), None],
            "Classic Breakout": [False, True], "Classic Breakout Date": [None, pd.Timestamp("2026-12-22")],
        }), self.xlsx)
        safe_write_excel(pd.DataFrame({
            "symbol": ["TCS.NS", "TCS.NS"], "Date": ["2026-10-01 00:00:00+05:30"] * 2,
            "Swing Type": ["swing_low", "swing_low"], "Swing Price": [2400.0, 2400.0],
        }), self.xlsx, sheet_name="Swings_5")

    def runs(self):
        return database.recent_runs()


class TestDatabase(HistoryTest):
    def test_default_path_is_under_data_dir(self):
        with patch.object(database, "DB_PATH", DATA_DIR / "history.db"):
            self.assertEqual(database.DB_PATH.parent, DATA_DIR)

    def test_run_is_saved_with_stocks_and_unique_swings(self):
        run_id = database.start_run("Full analysis", "dashboard", settings={"F1_THRESHOLD": 30})
        swing = {"symbol": "TCS.NS", "date": "2026-10-01", "swing_type": "swing_low", "price": 2400.0}
        database.finish_run(run_id, "finished", summary="ok", failures={"BAD.NS": "no data"},
                            stocks=[{"symbol": "TCS.NS", "f_score": 57.5}], swings=[swing, swing])
        run = self.runs().iloc[0]
        self.assertEqual((run["status"], run["stocks"], run["scored"]), ("finished", 1, 1))
        self.assertEqual(json.loads(run["failures"]), {"BAD.NS": "no data"})
        with database.get_connection(self.db) as conn:
            self.assertEqual(conn.execute("SELECT COUNT(*) FROM run_swings").fetchone()[0], 1)

    def test_a_run_left_running_is_marked_interrupted(self):
        first = database.start_run("Full analysis", "dashboard")
        database.start_run("Full analysis", "dashboard")
        statuses = dict(zip(self.runs()["id"], self.runs()["status"]))
        self.assertEqual(statuses[first], "interrupted")

    def test_newer_schema_is_refused(self):
        database.init_schema()
        with sqlite3.connect(self.db) as conn:
            conn.execute("UPDATE meta SET value = '99' WHERE key = 'schema_version'")
        conn.close()
        with self.assertRaisesRegex(RuntimeError, "newer version"):
            database.init_schema()


class TestRecordedRuns(HistoryTest):
    def test_each_run_keeps_its_own_results(self):
        self.write_workbook(score=57.5)
        no_prices = patch.object(EquityTicker, "get_historical_data", lambda self, years_ago=1: pd.DataFrame())
        with no_prices:
            pipeline.run_step(2, source="dashboard")
        self.write_workbook(score=62.5, standard=6)
        with no_prices:
            pipeline.run_step(2)
        runs = self.runs()
        # Newest first: the second scan, the first scan, then the workbook imported before it.
        self.assertEqual(runs["kind"].tolist(), ["Breakouts", "Breakouts", "Imported"])
        self.assertEqual(runs["source"].tolist(), ["command line", "dashboard", "workbook"])
        self.assertEqual(runs["status"].tolist(), ["finished"] * 3)
        tcs = database.stock_history("TCS.NS")
        self.assertEqual(tcs["f_score"].tolist(), [57.5, 57.5, 62.5])  # weighted, kept for comparison
        self.assertEqual(tcs["standard_score"].tolist(), [5, 5, 6])
        self.assertEqual(json.loads(tcs["signals"].iloc[-1])["Positive ROA"], "pass")
        self.assertEqual(json.loads(tcs["signal_details"].iloc[-1]), {"Positive ROA": "27.0%"})
        bank = database.stock_history("HDFCBANK.NS").iloc[-1]
        self.assertIsNone(bank["signals"])
        self.assertEqual(bank["breakout"], 0)  # the scan found none this time
        self.assertEqual(bank["support"], None)

    def test_failed_run_is_saved_without_results(self):
        with self.assertRaises(FileNotFoundError):
            pipeline.run_step(1)
        run = self.runs().iloc[0]
        self.assertEqual((run["kind"], run["status"], run["stocks"]), ("F-Scores", "failed", 0))
        self.assertIn("No processed data file", run["error"])

    def test_failures_are_kept_when_a_full_run_fails(self):
        csv = self.folder / "symbols.csv"
        csv.write_text("SYMBOL\nNOPE\n", encoding="utf-8")

        def fail(symbol, **kwargs):
            raise ValueError("no such stock")

        with patch.object(pipeline, "EquityTicker", side_effect=fail), \
                patch.object(pipeline, "set_uploaded_file_path"):
            with self.assertRaises(RuntimeError):
                pipeline.run_full_pipeline(csv)
        run = self.runs().iloc[0]
        self.assertEqual(run["status"], "failed")
        self.assertEqual(json.loads(run["failures"]), {"NOPE.NS": "no such stock"})

    def test_history_problems_never_stop_the_analysis(self):
        self.write_workbook()
        with patch.object(database, "start_run", side_effect=sqlite3.OperationalError("disk I/O error")), \
                patch.object(EquityTicker, "get_historical_data", lambda self, years_ago=1: pd.DataFrame()):
            self.assertEqual(pipeline.run_step(2), 0)

    def test_workbook_is_imported_once(self):
        history.import_workbook_once()  # no workbook yet: nothing to import
        self.assertEqual(database.count_runs(), 0)
        self.write_workbook()
        history.import_workbook_once()
        history.import_workbook_once()
        runs = self.runs()
        self.assertEqual(runs["kind"].tolist(), ["Imported"])
        self.assertEqual(runs["stocks"].tolist(), [2])

    def test_unreadable_workbook_leaves_no_run(self):
        self.xlsx.write_text("not a workbook", encoding="utf-8")
        with self.assertRaises(Exception):  # noqa: B017 - any error will do
            history.import_workbook_once()
        self.assertEqual(database.count_runs(), 0)

    def test_run_rows(self):
        run_id = database.start_run("Full analysis", "dashboard", started_at="2026-12-22T10:00:00")
        database.finish_run(run_id, "finished", failures={"A.NS": "x"}, finished_at="2026-12-22T10:01:05",
                            stocks=[{"symbol": "TCS.NS", "f_score": 50, "breakout": 1}])
        row = history.run_rows()[0]
        self.assertEqual(row["started"], "22 Dec 2026, 10:00")
        self.assertEqual((row["took"], row["stocks"], row["breakouts"], row["failed"]), ("1 min 5 s", 1, 1, 1))
        self.assertEqual(row["status"], "Finished")

    def test_cut_off_run_without_error_reads_plainly(self):
        done = database.start_run("Full analysis", "dashboard", started_at="2026-12-22T09:00:00")
        database.finish_run(done, "finished", finished_at="2026-12-22T09:01:00")
        database.start_run("Full analysis", "dashboard", started_at="2026-12-22T10:00:00")
        database.start_run("Full analysis", "dashboard", started_at="2026-12-22T11:00:00")  # marks the second cut off
        statuses = [row["status"] for row in history.run_rows()]
        self.assertEqual(statuses[1:], ["Interrupted", "Finished"])


if __name__ == "__main__":
    unittest.main()


class TestStandardScoreBackfill(unittest.TestCase):
    """Runs saved before the 0-9 score get it from their saved checks when the database opens."""

    def test_old_rows_get_their_number_of_passes(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "history.db"
            old = sqlite3.connect(db)
            old.executescript("""
                CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
                INSERT INTO meta VALUES ('schema_version', '3');
                CREATE TABLE runs (id INTEGER PRIMARY KEY, started_at TEXT NOT NULL, finished_at TEXT, kind TEXT NOT NULL,
                    source TEXT NOT NULL, status TEXT NOT NULL, symbols_file TEXT, settings TEXT, failures TEXT,
                    summary TEXT, error TEXT);
                CREATE TABLE run_stocks (run_id INTEGER NOT NULL, symbol TEXT NOT NULL, name TEXT, f_score REAL,
                    f_score_status TEXT, signals TEXT, breakout INTEGER NOT NULL DEFAULT 0, PRIMARY KEY (run_id, symbol));
                INSERT INTO runs VALUES (1, '2026-12-22T16:15:00', '2026-12-22T16:20:00', 'Full analysis', 'schedule',
                    'finished', NULL, NULL, '{}', NULL, NULL);
            """)
            checks = json.dumps({"Positive ROA": "pass", "Rising ROA": "pass", "No new shares": "fail",
                                 "Higher gross margin": "unknown"})
            old.executemany("INSERT INTO run_stocks (run_id, symbol, f_score, signals) VALUES (1, ?, ?, ?)",
                            [("TCS.NS", 57.5, checks), ("BANK.NS", None, None), ("ODD.NS", 40.0, None)])
            old.commit()
            old.close()
            stocks = database.run_stocks(1, db_path=db).set_index("symbol")["standard_score"]
        self.assertEqual(stocks["TCS.NS"], 2)
        self.assertTrue(pd.isna(stocks["BANK.NS"]))
        self.assertTrue(pd.isna(stocks["ODD.NS"]))  # a score without its checks cannot be converted
