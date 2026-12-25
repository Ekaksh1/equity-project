"""Tests for the words and rows the pages show (src/views.py)."""

import json
import unittest
from datetime import datetime

import pandas as pd

from src import views
from src.changes import RunChanges, Stock
from src.config import (
    F_SCORE_COLUMN,
    F_SCORE_DETAILS_COLUMN,
    F_SCORE_NOT_APPLICABLE,
    F_SCORE_SIGNAL_COLUMN_TEMPLATE,
    F_SCORE_STATUS_COLUMN,
)
from src.models import SIGNALS
from src.runner import RunState

NAMES = list(SIGNALS)


def stock(score=None, passes=0, unknown=0, breakout=False, date=None, status="Scored", symbol="TCS.NS"):
    """A results row with ``passes`` passing checks, ``unknown`` unknown ones, the rest failing."""
    row = {"symbol": symbol, "name": "Tata Consultancy", F_SCORE_COLUMN: score,
           F_SCORE_STATUS_COLUMN: status, "breakout": breakout,
           "Classic Breakout Date": pd.Timestamp(date) if date else None,
           F_SCORE_DETAILS_COLUMN: json.dumps({name: f"figure {i}" for i, name in enumerate(NAMES)})}
    if score is not None:
        for i, name in enumerate(NAMES):
            result = "pass" if i < passes else None if i < passes + unknown else "fail"
            row[F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name)] = result
    return pd.Series(row)


class VerdictTests(unittest.TestCase):
    def test_strong(self):
        self.assertEqual(views.verdict(stock(score=7, passes=7)), "Strong finances: 7 of 9 checks pass. No breakout.")

    def test_mixed_with_unknown_and_dated_breakout(self):
        self.assertEqual(views.verdict(stock(score=5, passes=5, unknown=1, breakout=True, date="2026-12-22")),
                         "Mixed finances: 5 of 9 checks pass, 1 not known. Breakout on 22 Dec.")

    def test_weak_with_undated_breakout(self):
        self.assertEqual(views.verdict(stock(score=2, passes=2, breakout=True)),
                         "Weak finances: 2 of 9 checks pass. Breakout.")

    def test_boundaries(self):
        # Strong 7-9, Mixed 4-6, Weak 0-3 (F-Score out of 9).
        self.assertTrue(views.verdict(stock(score=7, passes=7)).startswith("Strong finances"))
        self.assertTrue(views.verdict(stock(score=6, passes=6)).startswith("Mixed finances"))
        self.assertTrue(views.verdict(stock(score=4, passes=4)).startswith("Mixed finances"))
        self.assertTrue(views.verdict(stock(score=3, passes=3)).startswith("Weak finances"))

    def test_bank(self):
        self.assertEqual(views.verdict(stock(status=F_SCORE_NOT_APPLICABLE)), "Bank, insurer or lender: F-Score not used.")

    def test_not_scored(self):
        self.assertEqual(views.verdict(stock(status="Not enough data from Yahoo")), "Not scored: Not enough data from Yahoo.")
        self.assertEqual(views.verdict(stock(status=None)), "Not scored yet.")

    def test_table_label(self):
        self.assertIsNone(views.table_label(stock(score=7, passes=7)))
        self.assertEqual(views.table_label(stock(status=F_SCORE_NOT_APPLICABLE)), "Not scored (bank, insurer or lender)")
        self.assertEqual(views.table_label(stock(status="Not enough data")), "Not scored")


class UnsavedChecksTests(unittest.TestCase):
    def test_score_without_saved_checks_is_never_0_of_9(self):
        row = stock(score=6).drop([F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=n) for n in NAMES])
        self.assertEqual(views.verdict(row), "Mixed finances: F-Score 6 of 9; the checks were not saved. No breakout.")


