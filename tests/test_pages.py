"""Import checks for the page modules; their logic is tested in test_views, the pages in the browser."""

import unittest
from pathlib import Path


class PageModuleTests(unittest.TestCase):
    def test_today(self):
        from src.pages import today
        self.assertTrue(callable(today.today_page))


    def test_stocks(self):
        from src.pages import stocks
        self.assertTrue(callable(stocks.stocks_page))


    def test_performance(self):
        from src.pages import performance
        self.assertTrue(callable(performance.performance_page))

    def test_settings(self):
        from src.pages import settings
        self.assertTrue(callable(settings.settings_page))

    def test_step_buttons_are_named(self):
        from src.pipeline import STEP_NAMES
        self.assertEqual(list(STEP_NAMES.values()), ["Company info", "F-Scores", "Breakouts", "Swing levels", "Pledges", "Bank health"])
        self.assertIn("STEP_NAMES.items()", Path(__file__).resolve().parent.parent.joinpath("src/pages/settings.py").read_text(encoding="utf-8"))

    def test_close_then_awaits_the_action(self):
        import asyncio
        from unittest.mock import MagicMock

        from src.pages.common import close_then
        dialog, ran = MagicMock(), []

        async def action():
            ran.append(True)
        asyncio.run(close_then(dialog, action)())
        dialog.close.assert_called_once()
        self.assertEqual(ran, [True])

    def test_schedule_wording(self):
        from src.pages import settings
        self.assertTrue(settings.schedule_text({"installed": False, "next_run": None}).startswith("Off."))
        self.assertTrue(settings.schedule_text({"installed": True, "next_run": "24-12-2026 16:15:00"}).startswith("On:"))
    def test_stock_rows_carry_display_text(self):
        import pandas as pd

        from src.pages import stocks
        df = pd.DataFrame({
            "symbol": ["A.NS", "B.NS"], "name": ["Alpha", None], "sector": ["Tech", None],
            "current_price": [100.0, None], "previous_close": [98.0, None], "F-Score": [8, None],
            "F-Score Status": ["Scored", "Not applicable (bank, insurer or lender)"],
            "breakout": [True, False], "Classic Breakout Date": [None, None],
            "pe_ratio": [None, None], "support": [None, None], "resistance": [None, None], "market_capitalization": [None, None],
        })
        rows = stocks.stock_rows(df, {"B.NS"}, selected="A.NS")
        self.assertEqual((rows[0]["price_text"], rows[0]["day_text"], rows[0]["breakout_text"], rows[0]["selected"]),
                         ("\u20b9100.00", "+2.0%", "Breakout", True))
        self.assertEqual((rows[1]["score_label"], rows[1]["watched"], rows[1]["price_text"], rows[1]["selected"]),
                         ("Not scored (bank, insurer or lender)", 1, "", False))

if __name__ == "__main__":
    unittest.main()
