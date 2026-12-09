"""Unit tests for models and pipeline helpers without network calls."""

import unittest

import pandas as pd

from src.models import EquityTicker, FundamentalAnalysis


class TestModels(unittest.TestCase):
    def test_equity_ticker_without_network(self):
        ticker = EquityTicker(
            symbol="tcs.ns",
            name="Tata Consultancy Services",
            sector="Technology",
            industry="IT Services",
            market_capitalization=100_000_000_000,
        )
        self.assertEqual(ticker.symbol, "TCS.NS")
        self.assertTrue(ticker.is_valid())
        self.assertEqual(ticker.to_dict()["sector"], "Technology")

    def test_fundamental_analysis_f_score(self):
        dates = [pd.Timestamp("2025-03-31"), pd.Timestamp("2024-03-31")]
        financials = pd.DataFrame(
            {
                dates[0]: [120.0, 1000.0, 600.0],
                dates[1]: [80.0, 900.0, 600.0],
            },
            index=["Net Income", "Total Revenue", "Cost Of Revenue"],
        )
        balance_sheet = pd.DataFrame(
            {
                dates[0]: [1000.0, 100.0, 300.0, 100.0, 1000.0],
                dates[1]: [1000.0, 200.0, 200.0, 100.0, 1000.0],
            },
            index=[
                "Total Assets",
                "Long Term Debt",
                "Current Assets",
                "Current Liabilities",
                "Ordinary Shares Number",
            ],
        )
        cash_flow = pd.DataFrame(
            {dates[0]: [150.0], dates[1]: [90.0]},
            index=["Operating Cash Flow"],
        )

        analysis = FundamentalAnalysis(
            symbol="TCS.NS",
            financial_data={
                "financials": financials,
                "balance_sheet": balance_sheet,
                "cash_flow": cash_flow,
                "info": {},
            },
        )
        self.assertIsNotNone(analysis.f_score)
        self.assertGreater(analysis.f_score, 0.0)
        self.assertEqual(analysis.get_traditional_f_score(), 9)


if __name__ == "__main__":
    unittest.main()