class CheckTests(unittest.TestCase):
    def test_grouped_in_signal_order(self):
        rows = [(NAMES[0], "pass", "a"), (NAMES[1], "fail", "b"), (NAMES[2], "unknown", ""), (NAMES[3], "fail", "d")]
        groups = views.grouped_checks(rows)
        self.assertEqual(groups["failing"], [(NAMES[1], "b"), (NAMES[3], "d")])
        self.assertEqual(groups["passing"], [(NAMES[0], "a")])
        self.assertEqual(groups["unknown"], [(NAMES[2], "")])

    def test_empty(self):
        self.assertEqual(views.grouped_checks([]), {"failing": [], "passing": [], "unknown": []})


class FormatTests(unittest.TestCase):
    def test_short_date(self):
        self.assertEqual(views.short_date(pd.Timestamp("2026-01-05")), "5 Jan")
        self.assertEqual(views.short_date(None), "")
        self.assertEqual(views.short_date(pd.NaT), "")

    def test_signed_pct(self):
        self.assertEqual(views.signed_pct(2.4), "+2.4%")
        self.assertEqual(views.signed_pct(-0.75), "\u22120.8%")
        self.assertEqual(views.signed_pct(0), "0.0%")
        self.assertEqual(views.signed_pct(None), "")


def frame():
    return pd.DataFrame({
        "symbol": ["A.NS", "B.NS", "C.NS", "D.NS"],
        "name": ["Alpha", "Beta", "Gamma", "Delta"],
        F_SCORE_COLUMN: [8, 7, 4, None],
        "breakout": [True, False, True, False],
        "Classic Breakout Date": [pd.Timestamp("2026-12-22"), None, None, None],
        "current_price": [100.0, 200.0, 300.0, None],
        "previous_close": [98.0, None, 310.0, None],
    })


class ChipTests(unittest.TestCase):
    def test_filters(self):
        df = frame()
        self.assertEqual(views.chip_filter(df, "all", set())["symbol"].tolist(), ["A.NS", "B.NS", "C.NS", "D.NS"])
        self.assertEqual(views.chip_filter(df, "breakouts", set())["symbol"].tolist(), ["A.NS", "C.NS"])
        self.assertEqual(views.chip_filter(df, "strong", set())["symbol"].tolist(), ["A.NS", "B.NS"])
        self.assertEqual(views.CHIP_LABELS["strong"], "F-Score 7+")
        self.assertEqual(views.chip_filter(df, "watching", {"C.NS", "Z.NS"})["symbol"].tolist(), ["C.NS"])

    def test_counts(self):
        self.assertEqual(views.chip_counts(frame(), {"C.NS", "Z.NS"}),
                         {"all": 4, "pick": 0, "breakouts": 2, "strong": 2, "value": 0, "near_high": 0, "watching": 1, "thin": 0})  # no P/B, no floor, no 52-week high yet

    def test_unknown_chip_shows_all(self):
        self.assertEqual(len(views.chip_filter(frame(), "nonsense", set())), 4)


class BreakoutsTodayTests(unittest.TestCase):
    def test_every_breakout_listed_and_new_marked(self):
        changes = RunChanges(latest={}, new_breakouts=[Stock("C.NS", "Gamma")])
        rows = views.breakouts_today(frame(), changes)
        self.assertEqual([(r["symbol"], r["new"]) for r in rows], [("A.NS", False), ("C.NS", True)])
        self.assertEqual(rows[0]["date"], "22 Dec")
        self.assertEqual(rows[1]["date"], "")
        self.assertAlmostEqual(rows[0]["day"], 2.04, places=2)

    def test_without_a_comparison_nothing_is_new(self):
        self.assertFalse(any(r["new"] for r in views.breakouts_today(frame(), None)))

    def test_no_results(self):
        self.assertEqual(views.breakouts_today(pd.DataFrame(), None), [])


