"""Tests for symbol handling and part-day price bars (no network)."""

import asyncio
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd
from nicegui.elements.upload_files import SmallFileUpload
from nicegui.events import UploadEventArguments

from src import models, stock_lists, utils
from src.models import EquityTicker, completed_bars, last_final_moment
from src.pages import settings as ui
from src.results import currency_for, format_market_cap
from src.utils import normalize_stock_symbol, safe_read_csv, validate_stock_symbol, yahoo_symbol

IST, NEW_YORK = "Asia/Kolkata", "America/New_York"


def clock(text: str, tz: str):
    """Patch the models clock to a fixed local time."""
    return patch.object(models, "_now", lambda zone: pd.Timestamp(text, tz=tz).tz_convert(zone))


def bars(last_day: str, tz: str = IST, days: int = 3) -> pd.DataFrame:
    index = pd.date_range(end=pd.Timestamp(last_day, tz=tz), periods=days, freq="D")
    return pd.DataFrame({"Close": range(days), "Volume": 100}, index=index)


class TestSymbols(unittest.TestCase):
    def test_nse_and_bse_symbols(self):
        for raw, expected in (
            ("M&M", "M&M.NS"), ("j&kbank", "J&KBANK.NS"), ("BAJAJ-AUTO", "BAJAJ-AUTO.NS"),
            ("RELIANCE.BO", "RELIANCE.BO"), ("aapl.us", "AAPL.US"), ("BRK-B.US", "BRK-B.US"),
        ):
            with self.subTest(raw=raw):
                self.assertEqual(normalize_stock_symbol(raw), expected)
                self.assertTrue(validate_stock_symbol(expected))

    def test_yahoo_gets_bagmane_reit_under_its_own_symbol(self):
        # NSE lists Bagmane Prime Office REIT as BAGMANE; Yahoo only knows BAGMANE-RR.NS.
        self.assertEqual(yahoo_symbol("BAGMANE.NS"), "BAGMANE-RR.NS")
        self.assertEqual(yahoo_symbol("EMBASSY.NS"), "EMBASSY.NS")

    def test_yahoo_gets_us_stocks_without_suffix(self):
        self.assertEqual(yahoo_symbol("AAPL.US"), "AAPL")
        self.assertEqual(yahoo_symbol("M&M.NS"), "M&M.NS")
        with patch("src.models.yf.Ticker") as yahoo, patch.object(models.api_rate_limiter, "wait_if_needed"):
            yahoo.return_value.get_info.return_value = {"longName": "Apple Inc."}
            EquityTicker("AAPL.US")
        yahoo.assert_called_once_with("AAPL")

    def test_default_suffix_can_be_turned_off(self):
        with patch.object(utils, "DEFAULT_SYMBOL_SUFFIX", ""):
            self.assertEqual(normalize_stock_symbol("aapl"), "AAPL")
        self.assertEqual(normalize_stock_symbol("aapl", default_suffix=".BO"), "AAPL.BO")

    def test_currency(self):
        self.assertEqual(currency_for("AAPL.US"), "$")
        self.assertEqual(format_market_cap(3.5e12, "AAPL.US"), "$3,500.0B")
        self.assertEqual(format_market_cap(1e12, "TCS.NS"), "₹100,000 cr")

    def test_upload_keeps_ampersand_and_reports_skipped(self):
        event = UploadEventArguments(
            sender=MagicMock(), client=MagicMock(),
            file=SmallFileUpload("list.csv", "text/csv", b"SYMBOL\nM&M\nBAD;ONE\nTCS\nA.B.C\n"),
        )
        with tempfile.TemporaryDirectory() as tmp, patch.object(ui, "ui") as fake_ui, \
                patch.object(stock_lists, "FILE_DIR", Path(tmp)), patch.object(stock_lists, "set_uploaded_file_path") as set_path:
            asyncio.run(ui._handle_upload(event, MagicMock()))
            saved = safe_read_csv(set_path.call_args.args[0])["SYMBOL"].tolist()
        self.assertEqual(saved, ["M&M.NS", "TCS.NS"])
        message = fake_ui.notify.call_args
        self.assertEqual(message.kwargs["color"], "warning")
        self.assertIn("Skipped 2", message.args[0])
        self.assertIn("A.B.C, BAD;ONE.NS", message.args[0])


