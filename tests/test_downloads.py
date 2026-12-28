"""Tests for retries, the statement cache and batched price downloads (no network)."""

import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pandas as pd
from yfinance.exceptions import YFRateLimitError

from src import models, pipeline
from src.models import (
    EquityTicker,
    FundamentalAnalysis,
    YahooRateLimited,
    call_yahoo,
    prefetch_prices,
)
from tests.helpers import (
    temp_store,
    write_results,
)


class Quiet(unittest.TestCase):
    """No real waiting, and caches in a temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.sleeps = []
        for p in (
            patch.object(models, "FILE_DIR", self.folder),
            patch.object(models.time, "sleep", self.sleeps.append),
            patch.object(models.api_rate_limiter, "wait_if_needed"),
        ):
            p.start()
            self.addCleanup(p.stop)


class TestRetries(Quiet):
    def test_waits_longer_each_time_then_succeeds(self):
        calls = iter([YFRateLimitError(), YFRateLimitError(), "data"])

        def fetch():
            result = next(calls)
            if isinstance(result, Exception):
                raise result
            return result

        self.assertEqual(call_yahoo(fetch, "test"), "data")
        self.assertEqual(self.sleeps, [10, 30])

    def test_gives_up_with_a_clear_message(self):
        def fetch():
            raise YFRateLimitError()

        with self.assertRaisesRegex(YahooRateLimited, "Wait an hour"):
            call_yahoo(fetch, "test")
        self.assertEqual(self.sleeps, list(models.RATE_LIMIT_WAITS))

    def test_other_errors_are_not_retried(self):
        fetch = MagicMock(side_effect=ValueError("bad symbol"))
        with self.assertRaises(ValueError):
            call_yahoo(fetch, "test")
        self.assertEqual(fetch.call_count, 1)

    def test_a_lasting_limit_stops_the_run_instead_of_failing_each_stock(self):
        csv = self.folder / "symbols.csv"
        csv.write_text("SYMBOL\nTCS\nINFY\n", encoding="utf-8")
        failures = {}
        with patch("src.models.yf.Ticker") as yahoo, \
                temp_store(self.folder / "p.xlsx"):
            yahoo.return_value.get_info.side_effect = YFRateLimitError()
            with self.assertRaises(YahooRateLimited):
                pipeline.gather_equity_info(str(csv), failures=failures)
        self.assertEqual(yahoo.return_value.get_info.call_count, len(models.RATE_LIMIT_WAITS) + 1)  # first stock only
        self.assertEqual(failures, {})

    def test_scoring_and_scans_stop_too(self):
        xlsx = self.folder / "p.xlsx"
        write_results(pd.DataFrame({
            "symbol": ["TCS.NS"], "market_capitalization": [1e13], "sector": ["Technology"],
            "industry": ["IT Services"], "F-Score": [5],
        }), xlsx)
        limited = patch.object(FundamentalAnalysis, "_fetch_financial_data",
                               staticmethod(MagicMock(side_effect=YahooRateLimited("limited"))))
        with temp_store(xlsx), limited:
            with self.assertRaises(YahooRateLimited):
                pipeline.calculate_f1_scores()
        prices = patch.object(EquityTicker, "get_historical_data", MagicMock(side_effect=YahooRateLimited("limited")))
        with temp_store(xlsx), prices:
            with self.assertRaises(YahooRateLimited):
                pipeline.scan_breakouts()
            with self.assertRaises(YahooRateLimited):
                pipeline.scan_swings()


def statements() -> MagicMock:
    ticker = MagicMock()
    frame = pd.DataFrame({"2026": [1.0]}, index=["Net Income"])
    for name in ("financials", "balance_sheet", "cashflow"):
        setattr(type(ticker), name, PropertyMock(return_value=frame))
    return ticker


class TestStatementCache(Quiet):
    def test_statements_are_reused_for_a_week(self):
        with patch("src.models.yf.Ticker", return_value=statements()) as yahoo:
            first = FundamentalAnalysis._fetch_financial_data("TCS.NS")
            again = FundamentalAnalysis._fetch_financial_data("TCS.NS")
        self.assertEqual(yahoo.call_count, 1)
        self.assertEqual(list(again), ["financials", "balance_sheet", "cash_flow", "quarterly_financials"])
        self.assertTrue(again["quarterly_financials"].empty)  # the fake has no quarterly table
        self.assertTrue(first["financials"].equals(again["financials"]))

        cache = self.folder / "statements_cache" / "TCS.NS.pkl"
        eight_days_ago = time.time() - 8 * 86400
        os.utime(cache, (eight_days_ago, eight_days_ago))
        with patch("src.models.yf.Ticker", return_value=statements()) as yahoo:
            FundamentalAnalysis._fetch_financial_data("TCS.NS")
        self.assertEqual(yahoo.call_count, 1)

    def test_incomplete_statements_are_not_saved(self):
        ticker = statements()
        type(ticker).cashflow = PropertyMock(return_value=pd.DataFrame())
        with patch("src.models.yf.Ticker", return_value=ticker), self.assertRaises(ValueError):
            FundamentalAnalysis._fetch_financial_data("TCS.NS")
        self.assertFalse((self.folder / "statements_cache" / "TCS.NS.pkl").exists())


def batch(*names: str) -> pd.DataFrame:
    index = pd.date_range("2026-12-01", periods=5, freq="D")  # batch downloads have no time zone
    frames = {n: pd.DataFrame({"Open": 1.0, "High": 2.0, "Low": 0.5, "Close": 1.5, "Volume": 100}, index=index)
              for n in names}
    return pd.concat(frames, axis=1)


class TestBatchPrices(Quiet):
    def test_batch_fills_the_price_cache(self):
        with patch("src.models.yf.download", return_value=batch("TCS.NS", "AAPL")) as download:
            saved = prefetch_prices(["TCS.NS", "AAPL.US", "MISSING.NS"])
        self.assertEqual(saved, 2)
        self.assertEqual(download.call_args.args[0], ["TCS.NS", "AAPL", "MISSING.NS"])
        tcs = pd.read_pickle(models.price_cache_file("TCS.NS"))
        self.assertEqual(str(tcs.index.tz), "Asia/Kolkata")
        self.assertEqual(str(pd.read_pickle(models.price_cache_file("AAPL.US")).index.tz), "America/New_York")
        self.assertFalse(models.price_cache_file("MISSING.NS").exists())

        # The scans then read the saved prices without asking Yahoo again.
        with patch("src.models.yf.Ticker") as yahoo:
            hist = EquityTicker("TCS.NS", fetch=False).get_historical_data()
        yahoo.assert_not_called()
        self.assertEqual(len(hist), 5)

    def test_current_prices_are_not_downloaded_again(self):
        with patch("src.models.yf.download", return_value=batch("TCS.NS")):
            prefetch_prices(["TCS.NS"])
        with patch("src.models.yf.download", return_value=batch("INFY.NS")) as download:
            prefetch_prices(["TCS.NS", "INFY.NS"])
        self.assertEqual(download.call_args.args[0], ["INFY.NS"])

    def test_large_lists_are_split(self):
        symbols = [f"S{i}.NS" for i in range(models.PRICE_BATCH_SIZE + 5)]
        with patch("src.models.yf.download", return_value=pd.DataFrame()) as download:
            prefetch_prices(symbols)
        self.assertEqual([len(c.args[0]) for c in download.call_args_list], [models.PRICE_BATCH_SIZE, 5])

    def test_a_failed_batch_is_not_fatal(self):
        with patch("src.models.yf.download", side_effect=ConnectionError("offline")):
            self.assertEqual(prefetch_prices(["TCS.NS"]), 0)


if __name__ == "__main__":
    unittest.main()
