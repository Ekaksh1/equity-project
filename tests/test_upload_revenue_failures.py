"""Regression tests for CSV upload, revenue row names and failed downloads (no network)."""

import asyncio
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.events import UploadEventArguments

from src import pipeline, stock_lists
from src.models import FundamentalAnalysis
from src.pages import settings as ui
from src.utils import safe_read_csv
from tests.helpers import (
    read_results,
    temp_store,
    write_results,
)


class TestUpload(unittest.TestCase):
    def _upload(self, folder: str, name: str, content: bytes):
        event = UploadEventArguments(
            sender=MagicMock(), client=MagicMock(), file=SmallFileUpload(name, "text/csv", content)
        )
        dialog = MagicMock()
        with patch.object(ui, "ui") as fake_ui, patch.object(stock_lists, "FILE_DIR", Path(folder)), \
                patch.object(stock_lists, "set_uploaded_file_path") as set_path:
            asyncio.run(ui._handle_upload(event, dialog))
        return fake_ui.notify.call_args, set_path, dialog

    def test_valid_csv_is_saved_and_selected(self):
        with tempfile.TemporaryDirectory() as tmp:
            notify, set_path, dialog = self._upload(tmp, "My List.CSV", b"symbol\nreliance\nTCS.NS\nTCS\n")
            self.assertEqual(notify.kwargs["color"], "positive", notify)
            saved = set_path.call_args.args[0]
            self.assertEqual(safe_read_csv(saved)["SYMBOL"].tolist(), ["RELIANCE.NS", "TCS.NS"])
            dialog.close.assert_called_once()

    def test_bad_files_are_rejected_and_not_kept(self):
        for name, content in (("a.csv", b""), ("a.txt", b"SYMBOL\nTCS\n"), ("a.csv", b"NAME\nTCS\n")):
            with self.subTest(name=name, content=content), tempfile.TemporaryDirectory() as tmp:
                notify, set_path, _ = self._upload(tmp, name, content)
                self.assertEqual(notify.kwargs["color"], "negative")
                set_path.assert_not_called()
                self.assertEqual(list(Path(tmp).iterdir()), [])


class TestRevenueRow(unittest.TestCase):
    def _efficiency(self, revenue_rows: dict) -> float:
        financials = pd.DataFrame({"2026": {}, "2025": {}}, dtype=float)
        for row, values in {**revenue_rows, "Cost Of Revenue": [50.0, 60.0]}.items():
            financials.loc[row] = values
        balance = pd.DataFrame({"2026": {"Total Assets": 100.0}, "2025": {"Total Assets": 100.0},
                                "2024": {"Total Assets": 100.0}})  # turnover divides by start-of-year assets
        data = {"financials": financials, "balance_sheet": balance, "cash_flow": pd.DataFrame()}
        return FundamentalAnalysis("TEST.NS", data).score_breakdown["efficiency"]

    def test_either_revenue_row_scores(self):
        self.assertEqual(self._efficiency({"Total Revenue": [120.0, 100.0]}), 2)
        self.assertEqual(self._efficiency({"Operating Revenue": [120.0, 100.0]}), 2)

    def test_same_row_is_used_for_both_years(self):
        # Total Revenue lacks the older year, so mixing rows would compare 90 with 100.
        rows = {"Total Revenue": [90.0, None], "Operating Revenue": [120.0, 100.0]}
        self.assertEqual(self._efficiency(rows), 2)

    def test_missing_revenue_is_logged(self):
        with self.assertLogs("src.models", "WARNING") as logs:
            self.assertEqual(self._efficiency({}), 0)
        self.assertIn("revenue", logs.output[0].lower())


class TestFailedDownloads(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xlsx = Path(tmp.name) / "processed.xlsx"
        self.csv = Path(tmp.name) / "symbols.csv"
        self.csv.write_text("SYMBOL\nGOOD\nBAD\n", encoding="utf-8")
        patcher = temp_store(self.xlsx)
        patcher.start()
        self.addCleanup(patcher.stop)

    @staticmethod
    def _yahoo(symbol):
        if symbol == "BAD.NS":
            raise RuntimeError("rate limited")
        return MagicMock(get_info=lambda: {"longName": "Good Ltd", "marketCap": 5, "currentPrice": 1.0})

    def test_failed_symbol_is_reported_and_retried(self):
        with patch("src.models.yf.Ticker", side_effect=self._yahoo) as yahoo:
            failures = {}
            self.assertEqual(pipeline.gather_equity_info(self.csv, failures=failures), 1)
            self.assertEqual(list(failures), ["BAD.NS"])
            self.assertIn("rate limited", failures["BAD.NS"])
            self.assertEqual(read_results(self.xlsx)["symbol"].tolist(), ["GOOD.NS"])
            yahoo.reset_mock()
            pipeline.gather_equity_info(self.csv)
            self.assertEqual([c.args[0] for c in yahoo.call_args_list], ["BAD.NS"])

    def test_blank_row_from_older_version_is_refetched(self):
        write_results(pd.DataFrame({
            "symbol": ["GOOD.NS"], "name": [None], "market_capitalization": [None],
            "current_price": [None], "updated_at": [pd.Timestamp.now()],
        }), self.xlsx)
        with patch("src.models.yf.Ticker", side_effect=self._yahoo):
            pipeline.gather_equity_info(self.csv)
        self.assertEqual(read_results(self.xlsx)["name"].tolist(), ["Good Ltd"])

    def test_full_run_explains_when_nothing_downloads(self):
        with patch("src.models.yf.Ticker", side_effect=RuntimeError("rate limited")):
            with patch.object(pipeline, "set_uploaded_file_path"):
                with self.assertRaisesRegex(RuntimeError, "rate limited"):
                    pipeline.run_full_pipeline(self.csv)


if __name__ == "__main__":
    unittest.main()
