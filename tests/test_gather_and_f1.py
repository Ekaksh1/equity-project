"""Tests for step 0 refresh behaviour and the step 1 market-cap cutoff (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import pipeline, settings
from src.models import EquityTicker
from tests.helpers import (
    read_results,
    temp_store,
    write_results,
)


def _fake_fetch(self):
    self.name = f"{self.symbol} Ltd"
    self.sector = "Tech"
    self.market_capitalization = 999
    self.current_price = 123.0


class TestGatherRefresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.xlsx = Path(self.tmp.name) / "processed.xlsx"
        self.csv = Path(self.tmp.name) / "symbols.csv"
        self.csv.write_text("symbol\nOLD.NS\nFRESH.NS\nNEW.NS\n", encoding="utf-8")
        now = pd.Timestamp.now()
        write_results(pd.DataFrame({
            "symbol": ["OLD.NS", "FRESH.NS"],
            "name": ["Old name", "Fresh name"],
            "market_capitalization": [1, 2],
            "current_price": [10.0, 20.0],
            "updated_at": [now - pd.Timedelta(days=3), now - pd.Timedelta(hours=1)],
            "Piotroski F1 Score": [55.0, 65.0],
        }), self.xlsx)

    def tearDown(self):
        self.tmp.cleanup()

    def _run(self, fetch=_fake_fetch, minutes_since_close=120):
        close = pd.Timestamp.now(tz="Asia/Kolkata") - pd.Timedelta(minutes=minutes_since_close)
        with temp_store(self.xlsx), \
                patch.object(pipeline, "last_final_moment", return_value=close), \
                patch.object(EquityTicker, "_fetch_data", fetch):
            count = pipeline.gather_equity_info(self.csv, max_age_hours=24)
        return count, read_results(self.xlsx).set_index("symbol")

    def test_refreshes_stale_adds_new_keeps_fresh(self):
        count, out = self._run()
        self.assertEqual(count, 2)  # OLD (stale) + NEW
        self.assertEqual(len(out), 3)
        self.assertEqual(out.loc["OLD.NS", "name"], "OLD.NS Ltd")
        self.assertEqual(out.loc["OLD.NS", "current_price"], 123.0)
        self.assertEqual(out.loc["OLD.NS", "Piotroski F1 Score"], 55.0)  # results kept
        self.assertEqual(out.loc["FRESH.NS", "name"], "Fresh name")      # not refetched
        self.assertEqual(out.loc["NEW.NS", "name"], "NEW.NS Ltd")

    def test_figures_from_before_the_last_close_are_refreshed(self):
        # Two daily runs start 24 hours apart, so the second finds figures a few seconds too young.
        saved = pd.Timestamp.now() - pd.Timedelta(hours=23, minutes=59, seconds=44)
        write_results(pd.DataFrame({
            "symbol": ["OLD.NS", "FRESH.NS"], "name": ["Old name", "Fresh name"],
            "market_capitalization": [1, 2], "current_price": [10.0, 20.0],
            "updated_at": [saved, pd.Timestamp.now() - pd.Timedelta(minutes=5)],
        }), self.xlsx)
        count, out = self._run(minutes_since_close=15)
        self.assertEqual(count, 2)  # OLD (saved before the close) + NEW
        self.assertEqual(out.loc["OLD.NS", "current_price"], 123.0)
        self.assertEqual(out.loc["FRESH.NS", "current_price"], 20.0)  # saved after the close

    def test_failed_refresh_keeps_existing_row(self):
        count, out = self._run(fetch=lambda self: setattr(self, "fetch_error", "timeout"))
        self.assertEqual(count, 0)
        self.assertNotIn("NEW.NS", out.index)  # not saved, so it is retried
        self.assertEqual(out.loc["OLD.NS", "name"], "Old name")


class TestF1Cutoff(unittest.TestCase):
    def test_default_cutoff_comes_from_the_settings(self):
        with tempfile.TemporaryDirectory() as tmp:
            xlsx = Path(tmp) / "processed.xlsx"
            write_results(pd.DataFrame({
                "symbol": ["BIG.NS", "SMALL.NS"], "market_capitalization": [2000, 500],
            }), xlsx)
            scored = []

            class FakeAnalysis:
                financial_data: dict = {}
                def __init__(self, symbol):
                    scored.append(symbol)
                    self.f_score, self.standard_score, self.signals, self.details, self.status = 50.0, 5, {}, {}, "ok"

            with temp_store(xlsx), \
                    patch.dict(settings._run_values, {"mcap_cutoff": 1000}), \
                    patch.object(pipeline, "FundamentalAnalysis", FakeAnalysis):
                self.assertEqual(pipeline.calculate_f1_scores(), 1)
        self.assertEqual(scored, ["BIG.NS"])


if __name__ == "__main__":
    unittest.main()
