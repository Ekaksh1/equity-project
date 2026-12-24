"""Tests for background runs, the run lock, safe saves and results shaping (no network)."""

import json
import tempfile
import threading
import unittest
from io import BytesIO
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import pipeline, results, runner, utils
from src.models import EquityTicker
from src.pages import stocks as stocks_page
from src.utils import FileHandlingError, safe_read_excel, safe_write_excel

SCORE = "F-Score"


class WorkbookTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.xlsx = self.folder / "p.xlsx"
        for module in (pipeline, results):
            patcher = patch.object(module, "PROCESS_DATA_FILE_PATH", self.xlsx)
            patcher.start()
            self.addCleanup(patcher.stop)


class TestRunner(WorkbookTest):
    def test_runs_in_background_and_reports_progress(self):
        safe_write_excel(pd.DataFrame({"symbol": ["A.NS", "B.NS"]}), self.xlsx)
        release, reached = threading.Event(), threading.Event()

        def history(ticker, years_ago=1):
            if ticker.symbol == "B.NS":
                reached.set()
                release.wait(10)
            return pd.DataFrame()

        with patch.object(EquityTicker, "get_historical_data", history):
            self.assertTrue(runner.start(3))
            try:
                self.assertTrue(reached.wait(10))
                state = runner.get_state()
                self.assertTrue(state.running)
                self.assertEqual((state.done, state.total, state.symbol), (1, 2, "B.NS"))
                self.assertFalse(runner.start(3), "a second run must be refused")
            finally:
                release.set()
            state = runner.wait()
        self.assertFalse(state.running)
        self.assertEqual((state.error, state.summary), ("", "0 records"))

    def test_error_is_reported(self):
        runner.start(1)
        self.assertIn("No processed data file", runner.wait().error)

    def test_lock_blocks_a_second_run_then_frees(self):
        with pipeline._exclusive_run():
            with self.assertRaises(pipeline.RunInProgressError):
                pipeline.run_step(3)
        with self.assertRaises(FileNotFoundError):  # lock is free again, so it gets further
            pipeline.run_step(3)


class TestEmptyScansClearOldResults(WorkbookTest):
    def test_breakouts(self):
        safe_write_excel(pd.DataFrame({"symbol": ["A.NS"], SCORE: [1], "Classic Breakout": [True]}), self.xlsx)
        self.assertEqual(pipeline.scan_breakouts(), 0)
        self.assertEqual(safe_read_excel(self.xlsx)["Classic Breakout"].tolist(), [False])

    def test_swings(self):
        safe_write_excel(pd.DataFrame({"symbol": ["A.NS"]}), self.xlsx)
        safe_write_excel(pd.DataFrame({"symbol": ["A.NS"], "Swing Price": [1.0]}), self.xlsx, sheet_name="Swings")
        with patch.object(EquityTicker, "get_historical_data", lambda self, years_ago=1: pd.DataFrame()):
            pipeline.scan_swings()
        self.assertTrue(safe_read_excel(self.xlsx, sheet_name="Swings").empty)

    def test_swings_replace_older_swing_sheets(self):
        safe_write_excel(pd.DataFrame({"symbol": ["A.NS"]}), self.xlsx)
        for old in ("Swings_5", "Swings_2"):
            safe_write_excel(pd.DataFrame({"Swing Price": [1.0]}), self.xlsx, sheet_name=old)
        safe_write_excel(pd.DataFrame({"note": ["keep me"]}), self.xlsx, sheet_name="Notes")
        with patch.object(EquityTicker, "get_historical_data", lambda self, years_ago=1: pd.DataFrame()):
            pipeline.scan_swings()
        with pd.ExcelFile(self.xlsx) as book:
            self.assertEqual(book.sheet_names, ["Sheet1", "Notes", "Swings"])
        self.assertEqual(safe_read_excel(self.xlsx)["symbol"].tolist(), ["A.NS"])


