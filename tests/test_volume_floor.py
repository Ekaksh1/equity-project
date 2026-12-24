"""The volume floor: average traded value per stock, and thin stocks never flagged as breakouts."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import pipeline, settings
from src.models import EquityTicker
from tests.helpers import read_results, use_temp_store, write_results


def history(volume: float, breakout: bool = True) -> pd.DataFrame:
    """A year-like history; with ``breakout`` its last day fires the Classic Breakout rule."""
    if breakout:
        close = list(np.linspace(100, 180, 95)) + [150, 150, 150, 150, 200]
        volumes = [volume] * 99 + [volume * 5]
    else:
        close, volumes = [100.0] * 100, [volume] * 100
    idx = pd.date_range("2026-01-01", periods=len(close), freq="D")
    return pd.DataFrame({"Close": close, "High": close, "Low": close, "Volume": volumes}, index=idx)


class TestTradedValue(unittest.TestCase):
    def test_mean_of_the_last_20_days(self):
        hist = pd.DataFrame({"Close": [10.0] * 30, "Volume": [1.0] * 10 + [100.0] * 20})
        self.assertEqual(pipeline.traded_value(hist), 1000.0)

    def test_fewer_days_use_what_there_is(self):
        hist = pd.DataFrame({"Close": [10.0, 20.0], "Volume": [1.0, 1.0]})
        self.assertEqual(pipeline.traded_value(hist), 15.0)

    def test_no_prices_means_unknown(self):
        self.assertIsNone(pipeline.traded_value(pd.DataFrame(columns=["Close", "Volume"])))
        self.assertIsNone(pipeline.traded_value(None))


class TestThinStocks(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        use_temp_store(self, self.folder)
        for p in (patch.object(pipeline, "_prefetch"), patch.dict(settings._run_values, {"volume_floor": 5e7})):
            p.start()
            self.addCleanup(p.stop)

    def scan(self, rows: dict, histories: dict, rates: dict | None = None) -> pd.DataFrame:
        write_results(pd.DataFrame(rows), self.folder)

        def fake_hist(ticker, years_ago=1):
            return histories[ticker.symbol].copy()

        def rate(code):
            return (rates or {}).get(code, 1.0 if code == "INR" else None)
        with patch.object(EquityTicker, "get_historical_data", fake_hist), patch.object(pipeline, "inr_rate", rate):
            self.count = pipeline.scan_breakouts()
        return read_results(self.folder).set_index("symbol")

    def test_a_thin_stock_is_never_a_breakout(self):
        out = self.scan({"symbol": ["BIG.NS", "THIN.NS"], "F-Score": [6, 6]},
                        {"BIG.NS": history(1e6), "THIN.NS": history(1e3)})
        self.assertEqual(self.count, 1)
        self.assertTrue(out.loc["BIG.NS", "Classic Breakout"])
        self.assertFalse(out.loc["THIN.NS", "Classic Breakout"])
        self.assertEqual(out["thin"].tolist(), [False, True])
        self.assertGreater(out.loc["BIG.NS", "avg_traded_value"], 5e7)
        self.assertLess(out.loc["THIN.NS", "avg_traded_value"], 5e7)

    def test_every_stock_gets_a_traded_value_even_below_the_f_score_cutoff(self):
        out = self.scan({"symbol": ["LOW.NS", "BANK.NS"], "F-Score": [1, None],
                         "F-Score Status": ["1 of 9 passed", "Not applicable (bank, insurer or lender)"]},
                        {"LOW.NS": history(1e3, breakout=False), "BANK.NS": history(1e6, breakout=False)})
        self.assertTrue(out.loc["LOW.NS", "thin"])
        self.assertFalse(out.loc["BANK.NS", "thin"])
        self.assertTrue(out["avg_traded_value"].notna().all())

    def test_a_floor_of_zero_turns_it_off(self):
        with patch.dict(settings._run_values, {"volume_floor": 0}):
            out = self.scan({"symbol": ["THIN.NS"], "F-Score": [6]}, {"THIN.NS": history(1e3)})
        self.assertEqual(self.count, 1)
        self.assertFalse(out.loc["THIN.NS", "thin"])

    def test_other_currencies_are_converted_and_no_rate_means_not_thin(self):
        out = self.scan({"symbol": ["AAPL", "XYZ"], "F-Score": [6, 6], "currency": ["USD", "ZZZ"]},
                        {"AAPL": history(1e4), "XYZ": history(1e3)}, rates={"USD": 85.0})
        # AAPL trades about $1.5 million a day: thin in dollars, not in rupees.
        self.assertFalse(out.loc["AAPL", "thin"])
        self.assertGreater(out.loc["AAPL", "avg_traded_value"], 5e7)
        self.assertTrue(pd.isna(out.loc["XYZ", "avg_traded_value"]))
        self.assertFalse(out.loc["XYZ", "thin"])

    def test_no_prices_means_not_thin(self):
        out = self.scan({"symbol": ["NEW.NS"], "F-Score": [6]},
                        {"NEW.NS": pd.DataFrame(columns=["Close", "High", "Low", "Volume"])})
        self.assertFalse(out.loc["NEW.NS", "thin"])
        self.assertTrue(pd.isna(out.loc["NEW.NS", "avg_traded_value"]))


if __name__ == "__main__":
    unittest.main()


class TestHidingThinStocks(unittest.TestCase):
    def frame(self) -> pd.DataFrame:
        return pd.DataFrame({
            "symbol": ["BIG.NS", "THIN.NS", "OLDBIG.NS"], "F-Score": [8, 8, 3],
            "breakout": [True, False, False], "value": [True, True, False], "thin": [False, True, False],
        })

    def test_thin_stocks_only_show_under_their_own_chip(self):
        from src import views
        df = self.frame()
        for chip in ("all", "breakouts", "strong", "value"):
            self.assertNotIn("THIN.NS", views.chip_filter(df, chip, set())["symbol"].tolist(), chip)
        self.assertEqual(views.chip_filter(df, "thin", set())["symbol"].tolist(), ["THIN.NS"])
        self.assertEqual(views.CHIP_LABELS["thin"], "Thin trading")
        self.assertEqual(views.chip_counts(df, set())["thin"], 1)
        self.assertEqual(views.chip_counts(df, set())["all"], 2)

    def test_a_watched_thin_stock_stays_on_the_watching_chip(self):
        from src import views
        self.assertEqual(views.chip_filter(self.frame(), "watching", {"THIN.NS"})["symbol"].tolist(), ["THIN.NS"])

    def test_results_from_before_the_floor_hide_nothing(self):
        from src import views
        df = self.frame().drop(columns="thin")
        self.assertEqual(len(views.chip_filter(df, "all", set())), 3)
        self.assertEqual(views.chip_counts(df, set())["thin"], 0)

    def test_the_count_line_says_how_many_are_hidden(self):
        from src import views
        df = self.frame()
        self.assertEqual(views.count_text(views.chip_filter(df, "all", set()), df, "all"),
                         "2 of 3 stocks, 1 breakout. 1 thin stock hidden")
        self.assertEqual(views.count_text(views.chip_filter(df, "thin", set()), df, "thin"),
                         "1 of 3 stocks, 0 breakouts")
        two = pd.concat([df, df.iloc[[1]].assign(symbol="THIN2.NS")])
        self.assertTrue(views.count_text(views.chip_filter(two, "all", set()), two, "all").endswith("2 thin stocks hidden"))

    def test_traded_value_text(self):
        from src import views
        self.assertEqual(views.traded_value_text(1.25e8, False), "₹12.5 crore a day")
        self.assertEqual(views.traded_value_text(2e6, True), "₹0.2 crore a day, below the volume floor")
        self.assertEqual(views.traded_value_text(float("nan"), False), "")

    def test_loading_results_marks_thin_stocks(self):
        from src import results, store
        with tempfile.TemporaryDirectory() as tmp:
            use_temp_store(self, Path(tmp))
            store.write_stocks(pd.DataFrame({"symbol": ["A.NS", "B.NS", "C.NS"], "thin": [True, False, None],
                                             "avg_traded_value": [1e6, 9e8, None]}))
            df, _ = results.load_results()
        self.assertEqual(df["thin"].tolist(), [True, False, False])
        self.assertEqual(df["avg_traded_value"].dtype, "float64")


class TestTodayLeavesThinStocksOut(unittest.TestCase):
    def test_score_changes_skip_thin_stocks_unless_watched(self):
        from src import views
        from src.changes import RunChanges, ScoreChange
        found = RunChanges(latest={}, score_changes=[
            ScoreChange("BIG.NS", "Big", 4, 7, "7 of 9 passed"),
            ScoreChange("THIN.NS", "Thin", 2, 8, "8 of 9 passed"),
            ScoreChange("MINE.NS", "Mine", 5, 6, "6 of 9 passed"),
        ])
        ordered = views.ordered_score_changes(found, {"MINE.NS"}, hidden={"THIN.NS", "MINE.NS"})
        self.assertEqual([c.symbol for c in ordered], ["MINE.NS", "BIG.NS"])
        self.assertEqual(len(views.ordered_score_changes(found, set())), 3)  # nothing hidden by default

    def test_thin_symbols(self):
        from src import views
        df = pd.DataFrame({"symbol": ["A.NS", "B.NS"], "thin": [True, False]})
        self.assertEqual(views.thin_symbols(df), {"A.NS"})
        self.assertEqual(views.thin_symbols(pd.DataFrame({"symbol": ["A.NS"]})), set())