class WatchRowTests(unittest.TestCase):
    def test_listed_and_missing(self):
        watchlist = pd.DataFrame({"symbol": ["A.NS", "Z.NS"], "note": ["Buy below 90", ""]})
        rows = views.watch_rows(watchlist, frame())
        self.assertEqual((rows[0]["name"], rows[0]["note"], rows[0]["price"], rows[0]["missing"]),
                         ("Alpha", "Buy below 90", 100.0, False))
        self.assertEqual((rows[1]["symbol"], rows[1]["price"], rows[1]["score"], rows[1]["missing"]),
                         ("Z.NS", None, None, True))

    def test_score_text(self):
        watchlist = pd.DataFrame({"symbol": ["A.NS", "Z.NS"], "note": ["", ""]})
        rows = views.watch_rows(watchlist, frame())
        self.assertTrue(rows[0]["score_text"].startswith("F-Score "))
        self.assertEqual(rows[1]["score_text"], "")

    def test_no_results_at_all(self):
        rows = views.watch_rows(pd.DataFrame({"symbol": ["A.NS"], "note": [None]}), None)
        self.assertEqual((rows[0]["note"], rows[0]["missing"]), ("", True))


NOW = datetime(2026, 12, 23, 18, 0)
LAST = {"started_at": "2026-12-23 16:15:02", "status": "finished", "stocks": 50}


class RunLineTests(unittest.TestCase):
    def line(self, state=None, last=LAST, on=True, next_run="24/12/2026 16:15:00", daily_since=None):
        return views.run_line(state or RunState(), last, "Nifty 50", on, next_run, daily_since, NOW)

    def test_last_run_and_next(self):
        self.assertEqual(self.line(), ("Last run today at 16:15, Nifty 50, 50 stocks. Next run tomorrow at 16:15.", True))

    def test_cut_off_and_daily_run_off(self):
        text, enabled = self.line(last={**LAST, "status": "interrupted", "started_at": "2026-12-21 12:59:00"}, on=False)
        self.assertEqual(text, "Last run on 21 Dec at 12:59, Nifty 50, 50 stocks. Cut off. Daily run is off.")
        self.assertTrue(enabled)

    def test_failed_yesterday(self):
        text, _ = self.line(last={**LAST, "status": "failed", "started_at": "2026-12-22 16:15:00"}, next_run=None)
        self.assertEqual(text, "Last run yesterday at 16:15, Nifty 50, 50 stocks. Failed.")

    def test_stale_running_row_reads_as_cut_off(self):
        # Ctrl+C or a crash leaves a run marked running; with no run going it was cut off.
        text, enabled = self.line(last={**LAST, "status": "running", "stocks": 0}, next_run=None)
        self.assertEqual((text, enabled), ("Last run today at 16:15, Nifty 50. Cut off.", True))

    def test_page_run_comes_first(self):
        state = RunState(running=True, title="Full analysis", activity="Scoring", done=32, total=50)
        self.assertEqual(self.line(state=state, daily_since="2026-12-23 16:15:00"), ("Scoring 32 of 50", False))

    def test_page_run_without_counts(self):
        state = RunState(running=True, title="Full analysis")
        self.assertEqual(self.line(state=state), ("Running: Full analysis", False))

    def test_daily_run_in_progress(self):
        self.assertEqual(self.line(daily_since="2026-12-23 16:15:00"), ("Daily run in progress since 16:15", False))

    def test_no_runs_yet(self):
        self.assertEqual(self.line(last=None, next_run=None), ("No runs yet.", True))

    def test_next_run_dates_from_windows_are_day_first(self):
        # Task Scheduler writes the date in the PC's format, day first here, with - or /.
        self.assertTrue(self.line(next_run="05-01-2027 16:15:00")[0].endswith("Next run on 5 Jan at 16:15."))
        self.assertTrue(self.line(next_run="05/01/2027 16:15:00")[0].endswith("Next run on 5 Jan at 16:15."))

    def test_unreadable_next_run_is_left_out(self):
        self.assertEqual(self.line(next_run="N/A")[0], "Last run today at 16:15, Nifty 50, 50 stocks.")


