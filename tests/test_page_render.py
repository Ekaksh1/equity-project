"""Every page rendered with sample data by NiceGUI's simulated user (no browser, no network).

The test package gives each run a throwaway data folder, so the sample results written here
never touch the real workbook.
"""

import asyncio
import json
import os
import unittest
from pathlib import Path

import pandas as pd
from nicegui import ui
from nicegui.testing.user_simulation import user_simulation

from src import backtest, config, database, paper, store

MAIN = Path(__file__).with_name("page_main.py")


def write_sample_results() -> None:
    signals = {f"Signal: {name}": ["pass", None, "fail"] for name in (
        "Positive ROA", "Rising ROA", "Positive cash flow", "Cash flow above profit", "Lower debt ratio",
        "Higher current ratio", "No new shares", "Higher gross margin", "Higher asset turnover")}
    signals["Signal: No new shares"][0] = "fail"  # TCS passes the other eight
    store.write_stocks(pd.DataFrame({
        "symbol": ["TCS.NS", "HDFCBANK.NS", "ITC.NS"],
        "name": ["Tata Consultancy Services", "HDFC Bank", "ITC Limited"],
        "sector": ["Technology", "Financial Services", "Consumer Defensive"],
        "industry": ["IT Services", "Banks - Regional", "Tobacco"],
        "current_price": [2472.3, 861.05, 401.2], "previous_close": [2450.0, 870.0, None],
        "market_capitalization": [8.9e12, 13.3e12, 5.0e12], "pe_ratio": [18.2, 19.5, 24.0],
        "price_to_book": [7.52, 2.18, 6.9], "currency": ["INR", "INR", "INR"],
        "high_52w": [2600.0, 1000.0, None], "below_52w_high": [0.049, 0.139, None],
        "F-Score": [8, None, 3], "Weighted F-Score": [90.0, None, 30.0],
        "F-Score Status": ["8 of 9 passed", "Not applicable (bank, insurer or lender)", "3 of 9 passed"],
        **signals, "Signal Details": [json.dumps({"Positive ROA": "27.0%"}), None, None],
        "Classic Breakout": [True, False, False], "Classic Breakout Date": [pd.Timestamp("2026-12-22"), None, None],
        "Promoter pledge": [0.32, None, 0.008], "Pledge quarter": ["2026-09-30", None, "2022-09-30"],
        "Pledge kind": ["pledged", None, "encumbered"],
        "Bank health": [None, 1.0, None], "Bank results quarter": [None, "2026-09-30", None],
        "Bank Details": [None, json.dumps([["Falling bad loans", "pass", "1.11% of loans, was 1.24% a year ago"],
                                           ["Bad loans provided for", "fail", "66.91% of bad loans"],
                                           ["Core capital", "unknown", ""]]), None],
    }))
    store.write_swings(pd.DataFrame({
        "symbol": ["TCS.NS"], "Date": ["2026-10-01 00:00:00+05:30"], "Swing Type": ["swing_low"], "Swing Price": [2400.0],
    }))
    config.FILE_DIR.mkdir(parents=True, exist_ok=True)
    symbols = config.FILE_DIR / "symbols_sample.csv"
    symbols.write_text("SYMBOL\nTCS.NS\nHDFCBANK.NS\nITC.NS\n", encoding="utf-8")
    config.set_uploaded_file_path(symbols)


