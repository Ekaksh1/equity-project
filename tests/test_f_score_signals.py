"""Tests for pass/fail/unknown F-Score signals and financial companies (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import pipeline, settings
from src.config import F_SCORE_COLUMN as SCORE
from src.config import (
    F_SCORE_NOT_APPLICABLE,
    F_SCORE_STATUS_COLUMN,
)
from src.config import WEIGHTED_SCORE_COLUMN as WEIGHTED
from src.models import (
    SIGNALS,
    EquityTicker,
    FundamentalAnalysis,
    f_score_applies,
    with_standard_scores,
)
from tests.helpers import (
    read_results,
    temp_store,
    write_results,
)

YEARS = [pd.Timestamp("2026-03-31"), pd.Timestamp("2025-03-31")]
# The balance sheet has a third year: the paper divides by assets at the start of each year.
BALANCE_YEARS = [*YEARS, pd.Timestamp("2024-03-31")]


def _statements(**changes) -> dict:
    """Company that passes all nine signals; override rows, or pass None to remove one.

    Balance-sheet rows given two values have no figure for the third year.
    """
    tables = {
        "financials": {"Net Income": [120, 80], "Operating Revenue": [1100, 900], "Cost Of Revenue": [600, 600]},
        "balance_sheet": {
            "Total Assets": [1000, 1000, 1000], "Long Term Debt": [100, 200], "Current Assets": [300, 200],
            "Current Liabilities": [100, 100], "Ordinary Shares Number": [1000, 1000],
        },
        "cash_flow": {"Operating Cash Flow": [150, 90]},
    }
    changes = {k.replace("_", " "): v for k, v in changes.items()}
    out = {}
    for table, rows in tables.items():
        rows = {**rows, **{k: v for k, v in changes.items() if k in rows}}
        if table == "balance_sheet":
            rows.update({k: v for k, v in changes.items() if "Lease" in k})
        years = BALANCE_YEARS if table == "balance_sheet" else YEARS
        rows = {k: list(v) + [None] * (len(years) - len(v)) for k, v in rows.items() if v is not None}
        out[table] = pd.DataFrame(rows, index=years, dtype=float).T
    return out


def _analyse(**changes) -> FundamentalAnalysis:
    return FundamentalAnalysis("TEST.NS", _statements(**changes))


class TestSignals(unittest.TestCase):
    def test_all_pass(self):
        a = _analyse()
        self.assertEqual(set(a.signals), set(SIGNALS))
        self.assertTrue(all(v is True for v in a.signals.values()), a.signals)
        self.assertEqual((a.f_score, a.status), (100.0, "9 of 9 passed"))
        self.assertEqual(a.standard_score, 9)

    def test_standard_score_counts_passes(self):
        a = _analyse(Net_Income=[70, 80], Cost_Of_Revenue=[900, 600])  # fails Rising ROA and gross margin
        self.assertEqual(a.standard_score, 7)
        self.assertIsNone(_analyse(Cost_Of_Revenue=None, Current_Assets=None, Long_Term_Debt=None).standard_score)

    def test_ratios_use_assets_at_the_start_of_the_year(self):
        # Assets tripled during the latest year. On start-of-year assets (Piotroski 2000), return on
        # assets rose from 8% to 12% and turnover from 0.9 to 1.1; on year-end assets both fell.
        a = _analyse(Total_Assets=[3000, 1000, 1000])
        self.assertTrue(a.signals["Rising ROA"])
        self.assertTrue(a.signals["Higher asset turnover"])
        self.assertEqual(a.details["Rising ROA"], "12.0%, was 8.0%")
        self.assertEqual(a.details["Higher asset turnover"], "1.10, was 0.90")

    def test_debt_ratio_uses_average_assets(self):
        # Debt 100 against average assets (3000 + 1000) / 2 = 2000 is 5%; the year before, 100
        # against (1000 + 1000) / 2 is 10%. On year-end assets it would be 3.33% and 10%.
        a = _analyse(Total_Assets=[3000, 1000, 1000], Long_Term_Debt=[100, 100])
        self.assertEqual(a.details["Lower debt ratio"], "5.00% of assets, was 10.00%")
        self.assertTrue(a.signals["Lower debt ratio"])

    def test_without_a_third_year_the_year_on_year_ratios_are_unknown(self):
        a = _analyse(Total_Assets=[1000, 1000])
        for name in ("Rising ROA", "Lower debt ratio", "Higher asset turnover"):
            self.assertIsNone(a.signals[name], name)
        self.assertTrue(a.signals["Positive ROA"])  # needs only last year's assets

    def test_each_signal_can_fail_alone(self):
        cases = {
            "Rising ROA": {"Net_Income": [70, 80]},
            "Cash flow above profit": {"Operating_Cash_Flow": [110, 90]},
            "Lower debt ratio": {"Long_Term_Debt": [300, 200]},
            "Higher current ratio": {"Current_Assets": [150, 200]},
            "No new shares": {"Ordinary_Shares_Number": [1100, 1000]},
            "Higher gross margin": {"Cost_Of_Revenue": [900, 600]},
            "Higher asset turnover": {"Operating_Revenue": [890, 900], "Cost_Of_Revenue": [400, 600]},
        }
        for name, change in cases.items():
            with self.subTest(name):
                failed = [k for k, v in _analyse(**change).signals.items() if v is False]
                self.assertEqual(failed, [name])

    def test_missing_row_is_unknown_and_left_out_of_the_score(self):
        a = _analyse(Cost_Of_Revenue=None)
        self.assertIsNone(a.signals["Higher gross margin"])
        self.assertEqual((a.f_score, a.status), (100.0, "8 of 8 passed, 1 unknown"))

    def test_too_many_unknowns_gives_no_score(self):
        a = _analyse(Cost_Of_Revenue=None, Current_Assets=None, Long_Term_Debt=None)
        self.assertIsNone(a.f_score)
        self.assertEqual(a.status, "Could not score: only 6 of 9 signals known")

    def test_debt_free_in_both_years_passes(self):
        self.assertIs(_analyse(Long_Term_Debt=[0, 0]).signals["Lower debt ratio"], True)

    def test_missing_debt_row_uses_combined_row_not_zero(self):
        combined = "Long_Term_Debt_And_Capital_Lease_Obligation"
        self.assertIs(_analyse(Long_Term_Debt=None, **{combined: [300, 200]}).signals["Lower debt ratio"], False)
        self.assertIs(_analyse(Long_Term_Debt=None, **{combined: [100, 200]}).signals["Lower debt ratio"], True)
        self.assertIsNone(_analyse(Long_Term_Debt=None).signals["Lower debt ratio"])

    def test_no_data_is_not_a_zero_score(self):
        a = FundamentalAnalysis("TEST.NS", {})
        self.assertIsNone(a.f_score)
        self.assertIn("Could not score", a.status)


class TestFinancialCompanies(unittest.TestCase):
    def test_banks_insurers_and_lenders_are_excluded(self):
        for industry in ("Banks - Regional", "Insurance - Life", "Credit Services", "Mortgage Finance", None):
            self.assertFalse(f_score_applies("Financial Services", industry), industry)
        for industry in ("Asset Management", "Financial Data & Stock Exchanges"):
            self.assertTrue(f_score_applies("Financial Services", industry), industry)
        self.assertTrue(f_score_applies("Technology", None))
        self.assertTrue(f_score_applies(None, None))
        self.assertTrue(f_score_applies(float("nan"), float("nan")))


class TestPipelineStatus(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.xlsx = Path(tmp.name) / "p.xlsx"
        for patcher in (temp_store(self.xlsx), patch.dict(settings._run_values, {"mcap_cutoff": 1000})):
            patcher.start()
            self.addCleanup(patcher.stop)

    def _score(self, rows, fetch):
        write_results(pd.DataFrame(rows), self.xlsx)
        with patch.object(FundamentalAnalysis, "_fetch_financial_data", staticmethod(fetch)):
            count = pipeline.calculate_f1_scores()
        return count, read_results(self.xlsx).set_index("symbol")

    def test_every_stock_gets_a_status(self):
        def fetch(symbol):
            if symbol in ("DOWN.NS", "NEVER.NS"):
                raise RuntimeError("timeout")
            return _statements(Cost_Of_Revenue=None)

        tech, bank = ("Technology", "Software"), ("Financial Services", "Banks - Regional")
        rows = [
            dict(zip(["symbol", "sector", "industry", "market_capitalization", SCORE], r)) for r in [
                ("GOOD.NS", *tech, 5000, None), ("BANK.NS", *bank, 5000, 4), ("SMALL.NS", *tech, 10, 6),
                ("NOCAP.NS", *tech, None, None), ("DOWN.NS", *tech, 5000, 5), ("NEVER.NS", *tech, 5000, None),
            ]
        ]
        count, out = self._score(rows, fetch)
        status = out[F_SCORE_STATUS_COLUMN]
        self.assertEqual(count, 1)
        self.assertEqual((out.loc["GOOD.NS", SCORE], status["GOOD.NS"]), (8, "8 of 8 passed, 1 unknown"))
        self.assertEqual(out.loc["GOOD.NS", WEIGHTED], 100)  # kept in the data for comparison
        self.assertEqual(out.loc["GOOD.NS", "Signal: Higher gross margin"], "unknown")
        self.assertEqual(out.loc["GOOD.NS", "Signal: Positive ROA"], "pass")
        self.assertTrue(pd.isna(out.loc["BANK.NS", SCORE]))  # old meaningless score removed
        self.assertEqual(status["BANK.NS"], F_SCORE_NOT_APPLICABLE)
        self.assertTrue(pd.isna(out.loc["SMALL.NS", SCORE]))
        self.assertIn("below", status["SMALL.NS"])
        self.assertIn("market cap unknown", status["NOCAP.NS"])
        self.assertEqual(out.loc["DOWN.NS", SCORE], 5)  # last good score kept, but labelled
        self.assertIn("Update failed", status["DOWN.NS"])
        self.assertIn("Could not score: timeout", status["NEVER.NS"])

    def test_banks_are_still_scanned_for_breakouts(self):
        write_results(pd.DataFrame({
            "symbol": ["BANK.NS", "WEAK.NS", "FOUR.NS", "UNKNOWN.NS"], SCORE: [None, 3, 4, None],
            F_SCORE_STATUS_COLUMN: [F_SCORE_NOT_APPLICABLE, "3 of 9 passed", "4 of 9 passed", "Could not score: timeout"],
        }), self.xlsx)
        scanned = []
        real_rule = pipeline.breakout_flags

        def history(ticker, years_ago=1):
            idx = pd.date_range("2026-01-01", periods=100, freq="D")
            hist = pd.DataFrame({"Close": 100.0, "High": 100.0, "Low": 100.0, "Volume": 1e6}, index=idx)
            hist.attrs["symbol"] = ticker.symbol
            return hist

        def rule(hist, *args):
            scanned.append(hist.attrs["symbol"])
            return real_rule(hist, *args)

        with patch.object(EquityTicker, "get_historical_data", history), patch.object(pipeline, "breakout_flags", rule):
            pipeline.scan_breakouts()
        self.assertEqual(scanned, ["BANK.NS", "FOUR.NS"])  # the scan takes 4 or more


class TestScoreColumns(unittest.TestCase):
    """Workbooks from before the 0-9 score are converted from their saved checks."""

    @staticmethod
    def _old_workbook() -> pd.DataFrame:
        signals = {f"Signal: {name}": ["pass" if i < 5 else "fail", None] for i, name in enumerate(SIGNALS)}
        return pd.DataFrame({"symbol": ["OLD.NS", "NONE.NS"], "Piotroski F1 Score": [57.5, None], **signals})

    def test_old_score_column_becomes_the_weighted_score(self):
        df = with_standard_scores(self._old_workbook())
        self.assertNotIn("Piotroski F1 Score", df.columns)
        self.assertEqual(df.loc[0, WEIGHTED], 57.5)

    def test_missing_standard_score_is_the_number_of_passes(self):
        df = with_standard_scores(self._old_workbook())
        self.assertEqual(df.loc[0, SCORE], 5)
        self.assertTrue(pd.isna(df.loc[1, SCORE]))  # no score before, none now

    def test_a_saved_standard_score_is_kept(self):
        df = self._old_workbook().rename(columns={"Piotroski F1 Score": WEIGHTED}).assign(**{SCORE: [6, None]})
        self.assertEqual(with_standard_scores(df).loc[0, SCORE], 6)

    def test_a_score_without_saved_checks_stays_unscored(self):
        df = with_standard_scores(pd.DataFrame({"symbol": ["X.NS"], "Piotroski F1 Score": [60.0]}))
        self.assertTrue(pd.isna(df.loc[0, SCORE]))


if __name__ == "__main__":
    unittest.main()
