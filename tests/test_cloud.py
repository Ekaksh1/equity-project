"""The Supabase copy. The last class needs a real Postgres server that may be written to:
set EQUITY_TEST_POSTGRES to its link, e.g. postgresql://tester@127.0.0.1:55439/postgres. Without it they are skipped.
"""

import json
import os
import sqlite3
import tempfile
import unittest
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
from unittest.mock import patch

import psycopg

from src import cloud, database

SERVER = os.getenv("EQUITY_TEST_POSTGRES")
SECRET = "postgresql://postgres.abcproject:hunter2@aws-0.pooler.supabase.com:5432/postgres"


class CloudCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.db = self.folder / "history.db"
        for target, name, value in ((cloud, "SETTINGS_FILE", self.folder / "cloud.json"),
                                    (cloud, "STATUS_FILE", self.folder / "cloud_status.json"), (database, "DB_PATH", self.db)):
            patcher = patch.object(target, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        for target in ("src.cloud._notify", "src.whatsapp.send"):
            patcher = patch(target)
            setattr(self, target.rsplit(".", 1)[1], patcher.start())
            self.addCleanup(patcher.stop)

    def set_up_link(self, url=SECRET):
        cloud.SETTINGS_FILE.write_text(json.dumps({"url": url}), encoding="utf-8")

    def add_run(self, started="2026-12-28T16:15:00", stocks=("A.NS", "B.NS"), swings=3):
        run = database.start_run("Full analysis", "schedule", started_at=started)
        database.finish_run(run, "finished", stocks=[{"symbol": s, "price": 10.5, "name": "é ₹\ttab\\"} for s in stocks],
                            swings=[{"symbol": "A.NS", "date": f"2026-12-{d + 1:02}", "swing_type": "High", "price": d} for d in range(swings)],
                            finished_at=started)
        return run


class TestSettings(CloudCase):
    def test_off_until_the_link_is_filled_in(self):
        self.assertFalse(cloud.is_set_up())
        cloud.make_settings_file()
        self.assertFalse(cloud.is_set_up())
        self.assertIn("Off.", cloud.summary())
        self.set_up_link()
        cloud.make_settings_file()  # leaves a filled one alone
        self.assertTrue(cloud.is_set_up())

    def test_not_set_up_does_nothing(self):
        self.add_run()
        with patch.object(cloud, "copy_now") as copy:
            cloud.copy_if_due(new_results=True)
        copy.assert_not_called()

    def test_the_password_placeholder_is_noticed(self):
        self.set_up_link("postgresql://postgres.x:[YOUR-PASSWORD]@db.example.com:5432/postgres")
        with self.assertRaisesRegex(cloud.CloudError, "YOUR-PASSWORD"):
            cloud._connect()


class TestFailures(CloudCase):
    def fail(self, text):
        self.set_up_link()
        self.add_run()
        with patch("psycopg.connect", side_effect=psycopg.OperationalError(text)), self.assertLogs("src.cloud", "WARNING") as logs:
            cloud.copy_if_due(new_results=True)
        self.assertNotIn("hunter2", "".join(logs.output) + cloud.STATUS_FILE.read_text(encoding="utf-8"))
        self.assertNotIn("abcproject", "".join(logs.output) + cloud.STATUS_FILE.read_text(encoding="utf-8"))
        return cloud.problem()

    def test_a_switched_off_project_says_how_to_switch_it_on(self):
        problem = self.fail("FATAL: (ENOTFOUND) tenant/user postgres.abcproject not found")
        self.assertIn("press Restore", problem)
        self.assertIn("supabase.com/dashboard", problem)
        self._notify.assert_called_once_with(problem)
        self.send.assert_called_once()

    def test_no_answer_and_wrong_password_say_so(self):
        self.assertEqual(self.fail("connection timeout expired"), cloud.NO_ANSWER)
        self.assertEqual(self.fail('password authentication failed for user "postgres"'), cloud.PASSWORD)

    def test_reminds_once_a_day_until_it_works(self):
        self.fail("tenant/user not found")
        self.fail("tenant/user not found")
        self.assertEqual(self._notify.call_count, 1)
        cloud._save_status(told="2026-01-01")
        self.fail("tenant/user not found")
        self.assertEqual(self._notify.call_count, 2)


class TestWhenDue(CloudCase):
    def copies(self, copied_at, problem=None, new_results=False):
        cloud._save_status(copied_at=copied_at and copied_at.isoformat(), problem=problem, told="x")
        with patch.object(cloud, "copy_now") as copy:
            cloud.copy_if_due(new_results=new_results)
        return copy.called

    def test_when_it_copies(self):
        self.set_up_link()
        self.add_run(datetime.now().replace(microsecond=0).isoformat())
        later = datetime.now() + timedelta(minutes=5)
        self.assertFalse(self.copies(later))
        self.assertTrue(self.copies(later, new_results=True))
        self.assertTrue(self.copies(later, problem=cloud.OFF))
        self.assertFalse(self.copies(later, problem=cloud.FULL))
        self.assertTrue(self.copies(None))
        self.assertTrue(self.copies(datetime.now() - timedelta(days=1, minutes=1)))


@unittest.skipUnless(SERVER, "needs EQUITY_TEST_POSTGRES")
class TestRealServer(CloudCase):
    def setUp(self):
        super().setUp()
        patcher = patch.object(cloud, "SCHEMA", "equity_tests")
        patcher.start()
        self.addCleanup(patcher.stop)
        self.query("DROP SCHEMA IF EXISTS equity_tests CASCADE")
        self.set_up_link(SERVER)

    def query(self, text):
        with psycopg.connect(SERVER, autocommit=True) as remote:
            cursor = remote.execute(text)
            return cursor.fetchall() if cursor.description else None

    def contents(self, path=None):
        with closing(sqlite3.connect(path or self.db)) as conn:
            tables = [n for (n,) in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
            return {t: sorted(conn.execute(f'SELECT * FROM "{t}"').fetchall(), key=repr) for t in tables}

    def test_copy_and_bring_back(self):
        self.add_run()
        self.add_run("2026-12-29T16:15:00")
        with closing(sqlite3.connect(self.db)) as conn:
            conn.execute('CREATE TABLE odd ("Signal: a %s" REAL, "When" TIMESTAMP)')
            conn.executemany("INSERT INTO odd VALUES (?, ?)", [(1.5, "2026-12-29 00:00:00"), ("not a number", None), (None, None)])
            conn.commit()
        cloud.copy_now()
        before = self.contents()
        self.db.unlink()
        rows = cloud.restore()
        self.assertEqual(self.contents(), before)
        self.assertEqual((rows["runs"], rows["run_swings"]), (2, 6))
        self.assertGreater(self.add_run("2026-12-30T16:15:00"), 2)  # ids carry on

    def test_only_new_runs_are_sent_again(self):
        self.add_run()
        cloud.copy_now()
        self.query("UPDATE equity_tests.run_swings SET price = 99")  # stays, so it was not sent again
        self.add_run("2026-12-29T16:15:00")
        cloud.copy_now()
        self.assertEqual(self.query("SELECT run_id, COUNT(*), MAX(price) FROM equity_tests.run_swings GROUP BY 1 ORDER BY 1"),
                         [(1, 3, 99.0), (2, 3, 2.0)])

    def test_a_partly_missing_run_is_sent_again(self):
        self.add_run()
        cloud.copy_now()
        self.query("DELETE FROM equity_tests.run_swings WHERE price = 1")
        cloud.copy_now()
        self.assertEqual(self.query("SELECT COUNT(*) FROM equity_tests.run_swings"), [(3,)])

    def test_changed_and_dropped_tables(self):
        self.add_run()
        with database.get_connection() as conn:
            conn.execute("CREATE TABLE old (n INTEGER)")
        cloud.copy_now()
        with database.get_connection() as conn:
            conn.execute("DROP TABLE old")
            conn.execute("ALTER TABLE watchlist ADD COLUMN extra TEXT")
            conn.execute("INSERT INTO watchlist VALUES ('A.NS', '', 'x', 'y', 'more')")
        cloud.copy_now()
        self.assertEqual(self.query("SELECT extra FROM equity_tests.watchlist"), [("more",)])
        self.assertEqual(self.query("SELECT to_regclass('equity_tests.old')"), [(None,)])

    def test_an_empty_new_pc_does_not_wipe_the_cloud(self):
        self.add_run()
        cloud.copy_now()
        self.db.unlink()
        database.init_schema()
        with self.assertRaisesRegex(cloud.CloudError, "cloud-restore"):
            cloud.copy_now()
        self.assertEqual(self.query("SELECT COUNT(*) FROM equity_tests.run_stocks"), [(2,)])

    def test_newer_results_here_are_not_replaced_unless_asked(self):
        self.add_run()
        cloud.copy_now()
        self.add_run("2026-12-29T16:15:00")
        before = self.contents()
        with self.assertRaisesRegex(cloud.CloudError, "--replace"):
            cloud.restore()
        self.assertEqual(self.contents(), before)
        cloud.restore(replace=True)
        self.assertEqual(len(self.contents()["runs"]), 1)
        [saved] = (self.folder / "backups").glob("history_*.db")
        self.assertEqual(self.contents(saved), before)

    def test_a_failed_copy_leaves_the_last_one_whole(self):
        self.add_run()
        cloud.copy_now()
        self.add_run("2026-12-29T16:15:00")
        real = cloud._copy_table

        def break_late(local, remote, table, *args):
            if table == "watchlist":
                raise RuntimeError("cut off")
            real(local, remote, table, *args)
        with patch.object(cloud, "_copy_table", break_late), self.assertRaises(cloud.CloudError):
            cloud.copy_now()
        self.assertEqual(self.query("SELECT COUNT(*) FROM equity_tests.runs"), [(1,)])

    def test_nothing_to_bring_back(self):
        with self.assertRaisesRegex(cloud.CloudError, "no copy yet"):
            cloud.restore()
        self.assertFalse(self.db.exists())


if __name__ == "__main__":
    unittest.main()
