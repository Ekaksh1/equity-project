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

    def test_keeps_the_newest_seven_and_one_a_week_for_eight_weeks(self):
        make_db(self.db, rows=1)
        for day in range(100):  # Thursday 24 Dec to Friday 2 Apr
            self.back_up(self.now + timedelta(days=day))
        kept = [p.name[8:16] for p in backup.backups(self.dir)]
        self.assertEqual(kept[:7], ["20270402", "20270401", "20270331", "20270330", "20270329", "20270328", "20270327"])
        self.assertEqual(kept[7:], ["20270321", "20270314", "20270307", "20270228", "20270221", "20270214"])  # Sundays

    def test_many_backups_in_one_day_do_not_push_out_older_weeks(self):
        make_db(self.db, rows=1)
        self.back_up(self.now - timedelta(days=7))
        for minute in range(10):
            self.back_up(self.now + timedelta(minutes=minute))
        kept = backup.backups(self.dir)
        self.assertEqual((len(kept), kept[-1].name), (8, "history_20261217_161500.db"))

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

    def due(self, now, **kwargs):
        return backup.backup_if_due(db_path=self.db, folder=self.dir, now=now, **kwargs)

    def test_one_a_day(self):
        make_db(self.db)
        self.assertIsNotNone(self.due(self.now))
        self.assertIsNone(self.due(self.now + timedelta(hours=6)))
        self.assertIsNotNone(self.due(self.now + timedelta(hours=17)))  # the next morning
        self.assertEqual(len(backup.backups(self.dir)), 2)

    def test_a_finished_run_is_copied_even_after_a_backup_that_day(self):
        make_db(self.db)
        self.due(self.now)
        self.assertIsNotNone(self.due(self.now + timedelta(minutes=5), new_results=True))


class TestSummary(BackupTest):
    def test_no_backup_yet(self):
        self.assertEqual(backup.summary(self.dir), "No backup yet. The daily run makes one each day.")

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
        backed_up.assert_called_once_with()

    def test_the_backup_comes_after_the_days_run(self):
        from src import autorun
        order = []
        with patch.object(autorun, "is_due", return_value=(True, "due")), \
                patch.object(autorun, "get_current_csv_file", return_value=Path("list.csv")), \
                patch.object(autorun.stock_lists, "describe", return_value=None), \
                patch.object(autorun, "_paper_days", return_value=0), \
                patch.object(autorun, "_paper_expected", return_value=False), \
                patch("src.data_check.check_if_due"), \
                patch("src.pipeline.run_full_pipeline", side_effect=lambda *a, **k: order.append("run")), \
                patch.object(backup, "backup_if_due", side_effect=lambda **k: order.append(k)):
            self.assertEqual(autorun.run_if_due(), 0)
        self.assertEqual(order, ["run", {"new_results": True}])

    def test_a_failed_backup_does_not_stop_the_run(self):
        from src import autorun
        with patch.object(autorun, "is_due", return_value=(False, "no new trading day")), \
                patch.object(backup, "backup_if_due", side_effect=OSError("disk full")):
            with self.assertLogs("src.autorun", level="WARNING") as logs:
                self.assertEqual(autorun.run_if_due(), 0)
        self.assertIn("disk full", " ".join(logs.output))


if __name__ == "__main__":
    unittest.main()
