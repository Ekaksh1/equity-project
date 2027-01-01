"""Tests for the daily message to your phone (nothing is sent)."""

import io
import json
import re
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import database, ntfy, phone
from tests.helpers import use_temp_store


class PhoneCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        use_temp_store(self, Path(folder.name))
        self.file = Path(folder.name) / "ntfy.json"
        patcher = patch.object(ntfy, "SETTINGS_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def configure(self):
        self.file.write_text(json.dumps({"channel": "test-channel"}), encoding="utf-8")

    def answer(self, **kwargs):
        response = MagicMock(status=200)
        response.__enter__.return_value = response
        return patch.object(ntfy.urllib.request, "urlopen", **(kwargs or {"return_value": response}))


class TestNtfy(PhoneCase):
    def test_not_set_up_sends_nothing(self):
        with self.answer() as opened:
            self.assertFalse(ntfy.send("hello"))
            self.file.write_text("not json", encoding="utf-8")
            with self.assertLogs(ntfy.logger, "WARNING"):
                self.assertFalse(ntfy.send("hello"))
        opened.assert_not_called()

    def test_the_channel_is_random_and_kept(self):
        ntfy.make_settings_file()
        first = json.loads(self.file.read_text(encoding="utf-8"))["channel"]
        ntfy.make_settings_file()
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["channel"], first)
        self.assertRegex(first, r"^equity(-[a-z2-9]{4}){4}$")
        self.file.unlink()
        ntfy.make_settings_file()
        self.assertNotEqual(json.loads(self.file.read_text(encoding="utf-8"))["channel"], first)

    def test_sends_the_text_to_the_channel(self):
        self.configure()
        with self.answer() as opened:
            self.assertTrue(ntfy.send("₹10 & more\nline"))
        request = opened.call_args.args[0]
        self.assertEqual(request.full_url, "https://ntfy.sh/")  # the channel is not in the address
        sent = json.loads(request.data)
        self.assertEqual((sent["topic"], sent["message"]), ("test-channel", "₹10 & more\nline"))

    def test_a_long_text_is_cut_to_what_a_notification_holds(self):
        self.configure()
        with self.answer() as opened:
            self.assertTrue(ntfy.send("₹" * 3000))
        message = json.loads(opened.call_args.args[0].data)["message"]
        self.assertLessEqual(len(message.encode("utf-8")), 4096)
        self.assertTrue(re.fullmatch("₹+…", message))

    def test_refusals_are_failures_and_the_channel_is_not_logged(self):
        self.configure()
        refused = urllib.error.HTTPError("https://ntfy.sh/", 429, "test-channel", {}, io.BytesIO())
        with self.assertLogs(ntfy.logger, "WARNING") as logs:
            for error in (refused, OSError("test-channel")):
                with self.answer(side_effect=error):
                    self.assertFalse(ntfy.send("hello"))
        self.assertNotIn("test-channel", " ".join(logs.output))


class TestSend(PhoneCase):
    def test_ntfy_first_then_whatsapp(self):
        with patch.object(ntfy, "send", return_value=True) as by_ntfy, \
                patch.object(phone.whatsapp, "send", return_value=True) as by_whatsapp:
            self.assertTrue(phone.send("one"))
            by_ntfy.assert_not_called()
            by_whatsapp.assert_called_once_with("one")
            self.configure()
            self.assertTrue(phone.send("two"))
            by_ntfy.assert_called_once_with("two")
            by_whatsapp.assert_called_once()


class TestDaily(PhoneCase):
    def test_each_day_is_sent_once_and_a_failed_send_is_retried(self):
        with patch.object(phone.paper, "days", return_value=[{"day": "2026-12-28"}]), \
                patch.object(phone.paper, "message", return_value="text"), \
                patch.object(phone, "send", side_effect=[False, True, True]) as send:
            for _ in range(3):
                phone.send_daily()
        self.assertEqual(send.call_count, 2)

    def daily_text(self):
        with patch.object(phone.paper, "days", return_value=[{"day": "2026-12-31"}]), \
                patch.object(phone.paper, "message", return_value="portfolios"), \
                patch.object(phone, "send", return_value=True) as send:
            phone.send_daily()
        return send.call_args.args[0]

    def add_run(self, breakouts, kind="Full analysis"):
        run = database.start_run(kind, "schedule", started_at="2026-12-31T16:15:00")
        stocks = [{"symbol": s, "standard_score": 50.0, "breakout": 1, "main_pick": 0} for s in breakouts]
        stocks += [{"symbol": "GOOD.NS", "standard_score": 80.0, "breakout": 0, "main_pick": 1},
                   {"symbol": "BANK.NS", "standard_score": None, "breakout": 0, "main_pick": 0}]
        database.finish_run(run, "finished", stocks=stocks)

    def test_the_run_comes_before_the_portfolios(self):
        self.add_run(["A.NS", "M&M.NS"])
        self.add_run([], kind="Breakouts")  # one step run by hand later is not the day's run
        self.assertEqual(self.daily_text(), "Run of 31 Dec: 3 of 4 stocks scored, 1 main pick\n2 breakouts: A, M&M\n\nportfolios")

    def test_a_day_without_breakouts(self):
        self.add_run([])
        self.assertIn("\nNo breakouts\n", self.daily_text())

    def test_a_long_breakout_list_is_shortened(self):
        self.add_run([f"S{i:02}.NS" for i in range(23)])
        text = self.daily_text()
        self.assertIn("23 breakouts: S00, ", text)
        self.assertIn("S19 and 3 more\n", text)

    def test_the_portfolios_are_sent_even_if_the_run_cannot_be_read(self):
        with patch.object(phone.database, "finished_runs", side_effect=RuntimeError("boom")), \
                self.assertLogs(phone.logger, "WARNING"):
            self.assertEqual(self.daily_text(), "portfolios")

    def test_a_problem_is_reported_once_a_day(self):
        with patch.object(phone, "send", return_value=True) as send:
            phone.send_problem("The daily run failed", today="2026-12-28")
            phone.send_problem("The daily run failed", today="2026-12-28")
            phone.send_problem("The daily run failed", today="2026-12-29")
        self.assertEqual(send.call_count, 2)

    def test_problems_never_reach_the_run(self):
        with patch.object(phone.paper, "days", side_effect=RuntimeError("boom")):
            phone.send_daily()


if __name__ == "__main__":
    unittest.main()
