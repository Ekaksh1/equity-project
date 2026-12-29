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
    volume = np.full(days, 1e7)  # about 100 crore rupees a day, so never thin
    for i in breakout_at:
        close[i:] += 6
        volume[i] = 5e7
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
        self.assertIsNone(s["average_edge"])  # no average-stock figures given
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
        self.assertEqual(r1["variations_tried"], 4)  # one per signal
        self.assertIsNone(r1["holdout_uses_before"])
        backtest.run("development", backtest.Settings(hold=20), prices=self.prices)
        r3 = backtest.run("development", backtest.Settings(hold=5), prices=self.prices)
        self.assertEqual(r3["variations_tried"], 8)  # repeating the same settings is not a new variation
        h1 = backtest.run("holdout", prices=self.prices)
        self.assertEqual(h1["holdout_uses_before"], 0)
        h2 = backtest.run("holdout", prices=self.prices)
        self.assertEqual(h2["holdout_uses_before"], 1)
        self.assertIn("no longer a fair test", backtest.caveats(h2)[0])
        self.assertEqual(backtest.latest("holdout")["at"], h2["at"])
        text = backtest.report_text(r1)
        self.assertIn("Variations tried so far: 4", text)
        self.assertIn("delisted", text)

    def test_periods_do_not_overlap(self):
        dev = backtest.run("development", prices=self.prices)
        hold = backtest.run("holdout", prices=self.prices)
        dev_trades = [t for s in dev["signals"] for t in s["trades"]]
        hold_trades = [t for s in hold["signals"] for t in s["trades"]]
        self.assertTrue(dev_trades and hold_trades)
        self.assertTrue(all(t["exit"] <= "2022-12-31" for t in dev_trades))
        self.assertTrue(all(t["entry"] >= "2023-01-01" for t in hold_trades))

    def test_every_run_tests_all_three_signals(self):
        report = backtest.run("development", prices=self.prices)
        self.assertEqual([s["key"] for s in report["signals"]],
                         ["breakout", "near_high", "near_high_volume", "low_volatility"])
        self.assertIn("low_volatility", report["signals_tried"])
        text = backtest.report_text(report)
        self.assertIn("Near 52-week high", text)
        self.assertIn("Low price swings", text)

    def test_pledge_row_only_once_its_filings_are_downloaded(self):
        from src import pledge_test
        report = backtest.run("development", prices=self.prices)
        self.assertNotIn("pledged", [s["key"] for s in report["signals"]])
        pledge_test._save({"A.NS": [{"quarter": "2017-03-31", "public": "2017-04-20", "promoter": 100,
                                     "pledged": 40, "kind": "encumbered"}]}, pledge_test.history_file())
        report = backtest.run("development", prices=self.prices)
        self.assertEqual(report["signals"][-1]["key"], "pledged")
        self.assertIn("pledged", report["signals_tried"])

    def test_old_reports_and_log_entries(self):
        folder = backtest._folder()
        (folder / "latest_development.json").write_text('{"summary": {"trades": 3}}', encoding="utf-8")
        self.assertIsNone(backtest.latest("development"))  # made before signals were compared
        (folder / "log.json").write_text(
            '[{"at": "2026-12-01", "period": "development", "settings": {"hold": 20}, "universe": "Nifty 50"}]',
            encoding="utf-8")
        report = backtest.run("development", prices=self.prices)
        self.assertEqual(report["variations_tried"], 5)  # the old run tried one signal, this one four

    def test_needs_nifty_prices(self):
        with self.assertRaises(ConnectionError):
            backtest.run("development", prices={"A.NS": self.prices["A.NS"]})

    def test_verdict_says_luck_when_evidence_is_thin(self):
        s = {"trades": 10, "average_edge": 0.01, "t_edge": 1.2}
        self.assertEqual(backtest.verdict(s), "Ahead, but may be luck")
        self.assertFalse(backtest.holds_up(s))
        s["t_edge"] = 2.0
        self.assertEqual(backtest.verdict(s), "Ahead")
        self.assertTrue(backtest.holds_up(s))
        s.update(average_edge=-0.01, t_edge=-3.0)
        self.assertEqual(backtest.verdict(s), "Behind")
        self.assertFalse(backtest.holds_up(s))
        s.update(average_edge=0.0007, t_edge=-0.83)  # ahead by trade, behind by month
        self.assertEqual(backtest.verdict(s), "No clear gap")
        self.assertEqual(backtest.verdict({"trades": 0}), "No trades")
        self.assertEqual(backtest.verdict({"trades": 3, "average_edge": None}), "Nothing to compare with")



class TestHeadline(unittest.TestCase):
    def report(self, *results, period="development"):
        return {"period": period, "signals": [
            {"title": title, "summary": {"trades": 10, "average_edge": edge, "t_edge": t}}
            for title, edge, t in results]}

    def test_names_what_passed(self):
        self.assertEqual(backtest.headline(self.report(("Breakout", 0.01, 1.0), ("Near high", 0.01, 2.4))),
                         "Near high beat the average stock")

    def test_nothing_passed(self):
        self.assertEqual(backtest.headline(self.report(("Breakout", 0.01, 1.0))), "No signal clearly beat the average stock")

    def test_the_final_check_only_asks_if_it_is_still_ahead(self):
        self.assertEqual(backtest.headline(self.report(("Breakout", 0.01, 0.5), ("Near high", -0.01, -1.0), period="holdout")),
                         "Breakout stayed ahead of the average stock")


