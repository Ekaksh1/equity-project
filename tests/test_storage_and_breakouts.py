"""Tests for SQLite storage, the OHLCV cache and breakout dates (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import database
from src.models import EquityTicker
from src.utils import safe_read_excel, safe_write_excel


def _breakout_history() -> pd.DataFrame:
    """Uptrend, short dip below EMA20, then a high-volume close above the recent high."""
    close = list(np.linspace(100, 180, 95)) + [150, 150, 150, 150, 200]
    volume = [1000] * 99 + [5000]
    idx = pd.date_range("2026-01-01", periods=len(close), freq="D")
    return pd.DataFrame({"Close": close, "High": close, "Low": close, "Volume": volume}, index=idx)


def _flat_history() -> pd.DataFrame:
    idx = pd.date_range("2026-01-01", periods=100, freq="D")
    return pd.DataFrame({"Close": 100.0, "High": 100.0, "Low": 100.0, "Volume": 1000}, index=idx)


class TestDatabase(unittest.TestCase):
    def test_upsert_maps_pipeline_columns(self):
        df = pd.DataFrame([{
            "symbol": "TCS.NS",
            "name": "TCS",
            "market_capitalization": np.int64(1_000_000),
            "pe_ratio": np.nan,
            "Piotroski F1 Score": 72.5,
            "Piotroski F1 Score Date": pd.Timestamp("2026-12-01 10:00"),
            "Classic Breakout": True,
            "Classic Breakout Date": pd.Timestamp("2026-12-02 10:00"),
            "updated_at": pd.Timestamp("2026-12-03 10:00"),
        }])
        with tempfile.TemporaryDirectory() as tmp:
            db_path = Path(tmp) / "test.db"
            database.init_schema(db_path)
            database.upsert_processed(df, db_path)
            df.loc[0, "Piotroski F1 Score"] = 80.0
            database.upsert_processed(df, db_path)
            out = database.read_processed(db_path)

        self.assertEqual(len(out), 1)
        row = out.iloc[0]
        self.assertEqual(row["piotroski_f1_score"], 80.0)
        self.assertEqual(row["piotroski_f1_score_date"], "2026-12-01T10:00:00")
        self.assertEqual(row["classic_breakout"], 1)
        self.assertEqual(row["classic_breakout_date"], "2026-12-02T10:00:00")
        self.assertEqual(row["updated_at"], "2026-12-03T10:00:00")
        self.assertTrue(pd.isna(row["pe_ratio"]))

    def test_db_path_is_under_data_dir(self):
        from src.config import DATA_DIR
        self.assertEqual(database.DB_PATH.parent, DATA_DIR)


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
            safe_write_excel(
                pd.DataFrame({"symbol": ["UP.NS", "FLAT.NS"], "Piotroski F1 Score": [60.0, 60.0]}), xlsx
            )
            with patch.object(pipeline, "PROCESS_DATA_FILE_PATH", xlsx), \
                    patch.object(EquityTicker, "get_historical_data", fake_hist):
                count = pipeline.scan_breakouts()
            out = safe_read_excel(xlsx).set_index("symbol")

        self.assertEqual(count, 1)
        self.assertTrue(out.loc["UP.NS", "Classic Breakout"])
        self.assertFalse(out.loc["FLAT.NS", "Classic Breakout"])
        self.assertTrue(pd.notna(out.loc["UP.NS", "Classic Breakout Date"]))
        self.assertTrue(pd.isna(out.loc["FLAT.NS", "Classic Breakout Date"]))


if __name__ == "__main__":
    unittest.main()
