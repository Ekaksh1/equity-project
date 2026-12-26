"""Tests for the daily automatic run (no network, no real Task Scheduler)."""

import subprocess
import tempfile
import unittest
import xml.dom.minidom
from datetime import date, datetime
from pathlib import Path
from unittest.mock import MagicMock, patch

import pandas as pd

from src import autorun, pipeline
from tests.helpers import use_temp_store


def bars(days_by_symbol: dict[str, list[str]]) -> pd.DataFrame:
    frames = {}
    for symbol, days in days_by_symbol.items():
        frames[symbol] = pd.DataFrame({"Close": [1.0] * len(days)}, index=pd.to_datetime(days))
    return pd.concat(frames, axis=1)


def india(text: str) -> pd.Timestamp:
    return pd.Timestamp(text).tz_localize("Asia/Kolkata")


class TestLatestSession(unittest.TestCase):
    def latest(self, data, final_moment):
        with patch("src.autorun.yf.download", return_value=data), \
                patch.object(autorun, "last_final_moment", return_value=india(final_moment)), \
                patch("src.models.api_rate_limiter.wait_if_needed"):
            return autorun.latest_session()

    def test_a_day_counts_if_any_symbol_traded(self):
        data = bars({"^NSEI": ["2026-12-18", "2026-12-21"], "TCS.NS": ["2026-12-18", "2026-12-21", "2026-12-22"]})
        self.assertEqual(self.latest(data, "2026-12-22 16:00"), date(2026, 12, 22))

    def test_today_is_left_out_before_prices_are_final(self):
        data = bars({"TCS.NS": ["2026-12-22", "2026-12-23"]})
        self.assertEqual(self.latest(data, "2026-12-22 16:00"), date(2026, 12, 22))  # 11:00 on the 23rd

    def test_a_holiday_has_no_session(self):
        data = bars({"TCS.NS": ["2026-12-23"]})  # the 24th was a holiday: no bar
        self.assertEqual(self.latest(data, "2026-12-24 16:00"), date(2026, 12, 23))

    def test_no_data(self):
        self.assertIsNone(self.latest(pd.DataFrame(), "2026-12-24 16:00"))


class TestDue(unittest.TestCase):
    def due(self, session, last_run):
        with patch.object(autorun, "latest_session", return_value=session), \
                patch.object(autorun, "last_full_run", return_value=last_run):
            return autorun.is_due()

    def test_due_when_no_run_after_the_close(self):
        self.assertTrue(self.due(date(2026, 12, 22), None)[0])
        before_close = india("2026-12-22 11:00").to_pydatetime()
        self.assertTrue(self.due(date(2026, 12, 22), before_close)[0])

    def test_not_due_after_a_run_after_the_close(self):
        after_close = india("2026-12-22 16:20").to_pydatetime()
        due, reason = self.due(date(2026, 12, 22), after_close)
        self.assertFalse(due)
        self.assertIn("22 Dec", reason)

    def test_last_full_run_skips_other_kinds_and_reads_local_time(self):
        runs = [{"kind": "F-Scores", "started_at": "2026-12-23T10:00:00"},
                {"kind": "Full analysis", "started_at": "2026-12-22T17:28:31"}]
        with patch.object(autorun.database, "finished_runs", return_value=runs):
            last = autorun.last_full_run()
        self.assertEqual(last.replace(tzinfo=None), datetime(2026, 12, 22, 17, 28, 31))
        self.assertIsNotNone(last.tzinfo)


