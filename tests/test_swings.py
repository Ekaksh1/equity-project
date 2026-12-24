"""Tests for the swing-level scan, on prices worked out by hand (no network).

With a window of 2, a swing high is a bar whose high beats the two highs on each side, and is
above the last close; a swing low is the same downwards, below the last close.

    bar     0   1   2   3   4   5   6   7   8
    high   10  11  15  12  10  13   9   9  10
    low     8   7   9   6   8   9   5   7   8
    close   9  10  11  10   9  10   8   9  11  (last close 11)

    Highs: bar 2 (15 > 10, 11 and 12, 10) and bar 5 (13 > 12, 10 and 9, 9).
    Lows:  bar 3 (6 < 7, 9 and 8, 9) and bar 6 (5 < 8, 9 and 7, 8).
    Bars 0-1 and 7-8 lack two bars on one side and are never swings.
"""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import pipeline
from src.models import EquityTicker
from src.utils import safe_write_excel

DATES = pd.date_range("2026-01-05", periods=9, freq="B")


def prices(close_last=11.0, bars=9, low_3=6) -> pd.DataFrame:
    df = pd.DataFrame({
        "High": [10, 11, 15, 12, 10, 13, 9, 9, 10], "Low": [8, 7, 9, low_3, 8, 9, 5, 7, 8],
        "Close": [9, 10, 11, 10, 9, 10, 8, 9, close_last],
    }, index=DATES, dtype=float)
    return df.iloc[:bars]


class TestScanSwings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xlsx = Path(tmp.name) / "processed.xlsx"
        safe_write_excel(pd.DataFrame({"symbol": ["TEST.NS"]}), self.xlsx)
        for p in (patch.object(pipeline, "PROCESS_DATA_FILE_PATH", self.xlsx), patch.object(pipeline, "_prefetch")):
            p.start()
            self.addCleanup(p.stop)

    def scan(self, hist: pd.DataFrame) -> pd.DataFrame:
        with patch.object(EquityTicker, "get_historical_data", lambda self, years_ago=1: hist):
            found = pipeline.scan_swings(window=2)
        sheet = pd.read_excel(self.xlsx, sheet_name="Swings_2")
        self.assertEqual(found, len(sheet))
        return sheet

    def test_highs_and_lows_worked_by_hand(self):
        sheet = self.scan(prices())
        got = [(str(d)[:10], kind, price) for d, kind, price in sheet[["Date", "Swing Type", "Swing Price"]].values]
        self.assertEqual(got, [
            ("2026-01-07", "swing_high", 15.0), ("2026-01-08", "swing_low", 6.0),
            ("2026-01-12", "swing_high", 13.0), ("2026-01-13", "swing_low", 5.0),
        ])
        self.assertEqual(set(sheet["symbol"]), {"TEST.NS"})

    def test_highs_below_the_last_close_are_left_out(self):
        sheet = self.scan(prices(close_last=14.0))  # 13 is now below the price: no longer resistance
        self.assertEqual(sheet.loc[sheet["Swing Type"] == "swing_high", "Swing Price"].tolist(), [15.0])

    def test_a_low_equal_to_a_neighbour_is_not_a_swing(self):
        sheet = self.scan(prices(low_3=7))  # bar 3 ties bar 1's low of 7
        self.assertEqual(sheet.loc[sheet["Swing Type"] == "swing_low", "Swing Price"].tolist(), [5.0])

    def test_too_few_bars_finds_nothing_and_clears_old_levels(self):
        self.scan(prices())
        sheet = self.scan(prices(bars=4))  # a window of 2 needs at least 5 bars
        self.assertTrue(sheet.empty)

    def test_no_prices_finds_nothing(self):
        self.assertTrue(self.scan(pd.DataFrame()).empty)


if __name__ == "__main__":
    unittest.main()