class TestSafeSave(WorkbookTest):
    def test_locked_file_is_left_intact_with_a_clear_error(self):
        safe_write_excel(pd.DataFrame({"a": [1]}), self.xlsx)
        with patch.object(utils.os, "replace", side_effect=PermissionError), patch.object(utils.time, "sleep"):
            with self.assertRaisesRegex(FileHandlingError, "Close it in Excel"):
                safe_write_excel(pd.DataFrame({"a": [2]}), self.xlsx)
        self.assertEqual(safe_read_excel(self.xlsx)["a"].tolist(), [1])
        self.assertEqual([p.name for p in self.folder.iterdir()], ["p.xlsx"])


class TestResults(WorkbookTest):
    def setUp(self):
        super().setUp()
        safe_write_excel(pd.DataFrame({
            "symbol": ["TCS.NS", "HDFCBANK.NS", "NEW.NS"],
            "name": ["Tata Consultancy", "HDFC Bank", None],
            "sector": ["Technology", "Financial Services", None],
            "market_capitalization": [9.0e12, 1.3e13, None],
            "current_price": [2540.0, 876.0, None],
            SCORE: [5, None, None],
            "Classic Breakout": [False, True, None],
            "Classic Breakout Date": [None, pd.Timestamp("2026-12-21"), None],
            "Signal: Positive ROA": ["pass", None, None],
            "Signal Details": [json.dumps({"Positive ROA": "27.0%"}), None, None],
        }), self.xlsx)
        safe_write_excel(pd.DataFrame({
            "symbol": ["TCS.NS"] * 4, "Date": ["2026-10-01 00:00:00+05:30"] * 4,
            "Swing Type": ["swing_low", "swing_low", "swing_high", "swing_high"], "Swing Price": [2300, 2400, 2700, 2900],
        }), self.xlsx, sheet_name="Swings_5")
        self.df, self.swings = results.load_results()

    def _symbols(self, **filters):
        return results.filter_results(self.df, **filters)["symbol"].tolist()

    def test_nearest_levels(self):
        tcs = self.df.iloc[0]
        self.assertEqual((tcs["support"], tcs["resistance"]), (2400, 2700))

    def test_filters(self):
        self.assertEqual(len(self._symbols()), 3)
        self.assertEqual(self._symbols(query=" tata "), ["TCS.NS"])
        self.assertEqual(self._symbols(query="hdfc"), ["HDFCBANK.NS"])
        self.assertEqual(self._symbols(query="("), [])  # not treated as a pattern
        self.assertEqual(self._symbols(query=None, sector="Technology"), ["TCS.NS"])
        self.assertEqual(self._symbols(breakouts_only=True), ["HDFCBANK.NS"])
        self.assertEqual(self._symbols(min_score=5), ["TCS.NS"])
        self.assertEqual(self._symbols(min_score=6), [])

    def test_rows_are_valid_json_with_sortable_numbers(self):
        rows = results.table_rows(self.df)
        json.dumps(rows, allow_nan=False)
        self.assertEqual((rows[0]["score"], rows[0]["breakout"]), (5, None))
        self.assertEqual((rows[1]["score"], rows[1]["breakout"]), (None, "2026-12-21"))
        self.assertIsNone(rows[2]["price"])

    def test_day_change(self):
        self.assertAlmostEqual(results.day_change(102.4, 100), 0.024)
        self.assertIsNone(results.day_change(None, 100))
        self.assertIsNone(results.day_change(100, float("nan")))
        self.assertIsNone(results.day_change(100, 0))

    def test_rows_without_previous_close_have_no_day_change(self):
        # The fixture workbook predates the previous_close column.
        self.assertIn("previous_close", self.df.columns)
        rows = results.table_rows(self.df)
        self.assertEqual([r["day"] for r in rows], [None, None, None])

    def test_rows_have_day_change_and_breakout_date(self):
        df = self.df.copy()
        df["previous_close"] = [2500.0, 880.0, None]
        rows = results.table_rows(df)
        self.assertEqual(rows[0]["day"], 1.6)
        self.assertEqual(rows[1]["day"], -0.45)
        self.assertEqual((rows[0]["breakout_date"], rows[1]["breakout_date"]), (None, "2026-12-21"))
        json.dumps(rows, allow_nan=False)

    def test_signals_and_download(self):
        rows = results.signal_rows(self.df.iloc[0])
        self.assertEqual(rows[0], ("Positive ROA", "pass", "27.0%"))
        self.assertEqual(len(rows), 9)
        self.assertEqual(results.signal_rows(self.df.iloc[1]), [])
        self.assertNotIn("Signal Details", results.download_frame(self.df))

    def test_chart_is_valid_json(self):
        idx = pd.date_range("2026-09-01", periods=60, freq="D", tz="Asia/Kolkata")
        hist = pd.DataFrame({"Close": range(60), "Volume": 1000}, index=idx, dtype=float)
        chart = results.chart_options(hist, self.swings, 2400, float("nan"))
        json.dumps(chart, allow_nan=False)
        by_name = {s["name"]: s for s in chart["series"]}
        self.assertEqual(len(by_name["Price"]["markLine"]["data"]), 1)  # no resistance line
        self.assertIsNone(by_name["SMA 50"]["data"][48])
        self.assertEqual(by_name["SMA 50"]["data"][49], 24.5)
        self.assertEqual(by_name["Swing low"]["data"][0], ["2026-10-01", 2300.0])

    def test_download_files_open_and_leave_out_internal_columns(self):
        with patch.object(stocks_page.ui, "download") as download:
            stocks_page._download(self.df, "csv")
            stocks_page._download(self.df, "excel")
        (csv, csv_name), (xlsx, xlsx_name) = (call.args for call in download.call_args_list)
        self.assertTrue(csv_name.endswith(".csv") and xlsx_name.endswith(".xlsx"))
        for frame in (pd.read_csv(BytesIO(csv)), pd.read_excel(BytesIO(xlsx))):
            self.assertEqual(len(frame), 3)
            self.assertNotIn("Signal Details", frame)



