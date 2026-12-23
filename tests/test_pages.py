"""Import checks for the page modules; their logic is tested in test_views, the pages in the browser."""

import unittest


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
    def test_stock_rows_carry_display_text(self):
        import pandas as pd
        from src.pages import stocks
        df = pd.DataFrame({
            "symbol": ["A.NS", "B.NS"], "name": ["Alpha", None], "sector": ["Tech", None],
            "current_price": [100.0, None], "previous_close": [98.0, None], "Piotroski F1 Score": [80.0, None],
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
