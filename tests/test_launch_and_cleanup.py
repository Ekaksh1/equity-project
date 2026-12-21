"""Tests for launching from another folder and cleaning up old uploads (no network)."""

import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from src.config import PROJECT_ROOT
from src.utils import cleanup_old_uploads


class TestLaunchFromAnotherFolder(unittest.TestCase):
    def test_project_check_ignores_current_folder(self):
        code = (
            f"import sys; sys.path.insert(0, {str(PROJECT_ROOT)!r}); "
            "import run; ok, missing = run.validate_project_structure(); "
            "sys.exit(0 if ok else str(missing))"
        )
        with tempfile.TemporaryDirectory() as tmp:
            res = subprocess.run([sys.executable, "-c", code], cwd=tmp, capture_output=True, text=True, timeout=60)
        self.assertEqual(res.returncode, 0, res.stderr)


class TestCleanupOldUploads(unittest.TestCase):
    def _make(self, folder: str, name: str, age_hours: float) -> Path:
        path = Path(folder) / name
        path.write_text("SYMBOL\nTCS\n", encoding="utf-8")
        mtime = time.time() - age_hours * 3600
        os.utime(path, (mtime, mtime))
        return path

    def test_deletes_only_old_uploads(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = self._make(tmp, "symbols_1.csv", 48)
            recent = self._make(tmp, "symbols_2.csv", 2)
            newest = self._make(tmp, "symbols_3.csv", 1)
            other = self._make(tmp, "notes.csv", 48)
            self.assertEqual(cleanup_old_uploads(tmp), 1)
            self.assertFalse(old.exists())
            self.assertTrue(recent.exists() and newest.exists() and other.exists())

    def test_keeps_newest_even_when_old(self):
        with tempfile.TemporaryDirectory() as tmp:
            older = self._make(tmp, "symbols_1.csv", 72)
            newest = self._make(tmp, "symbols_2.csv", 48)
            self.assertEqual(cleanup_old_uploads(tmp), 1)
            self.assertFalse(older.exists())
            self.assertTrue(newest.exists())

    def test_missing_folder_is_fine(self):
        self.assertEqual(cleanup_old_uploads(Path(tempfile.gettempdir()) / "no-such-equity-folder"), 0)


if __name__ == "__main__":
    unittest.main()