class TestRunIfDue(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        use_temp_store(self, Path(folder.name))
        patcher = patch("src.backup.backup_if_due")  # else the shared test folder gets a real backup
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_it(self, due=(True, "due"), csv=Path("symbols.csv"), pipeline_result=None, pipeline_error=None):
        full = MagicMock(return_value=pipeline_result or {}, side_effect=pipeline_error)
        with patch.object(autorun, "is_due", return_value=due), \
                patch.object(autorun, "get_current_csv_file", return_value=csv), \
                patch.object(autorun.stock_lists, "describe", return_value=None), \
                patch.object(pipeline, "run_full_pipeline", full):
            return autorun.run_if_due(), full

    def test_runs_the_chosen_list_when_due(self):
        code, full = self.run_it()
        self.assertEqual(code, 0)
        full.assert_called_once_with(Path("symbols.csv"), source="schedule")

    def test_does_nothing_when_not_due(self):
        code, full = self.run_it(due=(False, "done"))
        self.assertEqual(code, 0)
        full.assert_not_called()

    def test_reports_problems(self):
        self.assertEqual(self.run_it(csv=None)[0], 1)
        self.assertEqual(self.run_it(pipeline_error=RuntimeError("boom"))[0], 1)
        self.assertEqual(self.run_it(pipeline_error=pipeline.RunInProgressError())[0], 0)  # skipped, not failed
        with patch.object(autorun, "is_due", side_effect=ConnectionError("offline")):
            self.assertEqual(autorun.run_if_due(), 1)

    def test_a_built_in_list_is_refreshed_when_old(self):
        info = MagicMock(key="nifty50", path=Path("symbols_nifty50.csv"))
        full = MagicMock(return_value={})
        with patch.object(autorun, "is_due", return_value=(True, "due")), \
                patch.object(autorun, "get_current_csv_file", return_value=Path("symbols_nifty50.csv")), \
                patch.object(autorun.stock_lists, "describe", return_value=info), \
                patch.object(autorun.stock_lists, "use", return_value=(info, None)) as use, \
                patch.object(pipeline, "run_full_pipeline", full):
            autorun.run_if_due()
        use.assert_called_once_with("nifty50")

    def messages(self, days=(1, 2), **kwargs):
        with patch.object(autorun, "_paper_days", side_effect=days), \
                patch.object(autorun.whatsapp, "send_daily") as daily, \
                patch.object(autorun.whatsapp, "send_problem") as problem:
            self.run_it(**kwargs)
        return daily.call_count, problem.call_count

    def test_the_summary_follows_a_run_and_retries_when_nothing_is_due(self):
        self.assertEqual(self.messages(), (1, 0))
        self.assertEqual(self.messages(due=(False, "done")), (1, 0))

    def test_problems_are_reported(self):
        self.assertEqual(self.messages(pipeline_error=RuntimeError("boom")), (0, 1))
        self.assertEqual(self.messages(csv=None), (0, 1))
        self.assertEqual(self.messages(days=(1, 1)), (0, 1))  # the portfolio did not move on
        self.assertEqual(self.messages(days=(0, 0)), (0, 0))  # no main pick yet, so nothing to start
        with patch.object(autorun.paper, "has_picks", return_value=True):
            self.assertEqual(self.messages(days=(0, 0)), (0, 1))  # it should have started
        with patch.object(autorun.paper, "has_picks", side_effect=RuntimeError("boom")):
            self.assertEqual(self.messages(days=(0, 0)), (0, 1))
        self.assertEqual(self.messages(pipeline_error=pipeline.RunInProgressError()), (0, 0))


class TestTaskScheduler(unittest.TestCase):
    def test_task_definition(self):
        text = autorun.task_xml(user="PC\\me")
        doc = xml.dom.minidom.parseString(text.replace('encoding="UTF-16"', ""))
        tag = lambda name: doc.getElementsByTagName(name)[0].firstChild.data  # noqa: E731
        # 16:15 in India, written in this PC's own time zone (CI machines run on UTC).
        india = pd.Timestamp(datetime.combine(date.today(), autorun.RUN_AT)).tz_localize("Asia/Kolkata")
        local = india.tz_convert(datetime.now().astimezone().tzinfo)
        self.assertTrue(tag("StartBoundary").endswith(local.strftime("T%H:%M:%S")))
        self.assertEqual(tag("Interval"), "PT1H")
        self.assertEqual(tag("StartWhenAvailable"), "true")
        self.assertEqual(tag("MultipleInstancesPolicy"), "IgnoreNew")
        self.assertIn("--mode scheduled", tag("Arguments"))
        self.assertIn("run.py", tag("Arguments"))
        self.assertEqual(len(doc.getElementsByTagName("DaysOfWeek")[0].childNodes), 5)
        self.assertEqual(doc.getElementsByTagName("UserId")[0].firstChild.data, "PC\\me")

    def test_install_and_remove_call_schtasks(self):
        ok = subprocess.CompletedProcess([], 0, "", "")
        with patch.object(autorun, "_schtasks", return_value=ok) as schtasks, patch.object(autorun.os, "name", "nt"):
            autorun.install()
            autorun.remove()
        created, deleted = (call.args for call in schtasks.call_args_list)
        self.assertEqual(created[:4], ("/Create", "/TN", autorun.TASK_NAME, "/XML"))
        self.assertEqual(deleted, ("/Delete", "/TN", autorun.TASK_NAME, "/F"))

    def test_install_failure_is_reported(self):
        denied = subprocess.CompletedProcess([], 1, "", "ERROR: Access is denied.")
        with patch.object(autorun, "_schtasks", return_value=denied), patch.object(autorun.os, "name", "nt"):
            with self.assertRaisesRegex(RuntimeError, "Access is denied"):
                autorun.install()

    def test_status_reads_the_next_run(self):
        out = '"HostName","TaskName","Next Run Time","Status"\n"PC","\\EquityFlow daily run","23-12-2026 16:15:00","Ready"\n'
        runs = pd.DataFrame([{"source": "dashboard", "status": "finished"},
                             {"source": "schedule", "status": "failed", "started_at": "2026-12-22T16:15:00"}])
        with patch.object(autorun, "_schtasks", return_value=subprocess.CompletedProcess([], 0, out, "")), \
                patch.object(autorun.os, "name", "nt"), patch.object(autorun.database, "recent_runs", return_value=runs):
            info = autorun.status()
        self.assertTrue(info["installed"])
        self.assertEqual(info["next_run"], "23-12-2026 16:15:00")
        self.assertEqual(info["last_run"]["status"], "failed")


if __name__ == "__main__":
    unittest.main()
