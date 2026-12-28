"""Tests for the trend model (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import trend_model

DAYS = pd.bdate_range("2025-01-01", periods=300)


def prices(drift: float, wobble: float = 0.01, seed: int = 0, volume: float = 1e8, days=DAYS) -> pd.DataFrame:
    moves = np.random.default_rng(seed).normal(0, wobble, len(days))
    close = 100 * np.exp(np.cumsum(drift + moves - moves.mean()))
    return pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close, "Volume": volume}, index=days)


class TestScores(unittest.TestCase):
    def setUp(self):
        self.nifty = prices(0.0003)

    def test_only_liquid_rising_stocks_with_a_year_of_prices_are_scored(self):
        table = trend_model.scores({
            "UP.NS": prices(0.003), "DOWN.NS": prices(-0.003), "THIN.NS": prices(0.003, volume=1e3),
            "NEW.NS": prices(0.003).iloc[-200:], "ALSO.NS": prices(0.002, seed=1),
        }, self.nifty)
        self.assertEqual(set(table["symbol"]), {"UP.NS", "ALSO.NS"})

    def test_a_stock_with_no_price_on_the_last_day_is_left_out(self):
        table = trend_model.scores({"UP.NS": prices(0.003), "STOPPED.NS": prices(0.003).iloc[:-1]}, self.nifty)
        self.assertEqual(list(table["symbol"]), ["UP.NS"])

    def test_the_score_is_the_saved_weighted_sum(self):
        table = trend_model.scores({"A.NS": prices(0.003), "B.NS": prices(0.004, seed=2)}, self.nifty)
        model = trend_model.json.loads(trend_model.WEIGHTS_FILE.read_text(encoding="utf-8"))
        self.assertEqual(len(model["clues"]), 28)
        row = table.iloc[0]
        expected = model["intercept"] + sum((row[n] - c["mean"]) / c["scale"] * c["weight"] for n, c in model["clues"].items())
        self.assertAlmostEqual(row["likes"], expected)
        self.assertGreaterEqual(table["likes"].iloc[0], table["likes"].iloc[1])


class TestFavourites(unittest.TestCase):
    def pick(self, symbols, loaded):
        with patch.object(trend_model, "load_prices", return_value=loaded):
            return trend_model.favourites(symbols, prices(0.0003))

    def test_the_best_fifth_best_first(self):
        table = pd.DataFrame({"symbol": [f"S{i}.NS" for i in range(10)], "likes": np.linspace(1, 0, 10)})
        with patch.object(trend_model, "scores", return_value=table):
            self.assertEqual(self.pick(["X"] * 300, dict.fromkeys(range(300))), ["S0.NS", "S1.NS"])

    def test_says_nothing_about_a_short_list_or_a_failed_download(self):
        with self.assertLogs(trend_model.logger, "WARNING"):
            self.assertEqual(self.pick(["X"] * 50, {}), [])
        with self.assertLogs(trend_model.logger, "WARNING"):
            self.assertEqual(self.pick(["X"] * 500, dict.fromkeys(range(350))), [])


class TestPrices(unittest.TestCase):
    def test_downloaded_once_until_the_next_close(self):
        frame = pd.concat({"A.NS": prices(0.001), "B.NS": prices(0.001, seed=1)}, axis=1)
        with tempfile.TemporaryDirectory() as folder, patch.object(trend_model.config, "FILE_DIR", Path(folder)), \
                patch.object(trend_model.yf, "download", return_value=frame) as download:
            first = trend_model.load_prices(["A.NS", "B.NS"])
            again = trend_model.load_prices(["A.NS", "B.NS"])
            trend_model.load_prices(["A.NS"])
        self.assertEqual((set(first), set(again), download.call_count), ({"A.NS", "B.NS"}, {"A.NS", "B.NS"}, 2))
        self.assertIsNone(first["A.NS"].index.tz)


if __name__ == "__main__":
    unittest.main()
