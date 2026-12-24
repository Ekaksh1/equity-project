"""Tests for SQLite storage, the OHLCV cache and breakout dates (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src.models import EquityTicker
from tests.helpers import (
    read_results,
    temp_store,
    write_results,
)


def _breakout_history() -> pd.DataFrame:
    """Uptrend, short dip below EMA20, then a high-volume close above the recent high."""
    close = list(np.linspace(100, 180, 95)) + [150, 150, 150, 150, 200]
    volume = [1_000_000] * 99 + [5_000_000]  # over ₹10 crore a day: above the volume floor
    idx = pd.date_range("2026-01-01", periods=len(close), freq="D")
    return pd.DataFrame({"Close": close, "High": close, "Low": close, "Volume": volume}, index=idx)


def _flat_history() -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=100, freq="D")
    return pd.DataFrame({"Close": 100.0, "High": 100.0, "Low": 100.0, "Volume": 1_000_000}, index=idx)



class TestOhlcvCache(unittest.TestCase):
    def test_second_call_uses_cache(self):
        hist = _flat_history()
        with tempfile.TemporaryDirectory() as tmp, \
                patch("src.models.FILE_DIR", Path(tmp)), \
                patch("src.models.api_rate_limiter.wait_if_needed"), \
                patch("src.models.yf.Ticker") as mock_yf:
            mock_yf.return_value.history.return_value = hist
            ticker = EquityTicker(symbol="TCS.NS", fetch=False)
            first = ticker.get_historical_data(years_ago=1)
            second = ticker.get_historical_data(years_ago=1)
            self.assertTrue((Path(tmp) / "ohlcv_cache" / "TCS.NS_1y.pkl").exists())

        self.assertEqual(mock_yf.return_value.history.call_count, 1)
        pd.testing.assert_frame_equal(first, second, check_freq=False)


class TestBreakoutDate(unittest.TestCase):
    def test_date_only_set_for_breakouts(self):
        from src import pipeline

        histories = {"UP.NS": _breakout_history(), "FLAT.NS": _flat_history()}

        def fake_hist(self, years_ago=1):
            return histories[self.symbol].copy()

        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "processed.xlsx"
            write_results(
                pd.DataFrame({"symbol": ["UP.NS", "FLAT.NS"], "F-Score": [6, 6]}), xlsx
            )
            with temp_store(xlsx), \
                    patch.object(EquityTicker, "get_historical_data", fake_hist):
                count = pipeline.scan_breakouts()
            out = read_results(xlsx).set_index("symbol")

        self.assertEqual(count, 1)
        self.assertTrue(out.loc["UP.NS", "Classic Breakout"])
        self.assertFalse(out.loc["FLAT.NS", "Classic Breakout"])
        # Dated by the bar that broke out, not by when the scan ran.
        last_bar = pd.Timestamp(histories["UP.NS"].index[-1]).tz_localize(None).normalize()
        self.assertEqual(pd.Timestamp(out.loc["UP.NS", "Classic Breakout Date"]), last_bar)
        self.assertTrue(pd.isna(out.loc["FLAT.NS", "Classic Breakout Date"]))


if __name__ == "__main__":
    unittest.main()


class TestBreakoutCutoffSetting(unittest.TestCase):
    def test_the_scan_uses_the_saved_cutoff(self):
        from src import pipeline, settings

        def fake_hist(self, years_ago=1):
            return _breakout_history()

        for cutoff, found in ((6, 1), (7, 0)):
            with self.subTest(cutoff=cutoff), tempfile.TemporaryDirectory() as tmp:
                xlsx = Path(tmp) / "processed.xlsx"
                write_results(pd.DataFrame({"symbol": ["UP.NS"], "F-Score": [6]}), xlsx)
                with temp_store(xlsx), \
                        patch.object(EquityTicker, "get_historical_data", fake_hist), \
                        patch.dict(settings._run_values, {"f_score_cutoff": cutoff}):
                    self.assertEqual(pipeline.scan_breakouts(), found)
