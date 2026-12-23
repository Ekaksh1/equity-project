"""The four pages and the old addresses that now point at them."""

import unittest

import app


class RoutesTest(unittest.TestCase):
    def test_redirect_map(self):
        self.assertEqual(app.REDIRECTS["/results"], "/stocks")
        self.assertEqual(app.REDIRECTS["/backtest"], "/performance?tab=backtest")
        self.assertEqual(set(app.REDIRECTS), {"/dashboard", "/classic", "/results", "/track", "/backtest", "/symbols", "/pipeline"})

    def test_redirect_keeps_the_query(self):
        self.assertEqual(app.redirect_target("/results", "stock=INFY.NS"), "/stocks?stock=INFY.NS")
        self.assertEqual(app.redirect_target("/backtest", "x=1"), "/performance?tab=backtest&x=1")
        self.assertEqual(app.redirect_target("/track", ""), "/performance")


if __name__ == "__main__":
    unittest.main()