class DailyRunSinceTests(unittest.TestCase):
    def test_reports_a_run_in_another_process_only_while_it_holds_the_lock(self):
        from src import database, pipeline
        run_id = database.start_run("Full analysis", "schedule", started_at="2026-12-23 16:15:00")
        self.addCleanup(database.finish_run, run_id, "finished")
        self.assertIsNone(views.daily_run_since())  # marked running, but nobody holds the lock
        with pipeline._exclusive_run():
            self.assertEqual(views.daily_run_since(), "2026-12-23 16:15:00")


class ChangeSummaryTests(unittest.TestCase):
    def test_breakouts_scores_and_added(self):
        from src.changes import ScoreChange
        found = RunChanges(
            latest={}, previous={}, new_breakouts=[Stock("A.NS", "Alpha")],
            score_changes=[ScoreChange("B.NS", "Beta", 5, 4, "Scored"), ScoreChange("C.NS", "Infosys", 6, 8, "Scored")],
            added=[Stock(f"N{i}.NS", "") for i in range(45)],
        )
        self.assertEqual(views.change_summary(found, set()),
                         "1 new breakout. Infosys rose from 6 to 8, and 1 more F-Score changed. 45 stocks added.")

    def test_watched_score_change_named_first(self):
        from src.changes import ScoreChange
        found = RunChanges(latest={}, previous={}, score_changes=[
            ScoreChange("C.NS", "Infosys", 6, 8, "Scored"), ScoreChange("B.NS", "Beta", 5, 4, "Scored")])
        self.assertEqual(views.change_summary(found, {"B.NS"}), "Beta fell from 5 to 4, and 1 more F-Score changed.")

    def test_removed_ended_and_lost_score(self):
        from src.changes import ScoreChange
        found = RunChanges(latest={}, previous={}, ended_breakouts=[Stock("A.NS", "A"), Stock("B.NS", "B")],
                           removed=[Stock("R.NS", "")], score_changes=[ScoreChange("C.NS", "Gamma", 6, None, "No data")])
        self.assertEqual(views.change_summary(found, set()),
                         "2 breakouts ended. Gamma lost its F-Score. 1 stock removed.")

    def test_nothing_changed(self):
        found = RunChanges(latest={}, previous={"started_at": "2026-12-22 16:15:00"})
        self.assertEqual(views.change_summary(found, set()),
                         "Nothing changed since the run on 22 Dec: no new or ended breakouts, and every F-Score is the same.")

    def test_first_run(self):
        self.assertEqual(views.change_summary(RunChanges(latest={}), set()),
                         "This is the first saved run. Run again on the next trading day to see what changed.")


class TodayStateTests(unittest.TestCase):
    def test_states(self):
        self.assertEqual(views.today_state(False, False, 0), "no_list")
        self.assertEqual(views.today_state(True, False, 0), "no_results")
        self.assertEqual(views.today_state(True, True, 1), "one_run")
        self.assertEqual(views.today_state(True, True, 2), "ready")



class LaterSectionTests(unittest.TestCase):
    def test_first_run_still_lists_stocks_not_fetched(self):
        found = RunChanges(latest={}, not_fetched={"X.NS": "No data"})
        self.assertEqual(views.later_sections(found), ["not_fetched"])

    def test_second_run_shows_every_part_that_has_something(self):
        found = RunChanges(latest={}, previous={}, added=[Stock("A.NS", "A")], not_fetched={"X.NS": "No data"})
        self.assertEqual(views.later_sections(found), ["added", "not_fetched"])

    def test_nothing(self):
        self.assertEqual(views.later_sections(None), [])


if __name__ == "__main__":
    unittest.main()


class ScoreBarTests(unittest.TestCase):
    def test_width_is_the_share_of_nine(self):
        self.assertEqual(views.score_bar_percent(9), 100.0)
        self.assertEqual(views.score_bar_percent(4.5), 50.0)
        self.assertEqual(views.score_bar_percent(-1), 0.0)
        self.assertEqual(views.score_bar_percent(12), 100.0)

    def test_the_scan_cutoff_mark_sits_at_four_of_nine(self):
        from src import theme
        self.assertIn(f"--cutoff: {views.score_bar_percent(4):.2f}%", theme.css())
