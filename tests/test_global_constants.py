"""Unit tests for configuration and constants."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from src import config


class TestConfig(unittest.TestCase):
    def test_project_root_contains_expected_files(self):
        self.assertTrue(config.PROJECT_ROOT.exists())
        for filename in ("README.md", "requirements.txt", "pyproject.toml", "run.py", "app.py"):
            self.assertTrue((config.PROJECT_ROOT / filename).exists(), f"Missing {filename}")

    def test_directory_initialization(self):
        old_data_dir = config.DATA_DIR
        with tempfile.TemporaryDirectory() as temp_dir:
            try:
                config.DATA_DIR = Path(temp_dir) / "data"
                config.init_project_dirs()
                self.assertTrue(config.DATA_DIR.exists())
            finally:
                config.DATA_DIR = old_data_dir

    def test_constants_are_defined(self):
        self.assertIsInstance(config.F1_THRESHOLD, float)
        self.assertGreater(config.F1_THRESHOLD, 0)
        self.assertTrue(config.F_SCORE_COLUMN)
        self.assertTrue(config.BREAKOUT_TYPE_COLUMN)
        self.assertTrue(config.BREAKOUT_DATE_COLUMN)


    def test_uploaded_file_handling(self):
        config.set_uploaded_file_path(None)
        self.assertIsNone(config.get_uploaded_file_path())

        with self.assertRaises(FileNotFoundError):
            config.set_uploaded_file_path("/nonexistent/file.csv")

        with tempfile.NamedTemporaryFile(suffix=".csv", delete=False) as temp_file:
            temp_path = Path(temp_file.name)

        try:
            config.set_uploaded_file_path(temp_path)
            self.assertEqual(config.get_uploaded_file_path(), temp_path)
        finally:
            config.set_uploaded_file_path(None)
            temp_path.unlink(missing_ok=True)

    def test_logger_writes_to_log_file(self):
        test_logger = config.get_logger("src.test_logging")
        self.assertTrue(test_logger.propagate)
        marker = "test-file-logging-marker"
        test_logger.info(marker)
        for handler in config.logging.getLogger().handlers:
            handler.flush()
        self.assertTrue(config.LOG_FILE_PATH.exists())
        self.assertIn(marker, config.LOG_FILE_PATH.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()


class TestNumberSettings(unittest.TestCase):
    """A bad value in the environment falls back to the default instead of crashing at start."""

    def setUp(self):
        self.problems = []

    def read(self, value, low=0.0, high=float("inf")):
        with patch.dict(os.environ, {"TEST_SETTING": value}):
            return config.env_number("TEST_SETTING", 7.0, low, high, problems=self.problems)

    def test_a_good_value_is_used(self):
        self.assertEqual(self.read("50e9"), 50e9)
        self.assertEqual(self.problems, [])

    def test_a_missing_value_uses_the_default(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("TEST_SETTING", None)
            self.assertEqual(config.env_number("TEST_SETTING", 7.0, 0, problems=self.problems), 7.0)
        self.assertEqual(self.problems, [])

    def test_text_falls_back_and_is_reported(self):
        self.assertEqual(self.read("fifty billion"), 7.0)
        self.assertEqual(self.problems, ["TEST_SETTING='fifty billion' is not a number; using 7"])

    def test_out_of_range_falls_back_and_is_reported(self):
        self.assertEqual(self.read("-1"), 7.0)
        self.assertEqual(self.read("400", low=1, high=365), 7.0)
        self.assertEqual(self.problems, [
            "TEST_SETTING=-1 is below 0; using 7",
            "TEST_SETTING=400 is above 365; using 7",
        ])

    def test_large_defaults_are_written_out(self):
        with patch.dict(os.environ, {"TEST_SETTING": "x"}):
            config.env_number("TEST_SETTING", 50e9, 0, problems=self.problems)
        self.assertEqual(self.problems, ["TEST_SETTING='x' is not a number; using 50,000,000,000"])

    def test_not_a_number_and_infinity_are_rejected(self):
        self.assertEqual(self.read("nan"), 7.0)
        self.assertEqual(self.read("inf"), 7.0)
        self.assertEqual(len(self.problems), 2)
