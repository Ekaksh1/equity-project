"""Tests for log rotation, version pins and the Yahoo data check (no network)."""

import json
import re
import tempfile
import tomllib
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, patch

import pandas as pd

from src import config, data_check
from tests.helpers import use_temp_store

ROOT = Path(__file__).resolve().parent.parent


class TestLogRotation(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.log = Path(tmp.name) / "app.log"

    def test_small_logs_stay(self):
        self.log.write_text("x")
        self.assertFalse(config.rotate_log(self.log, max_bytes=10))
        self.assertTrue(self.log.exists())

    def test_large_logs_move_aside_and_old_ones_drop_off(self):
        for n, text in ((1, "one"), (2, "two")):
            self.log.with_name(f"app.log.{n}").write_text(text)
        self.log.write_text("x" * 20)
        self.assertTrue(config.rotate_log(self.log, max_bytes=10, backups=2))
        self.assertFalse(self.log.exists())
        self.assertEqual(self.log.with_name("app.log.1").read_text(), "x" * 20)
        self.assertEqual(self.log.with_name("app.log.2").read_text(), "one")  # "two" was the oldest

    def test_a_busy_log_is_left_alone(self):
        self.log.write_text("x" * 20)
        with patch.object(Path, "replace", side_effect=PermissionError("in use")):
            self.assertFalse(config.rotate_log(self.log, max_bytes=10))
        self.assertTrue(self.log.exists())

    def test_tests_do_not_write_to_the_real_log(self):
        self.assertNotEqual(config.LOGS_DIR, ROOT / "logs")


class TestVersionPins(unittest.TestCase):
    def test_every_dependency_has_an_upper_limit_and_a_tested_version(self):
        deps = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["dependencies"]
        tested = dict(line.split("==") for line in (ROOT / "requirements.txt").read_text().splitlines()
                      if "==" in line and not line.startswith("#"))
        for dep in deps:
            name = re.split(r"[<>=]", dep)[0]
            self.assertIn("<", dep, f"{name} has no upper limit")
            self.assertIn(name, tested, f"{name} has no tested version in requirements.txt")
            low = re.search(r">=([\d.]+)", dep).group(1)
            self.assertGreaterEqual(tuple(map(int, tested[name].split(".")[:2])), tuple(map(int, low.split(".")[:2])))


def fake_ticker(info=None, statements=None, years=2, hist=True):
    ticker = MagicMock()
    ticker.get_info.return_value = info if info is not None else {
        "longName": "Test Ltd", "sector": "Technology", "industry": "IT", "marketCap": 1e12,
        "trailingPE": 20.0, "currentPrice": 100.0}
    ticker.history.return_value = pd.DataFrame(
        {c: [1.0] for c in data_check.PRICE_COLUMNS}) if hist else pd.DataFrame()
    rows = statements or {
        "financials": ["Net Income", "Cost Of Revenue", "Total Revenue", "EBIT"],
        "balance_sheet": ["Total Assets", "Current Assets", "Current Liabilities", "Ordinary Shares Number",
                          "Long Term Debt And Capital Lease Obligation", "Retained Earnings", "Total Liabilities Net Minority Interest", "Stockholders Equity"],
        "cashflow": ["Operating Cash Flow"],
    }
    for name, index in rows.items():
        frame = pd.DataFrame({f"20{25 - i}": [1.0] * len(index) for i in range(years)}, index=index)
        setattr(type(ticker), name, PropertyMock(return_value=frame))
    return ticker


class TestDataCheck(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        for p in (patch.object(data_check, "FILE_DIR", Path(tmp.name)),
                  patch("src.models.api_rate_limiter.wait_if_needed")):
            p.start()
            self.addCleanup(p.stop)

    def check(self, ticker, symbol="TCS.NS"):
        with patch("src.data_check.yf.Ticker", return_value=ticker):
            return data_check.check_stock(symbol)

    def test_complete_data_has_no_problems(self):
        self.assertEqual(self.check(fake_ticker()), [])

    def test_a_renamed_row_is_reported(self):
        rows = {"financials": ["Net Income", "Cost Of Revenue", "Revenue From Operations", "EBIT"],
                "balance_sheet": ["Total Assets", "Current Assets", "Current Liabilities", "Ordinary Shares Number",
                                  "Long Term Debt", "Retained Earnings", "Total Liabilities Net Minority Interest", "Stockholders Equity"],
                "cashflow": ["Operating Cash Flow"]}
        problems = self.check(fake_ticker(statements=rows))
        self.assertEqual(problems, ["financials has no Total Revenue or Operating Revenue row"])

    def test_missing_info_one_year_and_no_prices(self):
        problems = self.check(fake_ticker(info={"longName": "X", "previousClose": 5.0}, years=1, hist=False))
        self.assertIn("company info has no sector, industry, marketCap, trailingPE", problems)
        self.assertIn("no recent prices", problems)
        self.assertIn("cashflow has only 1 year, the F-Score needs two", problems)

    def test_banks_are_not_checked_for_statements(self):
        ticker = fake_ticker(statements={"financials": [], "balance_sheet": [], "cashflow": []})
        self.assertEqual(self.check(ticker, "HDFCBANK.NS"), [])

    def test_run_saves_and_runs_again_only_after_a_week(self):
        broken = MagicMock(side_effect=ConnectionError("offline"))
        with patch("src.data_check.yf.Ticker", broken):
            result = data_check.run_check()
        self.assertEqual(len(result["problems"]), len(data_check.CHECK_STOCKS))
        self.assertIn("could not download", data_check.summary(result) + str(result["problems"]))
        self.assertEqual(data_check.last_result()["problems"], result["problems"])
        with patch.object(data_check, "run_check") as again:
            self.assertIsNone(data_check.check_if_due())
            again.assert_not_called()
        old = dict(result, checked_at=(datetime.now() - timedelta(days=8)).isoformat())
        (data_check.FILE_DIR / "data_check.json").write_text(json.dumps(old))
        with patch.object(data_check, "run_check", return_value=result) as again:
            data_check.check_if_due()
            again.assert_called_once()

    def test_summary(self):
        self.assertEqual(data_check.summary(None), "Not checked yet.")
        ok = {"checked_at": "2026-12-23T12:00:00", "problems": {}}
        self.assertIn("still there", data_check.summary(ok))


class TestScheduledRunChecksData(unittest.TestCase):
    def test_the_daily_run_checks_weekly_and_goes_on_if_the_check_fails(self):
        from src import autorun, pipeline

        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        use_temp_store(self, Path(folder.name))
        with patch("src.backup.backup_if_due"), \
                patch.object(autorun, "is_due", return_value=(True, "due")), \
                patch.object(data_check, "check_if_due", side_effect=RuntimeError("boom")) as checked, \
                patch.object(autorun, "get_current_csv_file", return_value=Path("symbols.csv")), \
                patch.object(autorun.stock_lists, "describe", return_value=None), \
                patch.object(pipeline, "run_full_pipeline", return_value={}) as full:
            self.assertEqual(autorun.run_if_due(), 0)
        checked.assert_called_once()
        full.assert_called_once()


if __name__ == "__main__":
    unittest.main()
