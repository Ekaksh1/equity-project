"""Tests for comparing the latest run with the one before it (no network)."""

import json
import tempfile
import unittest
from pathlib import Path

from src import changes, database


def stock(symbol, score=None, breakout=0, signals=None, status=None, name=None):
    return {
        "symbol": symbol, "name": name or symbol.split(".")[0].title(), "f_score": score, "breakout": breakout,
        "signals": json.dumps(signals) if signals else None, "f_score_status": status,
    }


class TestChanges(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"

    def save_run(self, stocks, status="finished", failures=None, kind="Full analysis"):
        run_id = database.start_run(kind, "dashboard", db_path=self.db)
        database.finish_run(run_id, status, failures=failures, stocks=stocks, db_path=self.db)

    def latest(self):
        return changes.latest_changes(self.db)

    def test_no_runs_and_one_run(self):
        self.assertIsNone(self.latest())
        self.save_run([stock("TCS.NS", 50)], failures={"BAD.NS": "no data"})
        found = self.latest()
        self.assertIsNone(found.previous)
        self.assertEqual(found.not_fetched, {"BAD.NS": "no data"})

    def test_nothing_changed(self):
        same = [stock("TCS.NS", 57.5, signals={"Positive ROA": "pass"}), stock("HDFCBANK.NS")]
        self.save_run(same)
        self.save_run(same)
        found = self.latest()
        self.assertIsNotNone(found.previous)
        self.assertTrue(found.nothing_changed)

    def test_breakouts_scores_and_membership(self):
        self.save_run([
            stock("TCS.NS", 25, signals={"Positive ROA": "pass", "Rising ROA": "fail", "No new shares": "pass"}),
            stock("ITC.NS", 35, breakout=1),
            stock("BSE.NS", 80),
            stock("OLD.NS", 40),
            stock("GONE.NS", 60, signals={"Positive ROA": "pass"}),
        ])
        self.save_run([
            stock("TCS.NS", 47.5, breakout=1, signals={"Positive ROA": "pass", "Rising ROA": "pass", "No new shares": "fail"}),
            stock("ITC.NS", 35),
            stock("BSE.NS", 72.5),
            stock("NEW.NS", 50),
            stock("GONE.NS", None, status="Update failed, showing the last score: timeout"),
        ])
        found = self.latest()
        self.assertFalse(found.nothing_changed)
        self.assertEqual([s.symbol for s in found.new_breakouts], ["TCS.NS"])
        self.assertEqual([s.symbol for s in found.ended_breakouts], ["ITC.NS"])
        self.assertEqual([s.symbol for s in found.added], ["NEW.NS"])
        self.assertEqual([s.symbol for s in found.removed], ["OLD.NS"])
        by_symbol = {c.symbol: c for c in found.score_changes}
        self.assertEqual([c.symbol for c in found.score_changes], ["TCS.NS", "BSE.NS", "GONE.NS"])  # biggest first
        tcs = by_symbol["TCS.NS"]
        self.assertEqual((tcs.before, tcs.after, tcs.crossed), (25, 47.5, "now above 30"))
        self.assertEqual(tcs.flipped, [("Rising ROA", "fail", "pass"), ("No new shares", "pass", "fail")])
        self.assertEqual(by_symbol["BSE.NS"].crossed, "")
        gone = by_symbol["GONE.NS"]
        self.assertEqual((gone.after, gone.crossed, gone.flipped), (None, "", []))
        self.assertIn("Update failed", gone.status)
        self.assertNotIn("ITC.NS", by_symbol)

    def test_failed_runs_are_skipped(self):
        self.save_run([stock("TCS.NS", 50)])
        self.save_run([], status="failed")
        self.save_run([stock("TCS.NS", 30)])
        found = self.latest()
        self.assertEqual([(c.before, c.after, c.crossed) for c in found.score_changes], [(50, 30, "now 30 or below")])


if __name__ == "__main__":
    unittest.main()
