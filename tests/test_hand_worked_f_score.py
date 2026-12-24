"""One company worked through all nine F-Score checks by hand (Piotroski 2000), no network.

Figures in billions of rupees. Years end 31 March: "now" is FY2026, "before" FY2025, and the
balance sheet also has FY2024, because ratios divide by assets at the start of each year.

    Total assets          FY2026 1,100    FY2025 1,000    FY2024 800
    Net income                     120              72
    Operating cash flow            150
    Long-term debt                 210             180
    Current assets / liabilities   500 / 250       450 / 200
    Shares (billions)              5.0             4.8
    Revenue / cost of revenue      880 / 528       600 / 390

By hand:
    1 Positive ROA            120 / 1,000 (start of FY2026)        = 12.0%            pass
    2 Rising ROA              12.0% now; 72 / 800 = 9.0% before                       pass
    3 Positive cash flow      150                                                     pass
    4 Cash flow above profit  150 > 120                                               pass
    5 Lower debt ratio        210 / ((1,100 + 1,000) / 2) = 20.00%; 180 / ((1,000 + 800) / 2)
                              = 20.00%. Equal is not lower                            fail
    6 Higher current ratio    500 / 250 = 2.00; 450 / 200 = 2.25                      fail
    7 No new shares           5.0 > 4.8                                               fail
    8 Higher gross margin     (880 - 528) / 880 = 40.0%; (600 - 390) / 600 = 35.0%    pass
    9 Higher asset turnover   880 / 1,000 = 0.88; 600 / 800 = 0.75                    pass

F-Score 6 of 9. Weighted: profitability 50 of 50 (checks 1-4), debt and liquidity 0 of 30
(5-7), efficiency 20 of 20 (8-9) = 70.
"""

import unittest

import pandas as pd

from src.models import FundamentalAnalysis

B = 1e9
NOW, BEFORE, START = (pd.Timestamp(f"{year}-03-31") for year in (2026, 2025, 2024))


def statements() -> dict[str, pd.DataFrame]:
    def table(rows: dict, years) -> pd.DataFrame:
        return pd.DataFrame({k: [v * B if v is not None else None for v in values] for k, values in rows.items()},
                            index=years, dtype=float).T

    return {
        "financials": table({"Net Income": [120, 72], "Total Revenue": [880, 600], "Cost Of Revenue": [528, 390]},
                            [NOW, BEFORE]),
        "balance_sheet": table({
            "Total Assets": [1100, 1000, 800], "Long Term Debt": [210, 180, None],
            "Current Assets": [500, 450, None], "Current Liabilities": [250, 200, None],
            "Ordinary Shares Number": [5.0, 4.8, None],
        }, [NOW, BEFORE, START]),
        "cash_flow": table({"Operating Cash Flow": [150, 110]}, [NOW, BEFORE]),
    }


class TestHandWorkedExample(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.a = FundamentalAnalysis("HAND.NS", statements())

    def check(self, name, passed, figures):
        self.assertIs(self.a.signals[name], passed, name)
        self.assertEqual(self.a.details[name], figures, name)

    def test_1_positive_roa(self):
        self.check("Positive ROA", True, "12.0%")

    def test_2_rising_roa(self):
        self.check("Rising ROA", True, "12.0%, was 9.0%")

    def test_3_positive_cash_flow(self):
        self.check("Positive cash flow", True, "150.0B")

    def test_4_cash_flow_above_profit(self):
        self.check("Cash flow above profit", True, "150.0B cash, 120.0B profit")

    def test_5_an_unchanged_debt_ratio_is_not_lower(self):
        self.check("Lower debt ratio", False, "20.00% of assets, was 20.00%")

    def test_6_higher_current_ratio(self):
        self.check("Higher current ratio", False, "2.00, was 2.25")

    def test_7_no_new_shares(self):
        self.check("No new shares", False, "5.0000B shares, was 4.8000B")

    def test_8_higher_gross_margin(self):
        self.check("Higher gross margin", True, "40.0%, was 35.0%")

    def test_9_higher_asset_turnover(self):
        self.check("Higher asset turnover", True, "0.88, was 0.75")

    def test_scores(self):
        self.assertEqual(self.a.standard_score, 6)
        self.assertAlmostEqual(self.a.f_score, 70.0)
        self.assertEqual(self.a.status, "6 of 9 passed")


if __name__ == "__main__":
    unittest.main()
