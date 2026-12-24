import sqlite3
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

from src import backup


def make_db(path: Path, rows: int = 3) -> None:
    conn = sqlite3.connect(path)
    conn.execute("CREATE TABLE t (n INTEGER)")
    conn.executemany("INSERT INTO t VALUES (?)", [(i,) for i in range(rows)])
    conn.commit()
    conn.close()


def count(path: Path) -> int:
    conn = sqlite3.connect(path)
    try:
        return conn.execute("SELECT COUNT(*) FROM t").fetchone()[0]
    finally:
        conn.close()


class BackupTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "history.db"
        self.dir = self.folder / "backups"
        self.now = datetime(2026, 12, 24, 16, 15)

    def back_up(self, now=None):
        return backup.make_backup(db_path=self.db, folder=self.dir, now=now or self.now)


class TestMakeBackup(BackupTest):
    def test_copy_is_a_working_database_with_the_same_rows(self):
        make_db(self.db, rows=5)
        path = self.back_up()
        self.assertEqual(path.name, "history_20261224_161500.db")
        self.assertEqual(count(path), 5)
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    def test_backup_works_while_the_app_has_the_database_open(self):
        make_db(self.db, rows=2)
        open_conn = sqlite3.connect(self.db)
        open_conn.execute("INSERT INTO t VALUES (99)")  # an uncommitted write in progress
        self.addCleanup(open_conn.close)
        self.assertEqual(count(self.back_up()), 2)

    def test_no_database_is_an_error_and_creates_nothing(self):
        with self.assertRaisesRegex(FileNotFoundError, "No database yet"):
            self.back_up()
        self.assertFalse(self.db.exists())

    def test_only_the_last_eight_are_kept(self):
        make_db(self.db)
        for day in range(10):
            self.back_up(self.now + timedelta(days=7 * day))
        kept = backup.backups(self.dir)
        self.assertEqual(len(kept), backup.KEEP)
        self.assertEqual(kept[0].name, "history_20270225_161500.db")  # newest first
        self.assertEqual(kept[-1].name, "history_20270107_161500.db")

    def test_other_files_in_the_folder_are_left_alone(self):
        make_db(self.db)
        self.dir.mkdir()
        (self.dir / "my notes.txt").write_text("keep", encoding="utf-8")
        for day in range(10):
            self.back_up(self.now + timedelta(days=day))
        self.assertTrue((self.dir / "my notes.txt").exists())


class TestBackupIfDue(BackupTest):
    def test_no_database_means_no_backup(self):
        self.assertIsNone(backup.backup_if_due(db_path=self.db, folder=self.dir, now=self.now))
        self.assertFalse(self.dir.exists())

    def test_one_a_week(self):
        make_db(self.db)
        first = backup.backup_if_due(db_path=self.db, folder=self.dir, now=self.now)
        self.assertIsNotNone(first)
        later = self.now + timedelta(days=6, hours=23)
        self.assertIsNone(backup.backup_if_due(db_path=self.db, folder=self.dir, now=later))
        week = self.now + timedelta(days=7)
        self.assertIsNotNone(backup.backup_if_due(db_path=self.db, folder=self.dir, now=week))
        self.assertEqual(len(backup.backups(self.dir)), 2)


class TestSummary(BackupTest):
    def test_no_backup_yet(self):
        self.assertEqual(backup.summary(self.dir), "No backup yet. The daily run makes one each week.")

    def test_latest_backup_and_count(self):
        make_db(self.db)
        self.back_up()
        self.back_up(self.now + timedelta(days=7))
        self.assertEqual(backup.latest(self.dir), self.now + timedelta(days=7))
        self.assertEqual(backup.summary(self.dir), "Last backup 31 Dec 2026, 16:15. 2 kept.")


class TestDailyRun(unittest.TestCase):
    def test_daily_run_backs_up_even_when_no_run_is_due(self):
        from src import autorun
        with patch.object(autorun, "is_due", return_value=(False, "no new trading day")), \
                patch.object(backup, "backup_if_due") as backed_up:
            self.assertEqual(autorun.run_if_due(), 0)
        backed_up.assert_called_once()

    def test_a_failed_backup_does_not_stop_the_run(self):
        from src import autorun
        with patch.object(autorun, "is_due", return_value=(False, "no new trading day")), \
                patch.object(backup, "backup_if_due", side_effect=OSError("disk full")):
            with self.assertLogs("src.autorun", level="WARNING") as logs:
                self.assertEqual(autorun.run_if_due(), 0)
        self.assertIn("disk full", " ".join(logs.output))


if __name__ == "__main__":
    unittest.main()