class TestPagesRender(unittest.TestCase):
    def setUp(self):
        if "PYTEST_CURRENT_TEST" not in os.environ:
            self.skipTest("NiceGUI's simulated user runs only under pytest")

    def visit(self, checks: dict[str, list[str]], table_rows: dict[str, list[str]] | None = None) -> None:
        """Open each page and look for its texts; for ``table_rows`` pages, also list the table's stocks."""
        seen: dict[str, list[str]] = {}

        async def run() -> None:
            async with user_simulation(main_file=MAIN) as user:
                for path, texts in checks.items():
                    await user.open(path)
                    for text in texts:
                        await user.should_see(text)
                    if table_rows and path in table_rows:
                        table = next(iter(user.find(ui.table).elements))
                        seen[path] = [row["symbol"] for row in table.rows]
        asyncio.run(run())
        for path, symbols in (table_rows or {}).items():
            self.assertEqual(sorted(seen[path]), sorted(symbols), path)

    def test_with_sample_results(self):
        write_sample_results()
        self.addCleanup(store.clear)
        self.addCleanup(config.set_uploaded_file_path, None)
        self.visit({
            "/": ["Picks today", "1 stock passes", "Breakouts today", "Tata Consultancy Services", "Watching", "Near the 52-week high", "4.9% below"],
            "/stocks": ["All 3", "Breakouts 1", "F-Score 7+ 1", "Value 1", "Near high 1", "Main pick 1", "3 of 3 stocks, 1 breakout"],
            "/stocks?stock=TCS.NS": ["Strong finances: 8 of 9 checks pass", "P/B", "7.52", "52-week high", "4.9% below it", "F-Score 8, ",
                                     "Promoters have pledged 32% of their shares (Sep 2026)", "Promoter pledge",
                                     "32% of promoter shares pledged (Sep 2026)"],
            "/stocks?stock=ITC.NS": ["0.8% of promoter shares pledged or otherwise tied up (Sep 2022)"],
            "/stocks?stock=HDFCBANK.NS": ["Bank health: 1 of 5 checks pass, 1 not known (Sep 2026 results)",
                                          "Bad loans provided for: 66.91% of bad loans", "The bank gave no figures for these."],
            "/performance": ["Track record", "No breakouts recorded yet"],
            "/performance?tab=backtest": ["No backtest yet"],
            "/performance?tab=paper": ["It starts with the next full analysis"],
            "/settings": ["Runs use", "Run history", "Yahoo data check", "Database backup", "No backup yet"],
        }, table_rows={"/stocks": ["TCS.NS", "HDFCBANK.NS", "ITC.NS"]})

    def test_today_puts_breakouts_below_the_near_high_list(self):
        write_sample_results()
        self.addCleanup(store.clear)
        self.addCleanup(config.set_uploaded_file_path, None)
        self.addCleanup((config.FILE_DIR / "symbols_sample.csv").unlink)  # else later tests find a list
        headings: list[str] = []

        async def run() -> None:
            async with user_simulation(main_file=MAIN) as user:
                await user.open("/")
                await user.should_see("did no better than the average stock")
                found = sorted(user.find(ui.html).elements, key=lambda e: e.id)  # ids follow page order
                headings.extend(e.content for e in found if e.content.startswith("<h3>"))
        asyncio.run(run())
        self.assertEqual(headings[:3], ["<h3>Picks today</h3>", "<h3>Near the 52-week high</h3>", "<h3>Breakouts today</h3>"])

    def test_performance_with_a_backtest_and_signals(self):
        def signal(key, edge, t):
            summary = {"trades": 40, "stocks": 9, "average_net": 0.021, "average_edge": edge, "t_edge": t,
                       "average_excess": 0.012, "t_stat": 1.5}
            trade = {"symbol": "TCS.NS", "entry": "2017-01-02", "exit": "2017-01-31", "net": 0.05, "nifty": 0.01,
                     "excess": 0.04, "average_stock": 0.02, "edge": 0.03}
            return {"key": key, "title": backtest.SIGNALS.get(key, "Low price swings"), "summary": summary,
                    "by_year": [{"year": 2017, **summary}], "trades": [trade]}
        calm = signal("low_volatility", 0.001, 0.4)
        calm["summary"].update(basket_swing=0.14, average_swing=0.21, basket_worst_fall=-0.18, average_worst_fall=-0.31)
        report = {"at": "2026-12-25T10:00:00", "period": "development", "universe": "Nifty 500",
                  "settings": {"hold": 20, "cost": 0.001, "volume_floor": 10e7}, "from": "2016-01-01", "to": "2022-12-31",
                  "signals": [signal("breakout", 0.002, 0.8), signal("near_high", 0.009, 2.6), signal("near_high_volume", -0.004, -0.5), calm],
                  "buy_and_hold": None, "variations_tried": 4, "stocks_listed_later": [], "holdout_uses_before": None}
        saved = backtest._folder() / "latest_development.json"
        saved.write_text(json.dumps(report), encoding="utf-8")
        self.addCleanup(saved.unlink)
        run_id = database.start_run("Full analysis", "schedule", started_at="2026-12-24T16:15:00")
        database.finish_run(run_id, "finished", stocks=[{"symbol": "ITC.NS", "name": "ITC Limited", "main_pick": 1}])
        database.record_main_picks()

        def clear():
            with database.get_connection() as conn:
                conn.execute("DELETE FROM signals")
                conn.execute("DELETE FROM runs")
        self.addCleanup(clear)
        self.visit({
            "/performance?tab=backtest": ["Near 52-week high beat the average stock", "Ahead, but may be luck", "+0.90%", "2.60",
                                          "Behind, but may be luck", "The main pick is not tested here",
                                          "Low price swings: the calmest fifth, held a month at a time. "
                                          "It swung 14% a year against 21% for the average stock; "
                                          "its worst fall was -18.00% against -31.00%."],
            "/performance": ["No breakouts recorded yet", "1 main pick so far"],
            "/": ["None recorded yet"],  # Today counts breakouts only
        })

    def test_performance_with_a_paper_portfolio(self):
        for rules in paper.PORTFOLIOS:
            paper.account(rules)  # makes the tables

        def clear():
            with database.get_connection() as conn:
                for rules in paper.PORTFOLIOS:
                    for table in ("account", "trades", "days"):
                        conn.execute(f"DELETE FROM {rules.tables}_{table}")
        self.addCleanup(clear)
        with database.get_connection() as conn:
            conn.execute("INSERT INTO paper_account VALUES (1, '2026-12-28', 1000000, 905000)")
            conn.executemany("INSERT INTO paper_days VALUES (?, ?, ?, ?)",
                             [("2026-12-28", 1000000, 1000000, 100), ("2026-12-29", 1010000, 905000, 101)])
            for status, symbol in (("held", "TCS.NS"), ("sold", "ITC.NS"), ("ordered", "INFY.NS")):
                conn.execute("INSERT INTO paper_trades (symbol, status, ordered_at, session, budget, shares, entry_date, entry_price, "
                             "paid, exit_date, exit_price, received, last_price) VALUES (?, ?, '2026-12-28T16:30:00', '2026-12-28', 50000, "
                             "500, '2026-12-29', 100, 50000, '2027-03-29', 110, 55000, 105)", (symbol, status))
            conn.execute("UPDATE paper_trades SET stopped = 1 WHERE symbol = 'ITC.NS'")
        self.visit({"/performance?tab=paper": ["₹1,010.00", "₹52.50", "+1.0% since 28 Dec 26", "Nifty 50 +1.0%", "TCS.NS", "+5.0%",
                                               "1 of 1 closed trades made money", "+10.0%", "at 110.00, stopped trading", "Buying at the next open: INFY",
                                               "Waits for an uptrend", "analysis that has a main pick", "Follows the trend model", "analysis that has a favourite",
                                               "Buys when both agree", "analysis where both agree on a stock"]})
        with database.get_connection() as conn:
            conn.execute("INSERT INTO paper_uptrend_account VALUES (1, '2026-12-29', 1000000, 990000)")
            conn.execute("INSERT INTO paper_uptrend_days VALUES ('2026-12-29', 990000, 990000, 101)")
            conn.execute("INSERT INTO paper_uptrend_trades (symbol, status, ordered_at, session, budget, shares, entry_date, entry_price, paid, "
                         "exit_date, exit_price, received, cut) VALUES ('WIPRO.NS', 'sold', '2026-12-28T16:30:00', '2026-12-28', 50000, 500, "
                         "'2026-12-29', 100, 50000, '2026-12-29', 80, 40000, 1)")
        self.visit({"/performance?tab=paper": ["₹1,010.00", "₹990.00", "-1.0% since 29 Dec 26", "WIPRO.NS", "at 80.00, fell to the limit"]})

    def test_with_no_results_yet(self):
        store.clear()
        self.visit({"/": ["Pick a stock list"], "/stocks": ["EquityFlow"], "/performance": ["Track record"],
                    "/settings": ["No list chosen yet"]})


if __name__ == "__main__":
    unittest.main()
