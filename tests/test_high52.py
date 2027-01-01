import unittest

import numpy as np
import pandas as pd

from src import high52


def prices(closes, highs=None):
    index = pd.bdate_range("2025-01-01", periods=len(closes), tz="Asia/Kolkata")
    closes = pd.Series(closes, index=index, dtype=float)
    return pd.DataFrame({"Close": closes, "High": closes if highs is None else pd.Series(highs, index=index, dtype=float)})


class TestNearHigh(unittest.TestCase):
    def test_at_the_high(self):
        hist = prices(np.linspace(100, 200, 260))
        result = high52.measure(hist)
        self.assertAlmostEqual(result.high, 200.0)
        self.assertAlmostEqual(result.below, 0.0)
        self.assertTrue(result.near)

    def test_every_day_agrees_with_measuring_that_day(self):
        rng = np.random.default_rng(1)
        closes = 100 * np.exp(np.cumsum(rng.normal(0, 0.03, 420)))
        hist = prices(closes, closes * 1.01)
        hist.iloc[300, 0] = np.nan  # a day Yahoo left blank
        near = high52.near_flags(hist)
        for day in range(len(hist)):
            result = high52.measure(hist.iloc[:day + 1])
            self.assertEqual(bool(near.iloc[day]), result is not None and result.near, day)

    def test_uses_the_days_high_not_just_the_close(self):
        closes = [100.0] * 260
        highs = [100.0] * 260
        highs[100] = 125.0  # an intraday spike
        result = high52.measure(prices(closes, highs))
        self.assertAlmostEqual(result.high, 125.0)
        self.assertAlmostEqual(result.below, 0.2)
        self.assertFalse(result.near)

    def test_within_ten_percent_is_near(self):
        closes = [100.0] * 250 + [91.0] * 10
        self.assertTrue(high52.measure(prices(closes)).near)
        closes = [100.0] * 250 + [89.0] * 10
        self.assertFalse(high52.measure(prices(closes)).near)

    def test_only_the_last_year_counts(self):
        closes = [300.0] * 50 + [100.0] * 252  # the 300 is more than a year back
        result = high52.measure(prices(closes))
        self.assertAlmostEqual(result.high, 100.0)
        self.assertTrue(result.near)

    def test_custom_distance(self):
        closes = [100.0] * 250 + [85.0] * 10
        self.assertTrue(high52.measure(prices(closes), within=0.2).near)

    def test_too_little_history_gives_nothing(self):
        self.assertIsNone(high52.measure(prices([100.0] * 150)))

    def test_missing_high_column_falls_back_to_close(self):
        hist = prices(np.linspace(100, 200, 260)).drop(columns="High")
        self.assertAlmostEqual(high52.measure(hist).high, 200.0)

    def test_gaps_in_prices_are_skipped(self):
        closes = list(np.linspace(100, 200, 260))
        closes[-1] = np.nan
        result = high52.measure(prices(closes))
        self.assertIsNotNone(result)
        self.assertLess(result.below, 0.01)

    def test_empty_or_missing_prices(self):
        self.assertIsNone(high52.measure(pd.DataFrame()))
        self.assertIsNone(high52.measure(None))


if __name__ == "__main__":
    unittest.main()


