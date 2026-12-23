"""Tests for the built-in Nifty lists and results that follow the chosen list (no network)."""

import json
import os
import tempfile
import time
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import config, pipeline, stock_lists
from src.models import EquityTicker
from src.utils import safe_read_excel, safe_write_excel

NSE_CSV = "Company Name,Industry,Symbol,Series,ISIN Code\n" + "".join(
    f"Company {i} Ltd.,Services,STOCK{i},EQ,INE{i:09d}\n" for i in range(12)
) + "Mahindra & Mahindra Ltd.,Automobile,M&M,EQ,INE101A01026\nBad Row,Services,BAD SYMBOL!,EQ,X\n"


class ListTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for p in (patch.object(stock_lists, "FILE_DIR", self.folder), patch.object(config, "FILE_DIR", self.folder),
                  patch.object(config, "_current_uploaded_file", None)):
            p.start()
            self.addCleanup(p.stop)
        self.fetches = []

    def fake_fetch(self, text=NSE_CSV):
        def fetch(key):
            self.fetches.append(key)
            if isinstance(text, Exception):
                raise text
            return text.encode("utf-8")
        return patch.object(stock_lists, "_fetch", fetch)


class TestDownload(ListTest):
    def test_saves_valid_symbols_with_names_and_date(self):
        with self.fake_fetch():
            info = stock_lists.download("nifty50")
        saved = pd.read_csv(info.path)
        self.assertEqual(info.path.name, "symbols_nifty50.csv")
        self.assertEqual(info.count, 13)  # 12 + M&M; the bad row is dropped
        self.assertIn("M&M.NS", saved["SYMBOL"].tolist())
        self.assertEqual(saved.set_index("SYMBOL").loc["M&M.NS", "NAME"], "Mahindra & Mahindra Ltd.")
        self.assertIn("nifty50", json.loads((self.folder / "stock_lists.json").read_text()))
        self.assertEqual(stock_lists.saved("nifty50").count, 13)
        self.assertIn("Nifty 50, 13 stocks, downloaded", info.summary)

    def test_a_short_or_broken_list_is_refused(self):
        with self.fake_fetch("Symbol\nA\nB\n"), self.assertRaisesRegex(ValueError, "only 2 valid"):
            stock_lists.download("nifty50")
        with self.fake_fetch("<html>Access denied</html>"), self.assertRaisesRegex(ValueError, "no Symbol column"):
            stock_lists.download("nifty50")
        with self.fake_fetch(OSError("offline")), self.assertRaisesRegex(ConnectionError, "niftyindices.com"):
            stock_lists.download("nifty50")
        self.assertFalse(stock_lists.list_path("nifty50").exists())


