"""Unit tests for configuration and constants."""

import tempfile
import unittest
from datetime import datetime
from pathlib import Path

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
        self.assertTrue(config.PIOTROSKI_F1_SCORE_COLUMN)
        self.assertTrue(config.BREAKOUT_TYPE_COLUMN)
        self.assertTrue(config.BREAKOUT_DATE_COLUMN)
        self.assertGreater(config.MCAP_THRESHOLD_LARGE, config.MCAP_THRESHOLD_MID)

    def test_financial_year_calculation(self):
        self.assertEqual(config.get_latest_financial_year(datetime(2024, 1, 15)), 2023)
        self.assertEqual(config.get_latest_financial_year(datetime(2024, 5, 15)), 2024)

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


if __name__ == "__main__":
    unittest.main()
