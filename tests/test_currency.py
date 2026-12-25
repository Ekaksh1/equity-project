"""Tests for currencies, value stocks and the rupee market-cap cutoff (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import currency, pipeline, results, settings, views
from src.models import EquityTicker
from tests.helpers import (
    read_results,
    temp_store,
    write_results,
)


class TestCurrency(unittest.TestCase):
    def setUp(self):
        currency._RATES.clear()

    def test_listing_currency_prefers_yahoo_then_the_symbol(self):
        self.assertEqual(currency.listing_currency("TCS.NS"), "INR")
        self.assertEqual(currency.listing_currency("RELIANCE.BO", None), "INR")
        self.assertEqual(currency.listing_currency("AAPL"), "USD")
        self.assertEqual(currency.listing_currency("SAP.DE", "eur"), "EUR")
        self.assertEqual(currency.listing_currency("TCS.NS", float("nan")), "INR")

    def test_signs(self):
        self.assertEqual(currency.currency_sign("TCS.NS"), "₹")
        self.assertEqual(currency.currency_sign("AAPL"), "$")
        self.assertEqual(currency.currency_sign("SAP.DE", "EUR"), "€")
        self.assertEqual(currency.currency_sign("NESN.SW", "CHF"), "CHF ")

    def test_rupees_need_no_rate(self):
        with patch.object(currency, "_fetch_rate", side_effect=AssertionError("no network")):
            self.assertEqual(currency.inr_rate("INR"), 1.0)

    def test_rate_is_fetched_once(self):
        with patch.object(currency, "_fetch_rate", return_value=84.0) as fetch:
            self.assertEqual(currency.inr_rate("USD"), 84.0)
            self.assertEqual(currency.inr_rate("usd"), 84.0)
        fetch.assert_called_once_with("USD")

    def test_failed_rate_is_none(self):
        with patch.object(currency, "_fetch_rate", side_effect=RuntimeError("offline")):
            self.assertIsNone(currency.inr_rate("USD"))

    def test_market_cap_text(self):
        self.assertEqual(results.format_market_cap(2.5e12, "TCS.NS"), "₹250,000 cr")
        self.assertEqual(results.format_market_cap(2.5e12, "AAPL", "USD"), "$2,500.0B")
        self.assertEqual(results.format_market_cap(float("nan"), "AAPL"), "N/A")

    def test_money_uses_the_saved_currency(self):
        self.assertEqual(results.currency_for("SAP.DE", "EUR"), "€")
        self.assertEqual(results.currency_for("TCS.NS"), "₹")


class TestValueStocks(unittest.TestCase):
    def test_cheapest_fifth(self):
        flags = results.cheapest_fifth(pd.Series([float(n) for n in range(1, 11)]))
        self.assertEqual(flags.tolist(), [True, True] + [False] * 8)

    def test_rounds_up_and_keeps_ties(self):
        flags = results.cheapest_fifth(pd.Series([3.0, 1.0, 1.0, 5.0, 6.0, 7.0]))  # 6 stocks: 2 cheapest, tie
        self.assertEqual(flags.tolist(), [False, True, True, False, False, False])
        self.assertEqual(results.cheapest_fifth(pd.Series([2.0, 4.0])).tolist(), [True, False])

    def test_missing_or_negative_book_is_never_value(self):
        flags = results.cheapest_fifth(pd.Series([None, -1.0, 0.0, 2.0, 3.0]))
        self.assertEqual(flags.tolist(), [False, False, False, True, False])
        self.assertEqual(results.cheapest_fifth(pd.Series([None, None], dtype=float)).tolist(), [False, False])

    def test_value_chip_and_max_pb_filter(self):
        df = pd.DataFrame({
            "symbol": ["A.NS", "B.NS", "C.NS"], "name": ["A", "B", "C"], "sector": [None] * 3,
            "breakout": [False] * 3, "F-Score": [5, 5, 5], "price_to_book": [1.0, 4.0, None],
            "value": [True, False, False],
        })
        self.assertEqual(views.CHIP_LABELS["value"], "Value")
        self.assertEqual(views.chip_filter(df, "value", set())["symbol"].tolist(), ["A.NS"])
        self.assertEqual(views.chip_counts(df, set())["value"], 1)
        kept = results.filter_results(df, max_pb=2)
        self.assertEqual(kept["symbol"].tolist(), ["A.NS"])
        self.assertEqual(len(results.filter_results(df)), 3)

    def test_rows_carry_pb_and_currency(self):
        df = pd.DataFrame({
            "symbol": ["SAP.DE"], "name": ["SAP"], "sector": [None], "current_price": [200.0],
            "previous_close": [None], "F-Score": [6], "F-Score Status": ["Scored"], "Classic Breakout Date": [None],
            "breakout": [False], "pe_ratio": [30.0], "support": [None], "resistance": [None],
            "market_capitalization": [2e11], "price_to_book": [5.678], "currency": ["EUR"], "value": [False],
        })
        row = results.table_rows(df)[0]
        self.assertEqual((row["pb"], row["currency"]), (5.68, "EUR"))


class TestYahooFields(unittest.TestCase):
    def test_price_to_book_and_currencies_are_saved(self):
        info = {"longName": "Infosys", "currentPrice": 1085.0, "priceToBook": 4.5097,
                "currency": "INR", "financialCurrency": "USD"}
        with patch("src.models.yf.Ticker") as mock_yf:
            mock_yf.return_value.get_info.return_value = info
            data = EquityTicker(symbol="INFY.NS").to_dict()
        self.assertEqual((data["price_to_book"], data["currency"], data["financial_currency"]), (4.5097, "INR", "USD"))
        for column in ("price_to_book", "currency", "financial_currency"):
            self.assertIn(column, pipeline.INFO_COLUMNS)


class TestRupeeCutoff(unittest.TestCase):
    def setUp(self):
        currency._RATES.clear()

    def score(self, rate):
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "processed.xlsx"
            write_results(pd.DataFrame({
                "symbol": ["BIG.NS", "AAPL", "SMALL"], "market_capitalization": [2000, 30, 5],
                "currency": ["INR", "USD", None],
            }), xlsx)
            scored = []

            class FakeAnalysis:
                financial_data: dict = {}
                def __init__(self, symbol):
                    scored.append(symbol)
                    self.f_score, self.standard_score, self.signals, self.details, self.status = 50.0, 5, {}, {}, "ok"

            with temp_store(xlsx), \
                    patch.dict(settings._run_values, {"mcap_cutoff": 1000}), \
                    patch.object(pipeline, "FundamentalAnalysis", FakeAnalysis), \
                    patch.object(currency, "_fetch_rate", side_effect=rate):
                pipeline.calculate_f1_scores()
                status = read_results(xlsx).set_index("symbol")["F-Score Status"]
        return scored, status

    def test_other_currencies_are_converted_to_rupees(self):
        scored, status = self.score(lambda cur: 84.0)
        self.assertEqual(scored, ["BIG.NS", "AAPL"])  # $30 is ₹2,520; $5 is ₹420
        self.assertEqual(status["SMALL"], "Not scored: market cap below cutoff")

    def test_without_a_rate_the_stock_is_not_scored(self):
        scored, status = self.score(RuntimeError("offline"))
        self.assertEqual(scored, ["BIG.NS"])
        self.assertEqual(status["AAPL"], "Not scored: no USD to INR rate for the market-cap cutoff")


if __name__ == "__main__":
    unittest.main()