class TestUse(ListTest):
    def test_downloads_once_then_reuses(self):
        with self.fake_fetch():
            info, warning = stock_lists.use("nifty500")
            stock_lists.use("nifty500")
        self.assertEqual(self.fetches, ["nifty500"])
        self.assertIsNone(warning)
        self.assertEqual(config.get_current_csv_file(), info.path)

    def test_a_month_old_list_is_downloaded_again(self):
        with self.fake_fetch():
            stock_lists.use("nifty50")
        dates = {"nifty50": (datetime.now() - timedelta(days=31)).isoformat()}
        (self.folder / "stock_lists.json").write_text(json.dumps(dates))
        with self.fake_fetch():
            stock_lists.use("nifty50")
        self.assertEqual(self.fetches, ["nifty50", "nifty50"])

    def test_keeps_the_saved_copy_when_a_refresh_fails(self):
        with self.fake_fetch():
            stock_lists.use("nifty50")
        with self.fake_fetch(OSError("offline")):
            info, warning = stock_lists.use("nifty50", refresh=True)
        self.assertEqual(info.count, 13)
        self.assertIn("using the saved copy", warning)
        with self.fake_fetch(OSError("offline")), self.assertRaises(ConnectionError):
            stock_lists.use("nifty100")  # nothing saved to fall back on

    def test_the_choice_survives_a_restart_even_if_another_file_is_newer(self):
        with self.fake_fetch():
            info, _ = stock_lists.use("nifty50")
        newer = self.folder / "symbols_niftynext50.csv"
        newer.write_text("SYMBOL\nTCS.NS\n")
        later = time.time() + 60
        os.utime(newer, (later, later))  # e.g. OneDrive or a copy reset the file times
        with patch.object(config, "_current_uploaded_file", None):  # a restart forgets memory
            self.assertEqual(config.get_current_csv_file(), info.path)
        self.assertEqual(json.loads((self.folder / "current_list.json").read_text())["path"], "symbols_nifty50.csv")

    def test_a_deleted_choice_falls_back_to_the_newest_file(self):
        with self.fake_fetch():
            info, _ = stock_lists.use("nifty50")
        other = self.folder / "symbols_20261222_mine.csv"
        other.write_text("SYMBOL\nTCS.NS\n")
        info.path.unlink()
        with patch.object(config, "_current_uploaded_file", None):
            self.assertEqual(config.get_current_csv_file(), other)

    def test_a_file_outside_temp_is_saved_in_full(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        mine = Path(outside.name) / "mine.csv"
        mine.write_text("SYMBOL\nTCS.NS\n")
        config.set_uploaded_file_path(mine)
        with patch.object(config, "_current_uploaded_file", None):
            self.assertEqual(config.get_current_csv_file().resolve(), mine.resolve())
        config.set_uploaded_file_path(None)
        self.assertFalse((self.folder / "current_list.json").exists())

    def test_describe_tells_lists_from_uploads(self):
        upload = self.folder / "symbols_20261222_mine.csv"
        upload.write_text("SYMBOL\nTCS.NS\nINFY.NS\nTCS.NS\n")
        mine = stock_lists.describe(upload)
        self.assertEqual((mine.key, mine.title, mine.count), (None, "Uploaded file", 2))
        with self.fake_fetch():
            stock_lists.use("nifty50")
        self.assertEqual(stock_lists.describe(stock_lists.list_path("nifty50")).title, "Nifty 50")
        self.assertIsNone(stock_lists.describe(None))


def _fake_fetch(self):
    self.name = f"{self.symbol} Ltd"
    self.market_capitalization = 999
    self.current_price = 123.0


class TestResultsFollowTheList(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xlsx = Path(tmp.name) / "processed.xlsx"
        self.csv = Path(tmp.name) / "symbols.csv"
        now = pd.Timestamp.now()
        safe_write_excel(pd.DataFrame({
            "symbol": ["KEEP.NS", "GONE.NS"], "name": ["Keep", "Gone"], "market_capitalization": [1, 2],
            "current_price": [10.0, 20.0], "updated_at": [now, now], "Piotroski F1 Score": [55.0, 65.0],
        }), self.xlsx)

    def _run(self, symbols, fetch=_fake_fetch):
        self.csv.write_text("SYMBOL\n" + "\n".join(symbols) + "\n", encoding="utf-8")
        with patch.object(pipeline, "PROCESS_DATA_FILE_PATH", self.xlsx), patch.object(EquityTicker, "_fetch_data", fetch):
            pipeline.gather_equity_info(self.csv, max_age_hours=24)
        return safe_read_excel(self.xlsx).set_index("symbol")

    def test_stocks_not_on_the_list_are_removed(self):
        out = self._run(["KEEP", "NEW"])
        self.assertEqual(sorted(out.index), ["KEEP.NS", "NEW.NS"])
        self.assertEqual(out.loc["KEEP.NS", "Piotroski F1 Score"], 55.0)

    def test_removed_even_when_nothing_needed_fetching(self):
        out = self._run(["KEEP"])  # KEEP is fresh, so nothing is downloaded
        self.assertEqual(list(out.index), ["KEEP.NS"])

    def test_a_failed_fetch_keeps_a_listed_stock(self):
        out = self._run(["KEEP", "NEW"], fetch=lambda self: setattr(self, "fetch_error", "timeout"))
        self.assertEqual(list(out.index), ["KEEP.NS"])


if __name__ == "__main__":
    unittest.main()