class TestSummaries(unittest.TestCase):
    def test_one_bar_per_score_from_0_to_9_skipping_unscored(self):
        df = pd.DataFrame({SCORE: [0, 4, 4, 7, 9, None]})
        bands, counts = results.score_distribution(df)
        self.assertEqual(bands, [str(n) for n in range(10)])
        self.assertEqual(counts, [1, 0, 0, 0, 2, 0, 0, 1, 0, 1])

    def test_sectors_fold_into_other(self):
        sectors = [f"S{i}" for i in range(10) for _ in range(10 - i)] + [None]
        names, counts = results.sector_counts(pd.DataFrame({"sector": sectors}))
        self.assertEqual(len(names), results.MAX_SECTORS)
        self.assertEqual((names[0], counts[0]), ("S0", 10))
        self.assertEqual(names[-1], "Other")
        self.assertEqual(sum(counts), len(sectors))

    def test_signal_counts_ignore_unknown(self):
        df = pd.DataFrame({"Signal: Positive ROA": ["pass", "fail", "unknown", None]})
        counts = dict((name, (passed, known)) for name, passed, known in results.signal_pass_counts(df))
        self.assertEqual(counts["Positive ROA"], (1, 2))
        self.assertEqual(counts["Rising ROA"], (0, 0))
        self.assertEqual(len(counts), 9)

    def test_bar_options_are_valid_json(self):
        options = results.bar_options(["a", "b"], [1, 2], ["1", "2"], ["a: 1", "b: 2"], horizontal=True, max_value=100)
        json.dumps(options, allow_nan=False)
        self.assertEqual(options["xAxis"]["max"], 100)
        self.assertEqual(options["series"][0]["data"][1], {"value": 2, "label": {"formatter": "2"}, "tooltipText": "b: 2"})


if __name__ == "__main__":
    unittest.main()
