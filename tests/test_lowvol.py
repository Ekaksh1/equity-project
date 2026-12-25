"""Tests for the low price swings test: monthly baskets of the calmest stocks."""

import unittest

import numpy as np
import pandas as pd

from src import backtest, lowvol


def stock(swing: float, days: int = 520, start: str = "2016-01-01", volume: float = 1e7,
          seed: int = 0) -> pd.DataFrame:
    """Prices that move by about ``swing`` a day, never thin unless volume says so."""
    rng = np.random.default_rng(seed)
    index = pd.bdate_range(start, periods=days)
    close = 100 * np.cumprod(1 + rng.normal(0, swing, days))
    return pd.DataFrame({"Open": close * 0.999, "High": close * 1.01, "Low": close * 0.99,
                         "Close": close, "Volume": volume}, index=index)


def market(n: int = 10, days: int = 520) -> dict[str, pd.DataFrame]:
    """Ten stocks, S0 the calmest and S9 the wildest."""
    return {f"S{i}": stock(0.005 + 0.004 * i, days, seed=i) for i in range(n)}


class TestBaskets(unittest.TestCase):
    def test_holds_the_calmest_fifth(self):
        baskets = lowvol.calm_baskets(market(), volume_floor=0)
        self.assertTrue(baskets)
        for basket in baskets.values():
            self.assertEqual(sorted(basket), ["S0", "S1"])

    def test_ranks_only_on_month_ends_with_enough_history(self):
        baskets = lowvol.calm_baskets(market(), volume_floor=0)
        first = min(baskets)
        prices = market()["S0"]
        self.assertGreaterEqual(prices.index.get_loc(first), lowvol.MIN_DAYS)
        for day in baskets:
            later = prices.index[prices.index > day]
            self.assertTrue(later.empty or later[0].month != day.month)  # last session of its month

    def test_short_histories_and_thin_stocks_are_left_out(self):
        stocks = market()
        stocks["NEW"] = stock(0.001, days=150, start="2017-01-02", seed=20)  # calm but too new
        stocks["THIN"] = stock(0.001, seed=21, volume=1)
        baskets = lowvol.calm_baskets(stocks, volume_floor=10e7)
        self.assertTrue(all("THIN" not in b for b in baskets.values()))
        too_soon = [d for d, b in baskets.items() if "NEW" in b]
        new_start = stocks["NEW"].index[0]
        self.assertTrue(all(len(stocks["NEW"].loc[new_start:d]) >= lowvol.MIN_DAYS for d in too_soon))

    def test_uses_only_what_was_known(self):
        stocks = market()
        before = lowvol.calm_baskets(stocks, volume_floor=0)
        day = sorted(before)[2]
        changed = {s: h.copy() for s, h in stocks.items()}
        wild = changed["S0"].index > day
        changed["S0"].loc[wild, "Close"] *= np.where(np.arange(wild.sum()) % 2, 1.5, 0.6)
        after = lowvol.calm_baskets(changed, volume_floor=0)
        self.assertEqual(after[day], before[day])


class TestTrades(unittest.TestCase):
    def test_buys_next_open_sells_month_end_with_costs(self):
        stocks = market()
        nifty = stock(0.01, seed=99)
        start, end = stocks["S0"].index[0], stocks["S0"].index[-1]
        settings = backtest.Settings(cost=0.001, volume_floor=0)
        average = backtest.AverageStock(stocks, 0)
        rows = lowvol.basket_trades(stocks, nifty, start, end, settings, average)
        self.assertTrue(rows)
        days = stocks["S0"].index
        for r in rows:
            entry, exit_ = pd.Timestamp(r["entry"]), pd.Timestamp(r["exit"])
            ranked = days[days < entry][-1]
            self.assertNotEqual(ranked.month, entry.month)  # ranked on the month before
            self.assertEqual(entry.month, exit_.month)
            later = days[days > exit_]
            self.assertTrue(later.empty or later[0].month != exit_.month)
            hist = stocks[r["symbol"]]
            want = hist.loc[exit_, "Close"] * 0.999 / (hist.loc[entry, "Open"] * 1.001) - 1
            self.assertAlmostEqual(r["net"], want)
            self.assertAlmostEqual(r["edge"], r["net"] - r["average_stock"])

    def test_stays_inside_the_period(self):
        stocks = market()
        days = stocks["S0"].index
        start, end = days[300], days[450]
        rows = lowvol.basket_trades(stocks, stock(0.01, seed=99), start, end,
                                    backtest.Settings(volume_floor=0), backtest.AverageStock(stocks, 0))
        self.assertTrue(rows)
        self.assertTrue(all(start <= pd.Timestamp(r["entry"]) and pd.Timestamp(r["exit"]) <= end for r in rows))

    def test_swing_and_worst_fall(self):
        rows = [{"entry": "2016-01-04", "net": 0.10, "average_stock": 0.0},
                {"entry": "2016-01-04", "net": 0.10, "average_stock": 0.0},
                {"entry": "2016-02-01", "net": -0.20, "average_stock": 0.05},
                {"entry": "2016-03-01", "net": 0.05, "average_stock": -0.05}]
        stats = lowvol.basket_stats(pd.DataFrame(rows))
        months = pd.Series([0.10, -0.20, 0.05])
        self.assertAlmostEqual(stats["basket_swing"], months.std(ddof=1) * np.sqrt(12))
        self.assertAlmostEqual(stats["basket_worst_fall"], -0.20)
        self.assertAlmostEqual(stats["average_worst_fall"], 0.9975 / 1.05 - 1)


class TestInTheRun(unittest.TestCase):
    def test_entry_is_a_signal_with_summary_and_stats(self):
        stocks = market(days=900)
        nifty = stock(0.01, days=900, seed=99)
        tested = lowvol.test(stocks, nifty, stocks["S0"].index[0], stocks["S0"].index[-1],
                             backtest.Settings(volume_floor=0), backtest.AverageStock(stocks, 0))
        self.assertEqual(tested["key"], "low_volatility")
        self.assertEqual(tested["title"], "Low price swings")
        self.assertGreater(tested["summary"]["trades"], 0)
        self.assertIn("basket_swing", tested["summary"])
        self.assertIn("t_edge", tested["summary"])
        self.assertTrue(tested["by_year"])


if __name__ == "__main__":
    unittest.main()
