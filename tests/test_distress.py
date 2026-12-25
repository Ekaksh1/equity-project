import unittest
from unittest import mock

import pandas as pd

from src import distress, pipeline, results, store, views
from src.config import F_SCORE_COLUMN, Z_SCORE_COLUMN
from src.models import FundamentalAnalysis

YEAR = pd.Timestamp("2026-03-31")


def statements(sheet_date=YEAR, **changes):
    """Working capital 100, retained 200, EBIT 50, equity 400, debts 600, assets 1,000."""
    sheet = {"Current Assets": 300.0, "Current Liabilities": 200.0, "Retained Earnings": 200.0, "Total Assets": 1000.0,
             "Total Liabilities Net Minority Interest": 600.0, "Stockholders Equity": 400.0}
    income = {"EBIT": 50.0}
    for name, value in changes.items():
        row = name.replace("_", " ")
        (income if row in income else sheet)[row] = value
    return {"financials": pd.DataFrame({YEAR: income}), "balance_sheet": pd.DataFrame({sheet_date: sheet}),
            "cash_flow": pd.DataFrame()}


class ZScoreTests(unittest.TestCase):
    def test_hand_worked(self):
        # 6.56 x 0.1 + 3.26 x 0.2 + 6.72 x 0.05 + 1.05 x 400/600 = 0.656 + 0.652 + 0.336 + 0.7
        self.assertAlmostEqual(distress.z_score(statements()), 2.344)

    def test_losses_pull_it_down(self):
        self.assertAlmostEqual(distress.z_score(statements(Retained_Earnings=-200.0)), 1.04)

    def test_any_missing_figure_is_unknown(self):
        for row in ("EBIT", "Retained_Earnings", "Current_Assets", "Stockholders_Equity"):
            with self.subTest(row):
                self.assertIsNone(distress.z_score(statements(**{row: None})))
        data = statements()
        data["balance_sheet"] = data["balance_sheet"].drop("Retained Earnings")
        self.assertIsNone(distress.z_score(data))

    def test_no_assets_or_liabilities_is_unknown(self):
        self.assertIsNone(distress.z_score(statements(Total_Assets=0.0)))
        self.assertIsNone(distress.z_score(statements(Total_Liabilities_Net_Minority_Interest=0.0)))

    def test_years_are_never_mixed(self):
        self.assertIsNone(distress.z_score(statements(sheet_date=pd.Timestamp("2025-03-31"))))

    def test_empty_statements(self):
        self.assertIsNone(distress.z_score({}))
        self.assertIsNone(distress.z_score({"financials": pd.DataFrame(), "balance_sheet": None}))


class AppliesTests(unittest.TestCase):
    def test_kinds_left_out(self):
        for sector in ("Financial Services", "Utilities", "Real Estate"):
            self.assertFalse(distress.applies(sector, "Any Limited"))
        # Yahoo gives property trusts no sector, so their names are used.
        for name in ("Embassy Office Parks REIT", "Brookfield India Real Estate Trust", "IndiGrid Infrastructure Trust"):
            self.assertFalse(distress.applies(None, name))

    def test_others_are_kept(self):
        self.assertTrue(distress.applies("Basic Materials", "Tata Steel Limited"))
        self.assertTrue(distress.applies("Industrials", "Freitag Limited"))
        self.assertTrue(distress.applies(float("nan"), None))


class ViewTests(unittest.TestCase):
    def stock(self, z, sector="Industrials"):
        return pd.Series({"symbol": "A.NS", "name": "Alpha", "sector": sector, Z_SCORE_COLUMN: z, F_SCORE_COLUMN: 9})

    def test_warning_below_the_cutoff_only(self):
        self.assertEqual(views.distress_warning(self.stock(0.534)), "Weak balance sheet: low Altman Z-Score (0.53)")
        self.assertEqual(views.distress_warning(self.stock(-2.68)), "Weak balance sheet: low Altman Z-Score (\u22122.68)")
        for z in (1.1, 5.0, None, float("nan")):
            self.assertEqual(views.distress_warning(self.stock(z)), "")
        self.assertEqual(views.distress_warning(pd.Series({"symbol": "A.NS"})), "")

    def test_no_warning_where_it_is_not_used(self):
        self.assertEqual(views.distress_warning(self.stock(0.5, "Utilities")), "")

    def test_figure_text(self):
        self.assertEqual(views.z_score_text(self.stock(4.5)), "4.50")
        self.assertEqual(views.z_score_text(self.stock(0.5)), "0.50, weak below 1.1")
        self.assertEqual(views.z_score_text(self.stock(None)), "")
        self.assertEqual(views.z_score_text(self.stock(0.5, "Utilities")), "Not used for this kind of company")

    def test_watchlist_carries_it(self):
        watchlist = pd.DataFrame({"symbol": ["A.NS", "GONE.NS"], "note": [None, None]})
        rows = views.watch_rows(watchlist, self.stock(0.5).to_frame().T)
        self.assertEqual([r["distress"] for r in rows], ["Weak balance sheet: low Altman Z-Score (0.50)", ""])

    def test_main_pick_is_unchanged(self):
        df = self.stock(0.5).to_frame().T.assign(value=True, near_high=False, thin=False)
        self.assertTrue(views.main_pick(df).all())


class PipelineTests(unittest.TestCase):
    def setUp(self):
        store.write_stocks(pd.DataFrame({
            "symbol": ["A.NS", "BANK.NS"], "name": ["Alpha", "Bank"], "sector": ["Industrials", "Financial Services"],
            "industry": ["Steel", "Banks - Regional"], "currency": ["INR", "INR"], "market_capitalization": [5e11, 5e11]}))
        self.addCleanup(store.clear)

    def score(self, **kwargs):
        with mock.patch.object(FundamentalAnalysis, "_fetch_financial_data", **kwargs):
            pipeline.calculate_f1_scores()
        return results.load_results()[0].set_index("symbol")[Z_SCORE_COLUMN]

    def test_saved_even_without_enough_for_an_f_score(self):
        saved = self.score(return_value=statements())
        self.assertAlmostEqual(saved["A.NS"], 2.344)
        self.assertTrue(pd.isna(saved["BANK.NS"]))

    def test_a_missing_figure_clears_the_old_value(self):
        self.score(return_value=statements())
        self.assertTrue(pd.isna(self.score(return_value=statements(EBIT=None))["A.NS"]))

    def test_old_results_load_without_the_column(self):
        self.assertTrue(results.load_results()[0][Z_SCORE_COLUMN].isna().all())


if __name__ == "__main__":
    unittest.main()
