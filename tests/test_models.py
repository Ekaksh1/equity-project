"""Unit tests for models and pipeline helpers without network calls."""

import unittest
from unittest.mock import patch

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

    def test_equity_ticker_fetch_false_skips_network(self):
        with patch("src.models.yf.Ticker") as mock_yf:
            ticker = EquityTicker(symbol="reliance.ns", fetch=False)
            mock_yf.assert_not_called()
        self.assertEqual(ticker.symbol, "RELIANCE.NS")
        self.assertIsNone(ticker.name)

    def _fetched(self, info):
        with patch("src.models.yf.Ticker") as mock_yf:
            mock_yf.return_value.get_info.return_value = info
            return EquityTicker(symbol="tcs.ns")

    def test_previous_close_saved_with_a_live_price(self):
        ticker = self._fetched({"longName": "TCS", "currentPrice": 102.0, "previousClose": 100.0})
        self.assertEqual((ticker.current_price, ticker.previous_close), (102.0, 100.0))
        self.assertEqual(ticker.to_dict()["previous_close"], 100.0)

    def test_previous_close_left_out_without_a_live_price(self):
        # Yahoo gave no live price, so the app shows the previous close as the price;
        # saving it as the previous close too would show a false 0.0% day's change.
        ticker = self._fetched({"longName": "TCS", "previousClose": 100.0})
        self.assertEqual((ticker.current_price, ticker.previous_close), (100.0, None))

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
                pd.Timestamp("2023-03-31"): [1000.0, None, None, None, None],  # start of the earlier year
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
        self.assertEqual(analysis.f_score, 100.0)
        self.assertEqual(analysis.get_traditional_f_score(), 9)

    def test_fundamental_analysis_misaligned_dates(self):
        financials = pd.DataFrame(
            {
                pd.Timestamp("2025-03-31"): [120.0, 1000.0, 600.0],
                pd.Timestamp("2024-03-31"): [80.0, 900.0, 600.0],
            },
            index=["Net Income", "Total Revenue", "Cost Of Revenue"],
        )
        balance_sheet = pd.DataFrame(
            {
                pd.Timestamp("2025-03-29"): [1000.0, 100.0, 300.0, 100.0, 1000.0],
                pd.Timestamp("2024-03-30"): [1000.0, 200.0, 200.0, 100.0, 1000.0],
                pd.Timestamp("2023-03-28"): [1000.0, None, None, None, None],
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
            {pd.Timestamp("2025-04-01"): [150.0], pd.Timestamp("2024-04-01"): [90.0]},
            index=["Operating Cash Flow"],
        )

        analysis = FundamentalAnalysis(
            symbol="INFY.NS",
            financial_data={
                "financials": financials,
                "balance_sheet": balance_sheet,
                "cash_flow": cash_flow,
                "info": {},
            },
        )
        self.assertEqual(analysis.f_score, 100.0)
        self.assertEqual(analysis.get_traditional_f_score(), 9)
        self.assertEqual(analysis.standard_score, 9)



Y0, Y1, Y2 = pd.Timestamp("2026-03-31"), pd.Timestamp("2025-03-31"), pd.Timestamp("2024-03-31")


def _statements(quarters=None):
    """Two good years, except Yahoo left this year's revenue blank (as for NESTLEIND.NS)."""
    data = {
        "financials": pd.DataFrame(
            {Y0: [120.0, float("nan"), 600.0], Y1: [80.0, 900.0, 600.0]},
            index=["Net Income", "Operating Revenue", "Cost Of Revenue"],
        ),
        "balance_sheet": pd.DataFrame(
            {
                Y0: [1000.0, 100.0, 300.0, 100.0, 1000.0],
                Y1: [1000.0, 200.0, 200.0, 100.0, 1000.0],
                Y2: [1000.0, None, None, None, None],
            },
            index=["Total Assets", "Long Term Debt", "Current Assets", "Current Liabilities", "Ordinary Shares Number"],
        ),
        "cash_flow": pd.DataFrame({Y0: [150.0], Y1: [90.0]}, index=["Operating Cash Flow"]),
        "info": {},
    }
    if quarters is not None:
        data["quarterly_financials"] = pd.DataFrame(
            {pd.Timestamp(day): [value] for day, value in quarters}, index=["Operating Revenue"]
        )
    return data


FOUR_QUARTERS = [("2026-03-31", 260.0), ("2025-12-31", 250.0), ("2025-09-30", 250.0), ("2025-06-30", 240.0)]


class TestQuarterlyRevenue(unittest.TestCase):
    def _signals(self, quarters=None):
        return FundamentalAnalysis(symbol="NESTLEIND.NS", financial_data=_statements(quarters))._calc_signals()

    def test_blank_yearly_revenue_leaves_efficiency_unknown(self):
        signals = self._signals()
        self.assertIsNone(signals["Higher gross margin"])
        self.assertIsNone(signals["Higher asset turnover"])

    def test_four_quarters_fill_blank_yearly_revenue(self):
        # 260+250+250+240 = 1000 against 900 last year: margin and turnover both rise.
        signals = self._signals(FOUR_QUARTERS)
        self.assertIs(signals["Higher gross margin"], True)
        self.assertIs(signals["Higher asset turnover"], True)

    def test_fewer_than_four_quarters_in_the_year_are_not_used(self):
        self.assertIsNone(self._signals(FOUR_QUARTERS[:3])["Higher gross margin"])

    def test_quarters_from_another_year_are_not_used(self):
        late = [("2026-06-30", 270.0)] + FOUR_QUARTERS[:3]
        self.assertIsNone(self._signals(late)["Higher gross margin"])

    def test_a_blank_quarter_is_not_used(self):
        gap = FOUR_QUARTERS[:3] + [("2025-06-30", float("nan"))]
        self.assertIsNone(self._signals(gap)["Higher gross margin"])

    def test_known_yearly_revenue_is_kept(self):
        data = _statements([(d, 1.0) for d, _ in FOUR_QUARTERS])
        data["financials"].loc["Operating Revenue", Y0] = 1000.0
        signals = FundamentalAnalysis(symbol="X.NS", financial_data=data)._calc_signals()
        self.assertIs(signals["Higher gross margin"], True)

    def test_fetch_saves_quarterly_statements_and_empty_quarters_are_fine(self):
        frame = pd.DataFrame({Y0: [1.0]}, index=["Net Income"])
        with patch("src.models.yf.Ticker") as mock_yf, patch("src.models.pd.to_pickle"), \
                patch("src.models.FILE_DIR") as folder:
            folder.__truediv__.return_value.__truediv__.return_value.exists.return_value = False
            t = mock_yf.return_value
            t.financials = t.balance_sheet = t.cashflow = frame
            t.quarterly_financials = pd.DataFrame()
            data = FundamentalAnalysis._fetch_financial_data("NESTLEIND.NS")
        self.assertIn("quarterly_financials", data)


if __name__ == "__main__":
    unittest.main()
