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

from src import config
from src.utils import safe_append_to_excel, safe_write_excel

MAIN = Path(__file__).with_name("page_main.py")


def write_sample_results() -> None:
    signals = {f"Signal: {name}": ["pass", None, "fail"] for name in (
        "Positive ROA", "Rising ROA", "Positive cash flow", "Cash flow above profit", "Lower debt ratio",
        "Higher current ratio", "No new shares", "Higher gross margin", "Higher asset turnover")}
    signals["Signal: No new shares"][0] = "fail"  # TCS passes the other eight
    safe_write_excel(pd.DataFrame({
        "symbol": ["TCS.NS", "HDFCBANK.NS", "ITC.NS"],
        "name": ["Tata Consultancy Services", "HDFC Bank", "ITC Limited"],
        "sector": ["Technology", "Financial Services", "Consumer Defensive"],
        "industry": ["IT Services", "Banks - Regional", "Tobacco"],
        "current_price": [2472.3, 861.05, 401.2], "previous_close": [2450.0, 870.0, None],
        "market_capitalization": [8.9e12, 13.3e12, 5.0e12], "pe_ratio": [18.2, 19.5, 24.0],
        "price_to_book": [7.52, 2.18, 6.9], "currency": ["INR", "INR", "INR"],
        "F-Score": [8, None, 3], "Weighted F-Score": [90.0, None, 30.0],
        "F-Score Status": ["8 of 9 passed", "Not applicable (bank, insurer or lender)", "3 of 9 passed"],
        **signals, "Signal Details": [json.dumps({"Positive ROA": "27.0%"}), None, None],
        "Classic Breakout": [True, False, False], "Classic Breakout Date": [pd.Timestamp("2026-12-22"), None, None],
    }), config.PROCESS_DATA_FILE_PATH)
    safe_append_to_excel(pd.DataFrame({
        "symbol": ["TCS.NS"], "Date": ["2026-10-01 00:00:00+05:30"], "Swing Type": ["swing_low"], "Swing Price": [2400.0],
    }), config.PROCESS_DATA_FILE_PATH, sheet_name="Swings_5")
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
        config.PROCESS_DATA_FILE_PATH.parent.mkdir(parents=True, exist_ok=True)
        write_sample_results()
        self.addCleanup(config.PROCESS_DATA_FILE_PATH.unlink, missing_ok=True)
        self.addCleanup(config.set_uploaded_file_path, None)
        self.visit({
            "/": ["Breakouts today", "Tata Consultancy Services", "Watching"],
            "/stocks": ["All 3", "Breakouts 1", "F-Score 7+ 1", "Value 1", "3 of 3 stocks, 1 breakout"],
            "/stocks?stock=TCS.NS": ["Strong finances: 8 of 9 checks pass", "P/B", "7.52"],
            "/stocks?stock=HDFCBANK.NS": ["HDFC Bank"],
            "/performance": ["Track record", "No breakouts recorded yet"],
            "/performance?tab=backtest": ["No backtest yet"],
            "/settings": ["Runs use", "Run history", "Yahoo data check"],
        }, table_rows={"/stocks": ["TCS.NS", "HDFCBANK.NS", "ITC.NS"]})

    def test_with_no_results_yet(self):
        config.PROCESS_DATA_FILE_PATH.unlink(missing_ok=True)
        self.visit({"/": ["Pick a stock list"], "/stocks": ["EquityFlow"], "/performance": ["Track record"],
                    "/settings": ["No list chosen yet"]})


if __name__ == "__main__":
    unittest.main()