class TestPartDayBars(unittest.TestCase):
    def test_todays_bar_is_dropped_until_the_day_is_final(self):
        hist = bars("2026-12-22")
        for now, kept in (("2026-12-22 09:30", 2), ("2026-12-22 15:59", 2), ("2026-12-22 16:00", 3), ("2026-12-23 09:00", 3)):
            with self.subTest(now=now), clock(now, IST):
                self.assertEqual(len(completed_bars(hist)), kept)

    def test_us_bars_use_new_york_time(self):
        hist = bars("2026-12-22", tz=NEW_YORK)
        # 22:00 in India on 22 December is 11:30 in New York, mid-session.
        with clock("2026-12-22 22:00", IST):
            self.assertEqual(len(completed_bars(hist)), 2)
        with clock("2026-12-22 16:31", NEW_YORK):
            self.assertEqual(len(completed_bars(hist)), 3)

    def test_older_bars_and_plain_dates_are_left_alone(self):
        with clock("2026-12-22 10:00", IST):
            self.assertEqual(len(completed_bars(bars("2026-12-19"))), 3)
            plain = bars("2026-12-22").tz_localize(None)
            self.assertEqual(len(completed_bars(plain)), 3)
            self.assertTrue(completed_bars(pd.DataFrame()).empty)

    def test_last_final_moment(self):
        with clock("2026-12-22 10:00", IST):
            self.assertEqual(last_final_moment(IST), pd.Timestamp("2026-12-21 16:00", tz=IST))
        with clock("2026-12-22 17:00", IST):
            self.assertEqual(last_final_moment(IST), pd.Timestamp("2026-12-22 16:00", tz=IST))


class TestPriceCache(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patcher = patch.object(models, "FILE_DIR", Path(tmp.name))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.cache = Path(tmp.name) / "ohlcv_cache" / "TCS.NS_1y.pkl"
        self.cache.parent.mkdir()
        bars("2026-12-22").to_pickle(self.cache)

    def _history(self, saved: str, now: str):
        saved_at = pd.Timestamp(saved, tz=IST).timestamp()
        fresh = bars("2026-12-22", days=5)
        os.utime(self.cache, (saved_at, saved_at))
        with clock(now, IST), patch.object(models.time, "time", return_value=saved_at + 3600), \
                patch("src.models.yf.Ticker") as yahoo, patch.object(models.api_rate_limiter, "wait_if_needed"):
            yahoo.return_value.history.return_value = fresh
            hist = EquityTicker("TCS.NS", fetch=False).get_historical_data()
        return hist, yahoo.called

    def test_cache_from_this_morning_is_reused_but_trimmed(self):
        hist, fetched = self._history(saved="2026-12-22 10:00", now="2026-12-22 11:00")
        self.assertFalse(fetched)
        self.assertEqual(len(hist), 2)

    def test_cache_expires_once_the_day_is_final(self):
        hist, fetched = self._history(saved="2026-12-22 15:30", now="2026-12-22 16:30")
        self.assertTrue(fetched)
        self.assertEqual(len(hist), 5)

    def test_cache_older_than_a_day_expires(self):
        saved_at = time.time() - models.OHLCV_CACHE_TTL_SECONDS - 1
        self.assertFalse(EquityTicker("AAPL.US", fetch=False)._cache_is_current(saved_at))
        self.assertTrue(EquityTicker("XYZ.L", fetch=False)._cache_is_current(time.time()))


if __name__ == "__main__":
    unittest.main()