class TestSignals(unittest.TestCase):
    def test_near_high_fires_on_the_day_it_moves_close(self):
        close = np.r_[np.full(210, 100.0), np.full(10, 80.0), np.full(5, 95.0)]
        index = pd.bdate_range("2016-01-01", periods=len(close))
        volume = np.full(len(close), 1e7)
        hist = pd.DataFrame({"Open": close, "High": close, "Low": close, "Close": close, "Volume": volume}, index=index)
        settings = backtest.Settings()
        flags = backtest.signal_flags("near_high", hist, settings)
        self.assertEqual(list(np.flatnonzero(flags)), [220])  # not session 200, when a year's high is first known
        self.assertFalse(backtest.signal_flags("near_high_volume", hist, settings).any())  # usual volume
        hist.iloc[220, hist.columns.get_loc("Volume")] = 2e7
        self.assertEqual(list(np.flatnonzero(backtest.signal_flags("near_high_volume", hist, settings))), [220])

    def test_thin_stocks_are_skipped_using_only_the_past(self):
        hist = prices(140, breakout_at=(100,))
        hist["Volume"] /= 1e4
        hist.iloc[110:, hist.columns.get_loc("Volume")] *= 1e5  # busy later, thin at the signal
        args = ("X.NS", hist, prices(400), hist.index[0], hist.index[109])
        self.assertEqual(backtest.stock_trades(*args, backtest.Settings(hold=5, volume_floor=10e7)), [])
        self.assertTrue(backtest.stock_trades(*args, backtest.Settings(hold=5, volume_floor=0)))


class TestAverageStock(unittest.TestCase):
    def frame(self, opens, closes, volume=1e7):
        index = pd.bdate_range("2016-01-04", periods=len(opens))
        return pd.DataFrame({"Open": opens, "Close": closes, "Volume": volume}, index=index).astype(float)

    def test_averages_the_stocks_that_were_not_thin(self):
        stocks = {"A": self.frame([100, 100, 100], [100, 100, 110]), "B": self.frame([100, 100, 100], [100, 100, 130]),
                  "THIN": self.frame([100, 100, 100], [100, 100, 900], volume=1)}
        days = stocks["A"].index
        average = backtest.AverageStock(stocks, volume_floor=10e7)
        self.assertAlmostEqual(average.between(days[1], days[2]), 0.20)
        self.assertIsNone(average.between(days[0], days[2]))  # nothing known before the first day

    def test_trades_carry_the_gap_to_it(self):
        hist = prices(140, breakout_at=(100,))
        average = backtest.AverageStock({"X.NS": hist}, volume_floor=0)
        trade = backtest.stock_trades("X.NS", hist, prices(400), hist.index[0], hist.index[-1],
                                      backtest.Settings(hold=5), average=average)[0]
        self.assertAlmostEqual(trade["average_stock"], trade["gross"])
        self.assertAlmostEqual(trade["edge"], trade["net"] - trade["gross"])  # only the costs


class TestOverlap(unittest.TestCase):
    def test_overlapping_months_lower_the_t_value(self):
        wave = pd.Series(0.01 + 0.03 * np.sin(np.arange(60) / 6))  # neighbouring months move together
        self.assertLess(backtest.month_t(wave, overlap=3), backtest.month_t(wave, overlap=0))
        jagged = pd.Series(0.01 + 0.03 * (-1.0) ** np.arange(60))
        self.assertAlmostEqual(backtest.month_t(jagged, overlap=3), backtest.month_t(jagged, overlap=0))  # never raised


class TestYahooNames(unittest.TestCase):
    def test_backtest_download_asks_yahoo_for_its_names_and_keeps_ours(self):
        days = pd.date_range("2020-01-01", periods=3)
        frame = pd.DataFrame(
            {(n, c): [1.0, 2.0, 3.0] for n in ("BAGMANE-RR.NS", "AAPL") for c in ("Open", "Close", "Volume")},
            index=days,
        )
        frame.columns = pd.MultiIndex.from_tuples(frame.columns)
        with patch("src.backtest.yf.download", return_value=frame) as download:
            prices = backtest._download(["BAGMANE.NS", "AAPL.US"])
        self.assertEqual(sorted(download.call_args.args[0]), ["AAPL", "BAGMANE-RR.NS"])
        self.assertEqual(sorted(prices), ["AAPL.US", "BAGMANE.NS"])

    def test_data_check_asks_yahoo_for_its_name(self):
        from src import data_check
        with patch("src.data_check.yf.Ticker") as ticker:
            ticker.return_value.get_info.return_value = {}
            try:
                data_check.check_stock("BAGMANE.NS")
            except Exception:
                pass
        ticker.assert_called_once_with("BAGMANE-RR.NS")


if __name__ == "__main__":
    unittest.main()
