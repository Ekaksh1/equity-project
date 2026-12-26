"""Tests for the daily WhatsApp message (nothing is sent)."""

import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import whatsapp
from tests.helpers import use_temp_store


class WhatsAppCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        use_temp_store(self, Path(folder.name))
        self.file = Path(folder.name) / "whatsapp.json"
        patcher = patch.object(whatsapp, "SETTINGS_FILE", self.file)
        patcher.start()
        self.addCleanup(patcher.stop)

    def configure(self):
        self.file.write_text(json.dumps({"phone": "+91 00000 00000", "apikey": "test-key"}), encoding="utf-8")

    def answer(self, body=b"Message queued.", status=200):
        response = MagicMock(status=status)
        response.read.return_value = body
        response.__enter__.return_value = response
        return patch.object(whatsapp.urllib.request, "urlopen", return_value=response)


class TestSend(WhatsAppCase):
    def test_not_set_up_sends_nothing(self):
        with self.answer() as opened:
            self.assertFalse(whatsapp.send("hello"))
            whatsapp.make_settings_file()
            self.assertFalse(whatsapp.send("hello"))  # blank template
        opened.assert_not_called()

    def test_template_never_replaces_your_settings(self):
        self.configure()
        whatsapp.make_settings_file()
        self.assertIn("test-key", self.file.read_text(encoding="utf-8"))

    def test_sends_the_text(self):
        self.configure()
        with self.answer() as opened:
            self.assertTrue(whatsapp.send("₹10 & more\nline"))
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(opened.call_args.args[0]).query)
        self.assertEqual(query, {"phone": ["+910000000000"], "text": ["₹10 & more\nline"], "apikey": ["test-key"]})

    def test_refusals_are_failures_and_the_key_is_not_logged(self):
        self.configure()
        error = urllib.error.HTTPError("https://x/?apikey=test-key", 500, "test-key", {}, io.BytesIO())
        with self.assertLogs(whatsapp.logger, "WARNING") as logs:
            with self.answer(b"APIKey is invalid"):
                self.assertFalse(whatsapp.send("hello"))
            with self.answer(status=203):
                self.assertFalse(whatsapp.send("hello"))
            with patch.object(whatsapp.urllib.request, "urlopen", side_effect=error):
                self.assertFalse(whatsapp.send("hello"))
        self.assertNotIn("test-key", " ".join(logs.output))
        self.assertNotIn("0000000000", " ".join(logs.output))


class TestDaily(WhatsAppCase):
    def test_each_day_is_sent_once_and_a_failed_send_is_retried(self):
        with patch.object(whatsapp.paper, "days", return_value=[{"day": "2026-12-28"}]), \
                patch.object(whatsapp.paper, "message", return_value="text"), \
                patch.object(whatsapp, "send", side_effect=[False, True, True]) as send:
            for _ in range(3):
                whatsapp.send_daily()
        self.assertEqual(send.call_count, 2)

    def test_a_problem_is_reported_once_a_day(self):
        with patch.object(whatsapp, "send", return_value=True) as send:
            whatsapp.send_problem("The daily run failed", today="2026-12-28")
            whatsapp.send_problem("The daily run failed", today="2026-12-28")
            whatsapp.send_problem("The daily run failed", today="2026-12-29")
        self.assertEqual(send.call_count, 2)

    def test_problems_never_reach_the_run(self):
        with patch.object(whatsapp.paper, "days", side_effect=RuntimeError("boom")):
            whatsapp.send_daily()


if __name__ == "__main__":
    unittest.main()