class TestWiring(unittest.TestCase):
    """The scan saves the 52-week high, results mark the near ones, and the pages can show them."""

    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest.mock import patch

        from src import pipeline, settings
        from tests.helpers import use_temp_store
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        use_temp_store(self, self.folder)
        for p in (patch.object(pipeline, "_prefetch"), patch.dict(settings._run_values, {"volume_floor": 5e7})):
            p.start()
            self.addCleanup(p.stop)

    def year(self, last: float, volume: float = 1e6) -> pd.DataFrame:
        closes = [100.0] * 259 + [last]
        idx = pd.bdate_range("2025-12-01", periods=len(closes))
        return pd.DataFrame({"Close": closes, "High": closes, "Low": closes, "Volume": [volume] * len(closes)}, index=idx)

    def scan(self):
        from unittest.mock import patch

        from src import pipeline
        from src.models import EquityTicker
        from tests.helpers import read_results, write_results
        write_results(pd.DataFrame({
            "symbol": ["NEAR.NS", "FAR.NS", "WEAK.NS", "THIN.NS"],
            "F-Score": [8, 8, 2, 8], "F-Score Status": ["8 of 9 passed", "8 of 9 passed", "2 of 9 passed", "8 of 9 passed"],
            "currency": ["INR"] * 4,
        }), self.folder)
        histories = {"NEAR.NS": self.year(96.0), "FAR.NS": self.year(80.0), "WEAK.NS": self.year(99.0),
                     "THIN.NS": self.year(99.0, volume=10.0)}
        with patch.object(EquityTicker, "get_historical_data", lambda t, years_ago=1: histories[t.symbol].copy()), \
                patch.object(pipeline, "inr_rate", lambda code: 1.0):
            pipeline.scan_breakouts()
        return read_results(self.folder).set_index("symbol")

    def test_scan_saves_the_high_for_every_stock(self):
        out = self.scan()
        self.assertEqual(out.loc["NEAR.NS", "high_52w"], 100.0)
        self.assertAlmostEqual(out.loc["NEAR.NS", "below_52w_high"], 0.04)
        self.assertAlmostEqual(out.loc["FAR.NS", "below_52w_high"], 0.20)
        self.assertAlmostEqual(out.loc["WEAK.NS", "below_52w_high"], 0.01)  # measured though not scanned
        self.assertAlmostEqual(out.loc["THIN.NS", "below_52w_high"], 0.01)

    def test_results_mark_near_and_pages_show_them(self):
        from src import results, views
        self.scan()
        df, _ = results.load_results()
        near = dict(zip(df["symbol"], df["near_high"]))
        self.assertEqual(near, {"NEAR.NS": True, "FAR.NS": False, "WEAK.NS": True, "THIN.NS": True})
        chip = views.chip_filter(df, "near_high", set())["symbol"].tolist()
        self.assertEqual(sorted(chip), ["NEAR.NS", "WEAK.NS"])  # thin stocks stay under their own chip
        self.assertEqual(views.CHIP_LABELS["near_high"], "Near high")
        self.assertIn("near_high", views.CHIPS)
        rows = {r["symbol"]: r for r in results.table_rows(df)}
        self.assertEqual(rows["NEAR.NS"]["from_high"], 4.0)
        listed = views.near_high_rows(df)
        self.assertEqual([r["symbol"] for r in listed], ["WEAK.NS", "NEAR.NS"])  # closest first, no thin
        self.assertEqual(listed[1]["below"], 4.0)

    def test_old_results_without_the_columns_still_load(self):
        from src import results, store, views
        store.write_stocks(pd.DataFrame({"symbol": ["A.NS"], "F-Score": [7]}))
        df, _ = results.load_results()
        self.assertFalse(df["near_high"].any())
        self.assertEqual(views.near_high_rows(df), [])
        self.assertIsNone(results.table_rows(df)[0]["from_high"])


class TestTodayPicks(unittest.TestCase):
    """Picks today: F-Score 8+ and near the 52-week high, top 5 shown."""

    def frame(self, rows):
        return pd.DataFrame(rows, columns=["symbol", "name", "F-Score", "near_high", "below_52w_high", "thin"])

    def test_only_strong_stocks_near_their_high(self):
        from src import views
        df = self.frame([
            ("A.NS", "A", 8, True, 0.05, False),
            ("B.NS", "B", 7, True, 0.01, False),   # F-Score 7 is not enough
            ("C.NS", "C", 9, False, 0.20, False),  # not near its high
            ("D.NS", "D", 9, True, 0.02, True),    # thin
        ])
        picks = views.today_picks(df, set())
        self.assertEqual([r["symbol"] for r in picks["rows"]], ["A.NS"])
        self.assertEqual(picks["total"], 1)
        self.assertEqual(picks["rows"][0]["below"], 5.0)

    def test_watched_first_then_closest_and_only_five(self):
        from src import views
        df = self.frame([(f"S{i}.NS", f"S{i}", 8, True, i / 100, False) for i in range(1, 8)])
        picks = views.today_picks(df, {"S6.NS"})
        self.assertEqual([r["symbol"] for r in picks["rows"]], ["S6.NS", "S1.NS", "S2.NS", "S3.NS", "S4.NS"])
        self.assertEqual(picks["total"], 7)

    def test_old_results_without_the_columns(self):
        from src import views
        self.assertEqual(views.today_picks(pd.DataFrame({"symbol": ["A.NS"]}), set()), {"rows": [], "total": 0})
        self.assertEqual(views.today_picks(pd.DataFrame(), set()), {"rows": [], "total": 0})

    def test_the_mask_marks_every_passing_stock_not_just_five(self):
        from src import views
        df = self.frame([(f"S{i}.NS", f"S{i}", 8, True, i / 100, False) for i in range(1, 8)] + [("X.NS", "X", 7, True, 0.01, False)])
        self.assertEqual(views.today_pick_mask(df).tolist(), [True] * 7 + [False])
        self.assertFalse(views.today_pick_mask(pd.DataFrame({"symbol": ["A.NS"]})).any())
