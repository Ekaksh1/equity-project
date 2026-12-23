"""Tests for the backtest: entry timing, costs, overlaps, periods and the variation log."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import backtest
from src.pipeline import breakout_flags


def prices(days: int = 140, start: str = "2016-01-01", breakout_at: tuple = (), drift: float = 0.0) -> pd.DataFrame:
    """A gentle uptrend with dips, plus jumps on high volume at the given positions."""
    index = pd.bdate_range(start, periods=days)
    close = 100 + np.arange(days) * 0.3 + drift * np.arange(days) + np.where(np.arange(days) % 6 < 3, -4.0, 4.0)
    volume = np.full(days, 1000.0)
    for i in breakout_at:
        close[i:] += 6
        volume[i] = 5000
    frame = pd.DataFrame({"Open": close - 0.2, "High": close + 1, "Low": close - 1, "Close": close, "Volume": volume},
                         index=index)
    return frame


class TestTrades(unittest.TestCase):
    def setUp(self):
        self.nifty = prices(400, drift=0.0)

    def test_buys_at_next_open_and_charges_costs(self):
        hist = prices(140, breakout_at=(100,))
        flags = breakout_flags(hist)
        t = int(np.flatnonzero(flags)[0])
        settings = backtest.Settings(hold=5, cost=0.001)
        trades = backtest.stock_trades("X.NS", hist, self.nifty, hist.index[0], hist.index[-1], settings)
        first = trades[0]
        self.assertEqual(first["signal"], hist.index[t].date().isoformat())
        self.assertEqual(first["entry"], hist.index[t + 1].date().isoformat())
        self.assertEqual(first["entry_price"], hist["Open"].iloc[t + 1])  # not the signal day's close
        self.assertEqual(first["exit"], hist.index[t + 6].date().isoformat())
        expected = hist["Close"].iloc[t + 6] * 0.999 / (hist["Open"].iloc[t + 1] * 1.001) - 1
        self.assertAlmostEqual(first["net"], expected)
        self.assertLess(first["net"], first["gross"])

    def test_no_new_trade_while_holding(self):
        hist = prices(140, breakout_at=(100, 103))
        settings = backtest.Settings(hold=20)
        trades = backtest.stock_trades("X.NS", hist, self.nifty, hist.index[0], hist.index[-1], settings)
        for a, b in zip(trades, trades[1:]):
            self.assertGreater(b["entry"], a["exit"])

    def test_trades_must_fit_inside_the_period(self):
        hist = prices(140, breakout_at=(100,))
        settings = backtest.Settings(hold=20)
        end = hist.index[110]
        trades = backtest.stock_trades("X.NS", hist, self.nifty, hist.index[0], end, settings)
        self.assertTrue(all(pd.Timestamp(t["exit"]) <= end for t in trades))

    def test_monthly_t_and_summary(self):
        rows = [{"symbol": "A", "entry": f"2016-{m:02d}-05", "net": 0.02, "nifty": 0.01, "excess": 0.01 + m / 1000}
                for m in range(1, 13)]
        s = backtest.summarise(pd.DataFrame(rows))
        self.assertEqual(s["trades"], 12)
        self.assertEqual(s["months"], 12)
        self.assertGreater(s["t_stat"], 2)
        self.assertEqual(backtest.summarise(pd.DataFrame())["trades"], 0)

    def test_buy_and_hold(self):
        frame = pd.DataFrame({"Close": [100.0, 110.0, 121.0]}, index=pd.to_datetime(["2016-01-04", "2017-01-04", "2018-01-04"]))
        result = backtest.buy_and_hold(frame, pd.Timestamp("2016-01-01"), pd.Timestamp("2018-12-31"))
        self.assertAlmostEqual(result["total"], 0.21)
        self.assertAlmostEqual(result["per_year"], 0.1, places=2)


class TestRunAndLog(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(backtest, "DATA_DIR", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.prices = {"A.NS": prices(1900, breakout_at=(304, 904, 1504, 1846)), "^NSEI": prices(1900)}
        u = patch.object(backtest, "universe", return_value=("Test list", ["A.NS", "B.NS"]))
        u.start()
        self.addCleanup(u.stop)

    def test_report_counts_variations_and_holdout_uses(self):
        r1 = backtest.run("development", backtest.Settings(hold=20), prices=self.prices)
        self.assertEqual(r1["stocks_missing"], ["B.NS"])
        self.assertEqual(r1["variations_tried"], 1)
        self.assertIsNone(r1["holdout_uses_before"])
        backtest.run("development", backtest.Settings(hold=20), prices=self.prices)
        r3 = backtest.run("development", backtest.Settings(hold=5), prices=self.prices)
        self.assertEqual(r3["variations_tried"], 2)  # repeating the same settings is not a new variation
        h1 = backtest.run("holdout", prices=self.prices)
        self.assertEqual(h1["holdout_uses_before"], 0)
        h2 = backtest.run("holdout", prices=self.prices)
        self.assertEqual(h2["holdout_uses_before"], 1)
        self.assertIn("no longer a fair test", backtest.caveats(h2)[0])
        self.assertEqual(backtest.latest("holdout")["at"], h2["at"])
        text = backtest.report_text(r1)
        self.assertIn("Variations tried so far: 1", text)
        self.assertIn("delisted", text)

    def test_periods_do_not_overlap(self):
        dev = backtest.run("development", prices=self.prices)
        hold = backtest.run("holdout", prices=self.prices)
        self.assertTrue(dev["trades"] and hold["trades"])
        self.assertTrue(all(t["exit"] <= "2022-12-31" for t in dev["trades"]))
        self.assertTrue(all(t["entry"] >= "2023-01-01" for t in hold["trades"]))

    def test_needs_nifty_prices(self):
        with self.assertRaises(ConnectionError):
            backtest.run("development", prices={"A.NS": self.prices["A.NS"]})

    def test_verdict_says_luck_when_evidence_is_thin(self):
        report = {"summary": {"trades": 10, "average_excess": 0.01, "t_stat": 1.2}}
        self.assertIn("may be luck", backtest.verdict(report))
        report["summary"]["t_stat"] = 3.0
        self.assertNotIn("luck", backtest.verdict(report))
        report["summary"]["average_excess"] = -0.01
        self.assertIn("trailed", backtest.verdict(report))



class TestHeadline(unittest.TestCase):
    def report(self, **summary):
        return {"summary": {"trades": 10, **summary}}

    def test_ahead_but_maybe_luck(self):
        self.assertEqual(backtest.headline(self.report(average_excess=0.0075, t_stat=1.03)),
                         "Ahead of the Nifty 50, but it may be luck")

    def test_clearly_behind(self):
        self.assertEqual(backtest.headline(self.report(average_excess=-0.01, t_stat=-2.5)), "Behind the Nifty 50")

    def test_no_trades_or_no_nifty(self):
        self.assertEqual(backtest.headline({"summary": {}}), "No trades in this period")
        self.assertEqual(backtest.headline(self.report(average_excess=None)), "No Nifty 50 prices to compare with")

if __name__ == "__main__":
    unittest.main()
