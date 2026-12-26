"""Tests for the live step status and log of a run started from the app (no network)."""

import logging
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import pipeline, runner, views
from src.runner import LogLine, RunState, StepState
from tests.helpers import use_temp_store, write_results

log = logging.getLogger("src.pipeline")


class FakeSteps(unittest.TestCase):
    """Replaces the four steps with quick fakes and points the workbook at a temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        self.csv = folder / "list.csv"
        self.csv.write_text("SYMBOL\nA.NS\n", encoding="utf-8")
        self.fail_at = None

        def step(n, count):
            def run(*args, **kwargs):
                log.info(f"fake step {n} working")
                if n == self.fail_at:
                    raise RuntimeError(f"step {n} broke")
                return count
            return run

        for name, value in (
            ("gather_equity_info", step(0, 3)),
            ("calculate_f1_scores", step(1, 2)),
            ("scan_breakouts", step(2, 1)),
            ("scan_swings", step(3, 4)),
            ("scan_pledges", step(4, 5)),
            ("scan_bank_health", step(5, 6)),
            ("set_uploaded_file_path", lambda path: None),
        ):
            p = patch.object(pipeline, name, value)
            p.start()
            self.addCleanup(p.stop)
        use_temp_store(self, folder)
        write_results(pd.DataFrame({"symbol": ["A.NS"]}), folder)  # so step 0's 'nothing fetched' check passes


class TestPipelineStepEvents(FakeSteps):
    def events(self):
        seen = []
        with pipeline.report_steps(lambda n, status, value: seen.append((n, status, value))):
            try:
                pipeline.run_full_pipeline(self.csv)
            except RuntimeError:
                pass
        return seen

    def test_each_step_reports_running_then_done_with_its_count(self):
        self.assertEqual(self.events(), [
            (0, "running", None), (0, "done", 3), (1, "running", None), (1, "done", 2),
            (2, "running", None), (2, "done", 1), (3, "running", None), (3, "done", 4),
            (4, "running", None), (4, "done", 5), (5, "running", None), (5, "done", 6),
        ])

    def test_a_failed_step_reports_the_reason_and_the_rest_do_not_run(self):
        self.fail_at = 2
        self.assertEqual(self.events()[-2:], [(2, "running", None), (2, "failed", "step 2 broke")])

    def test_one_step_on_its_own(self):
        seen = []
        with pipeline.report_steps(lambda n, status, value: seen.append((n, status, value))):
            pipeline.run_step(1)
        self.assertEqual(seen, [(1, "running", None), (1, "done", 2)])


class TestRunnerSteps(FakeSteps):
    def test_a_full_run_lists_all_six_steps_done(self):
        self.assertTrue(runner.start(None, self.csv))
        state = runner.wait()
        self.assertEqual([(s.name, s.status, s.count) for s in state.steps], [
            ("Company info", "done", 3), ("F-Scores", "done", 2), ("Breakouts", "done", 1), ("Swing levels", "done", 4),
            ("Pledges", "done", 5), ("Bank health", "done", 6)])
        self.assertTrue(all(s.seconds is not None and s.seconds >= 0 for s in state.steps))

    def test_after_a_failure_later_steps_are_not_run(self):
        self.fail_at = 1
        runner.start(None, self.csv)
        state = runner.wait()
        self.assertEqual([s.status for s in state.steps], ["done", "failed", "not run", "not run", "not run", "not run"])
        self.assertEqual(state.steps[1].error, "step 1 broke")

    def test_a_run_that_fails_before_any_step_marks_them_not_run(self):
        runner.start(None, self.csv.with_name("missing.csv"))
        state = runner.wait()
        self.assertTrue(state.error)
        self.assertEqual({s.status for s in state.steps}, {"not run"})

    def test_one_step_on_its_own_lists_only_that_step(self):
        runner.start(2)
        self.assertEqual([(s.name, s.status) for s in runner.wait().steps], [("Breakouts", "done")])

    def test_steps_wait_until_they_start(self):
        release, reached = threading.Event(), threading.Event()

        def slow(*args, **kwargs):
            reached.set()
            release.wait(10)
            return 2

        with patch.object(pipeline, "calculate_f1_scores", slow):
            runner.start(None, self.csv)
            try:
                self.assertTrue(reached.wait(10))
                self.assertEqual([s.status for s in runner.get_state().steps], ["done", "running", "waiting", "waiting", "waiting", "waiting"])
            finally:
                release.set()
            runner.wait()

    def test_the_log_has_this_run_only(self):
        other = threading.Thread(target=lambda: log.info("from another part of the app"))
        runner.start(None, self.csv)
        other.start()
        other.join()
        lines = [line.message for line in runner.wait().log]
        self.assertIn("fake step 0 working", lines)
        self.assertIn("fake step 3 working", lines)
        self.assertNotIn("from another part of the app", lines)

    def test_a_new_run_starts_a_new_log(self):
        runner.start(None, self.csv)
        runner.wait()
        runner.start(1)
        self.assertEqual([line.message for line in runner.wait().log].count("fake step 0 working"), 0)


class TestStepRows(unittest.TestCase):
    def test_row_text(self):
        state = RunState(running=True, activity="Fetching company info", done=32, total=50, steps=(
            StepState(0, "Company info", "done", count=50, seconds=26.4),
            StepState(1, "F-Scores", "running"),
            StepState(2, "Breakouts", "waiting"),
            StepState(3, "Swing levels", "failed", error="Yahoo stopped answering", seconds=3),
        ))
        self.assertEqual(views.step_rows(state), [
            ("done", "Company info", "Done", "26 s", "50 stocks fetched"),
            ("running", "F-Scores", "Running", "", "Fetching company info 32 of 50"),
            ("waiting", "Breakouts", "Waiting", "", ""),
            ("failed", "Swing levels", "Failed", "3 s", "Yahoo stopped answering"),
        ])

    def test_counts_and_long_times(self):
        state = RunState(steps=(
            StepState(1, "F-Scores", "done", count=1, seconds=0.4),
            StepState(2, "Breakouts", "done", count=0, seconds=95),
            StepState(3, "Swing levels", "not run"),
        ))
        self.assertEqual(views.step_rows(state), [
            ("done", "F-Scores", "Done", "under 1 s", "1 stock scored"),
            ("done", "Breakouts", "Done", "1 min 35 s", "0 breakouts"),
            ("not run", "Swing levels", "Not run", "", ""),
        ])

    def test_steps_show_while_running_and_for_30_minutes_after(self):
        from datetime import datetime, timedelta
        now = datetime(2026, 12, 24, 16, 30)
        steps = (StepState(1, "F-Scores", "done", count=2, seconds=1),)
        self.assertTrue(views.show_steps(RunState(running=True, steps=steps), now))
        self.assertTrue(views.show_steps(RunState(finished=now - timedelta(minutes=29), steps=steps), now))
        self.assertFalse(views.show_steps(RunState(finished=now - timedelta(minutes=31), steps=steps), now))
        self.assertFalse(views.show_steps(RunState(), now), "no run yet in this session")

    def test_log_lines(self):
        line = LogLine("16:15:02", "WARNING", "TCS.NS: no prices")
        self.assertEqual(views.log_line_text(line), "16:15:02  TCS.NS: no prices")


if __name__ == "__main__":
    unittest.main()
