"""Tests for sending through WhatsApp (nothing is sent)."""

import io
import json
import tempfile
import unittest
import urllib.error
import urllib.parse
from pathlib import Path
from unittest.mock import MagicMock, patch

from src import whatsapp


class WhatsAppCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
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


if __name__ == "__main__":
    unittest.main()
