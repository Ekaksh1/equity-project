"""Tests for the breakout track record (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import pandas as pd

from src import database, track


def sessions(start: str, count: int, tz: str = "Asia/Kolkata", skip: tuple[str, ...] = ()) -> pd.DatetimeIndex:
    days = pd.bdate_range(start, periods=count + len(skip))
    days = days[~days.isin(pd.to_datetime(list(skip)))][:count]
    return days.tz_localize(tz)


def prices(start: str, count: int, opens, closes, skip: tuple[str, ...] = ()) -> pd.DataFrame:
    index = sessions(start, count, skip=skip)
    return pd.DataFrame({"Open": opens, "High": closes, "Low": opens, "Close": closes, "Volume": 1000}, index=index)


class TestEntry(unittest.TestCase):
    def test_seen_after_the_close_buys_the_next_open(self):
        self.assertEqual(track.first_tradable_day("2026-12-22", "2026-12-22T16:20:00+05:30"), pd.Timestamp("2026-12-23"))

    def test_seen_before_the_open_buys_that_day(self):
        self.assertEqual(track.first_tradable_day("2026-12-22", "2026-12-23T08:00:00+05:30"), pd.Timestamp("2026-12-23"))

    def test_seen_during_market_hours_waits_a_day(self):
        self.assertEqual(track.first_tradable_day("2026-12-22", "2026-12-23T11:00:00+05:30"), pd.Timestamp("2026-12-24"))


class TestMeasure(unittest.TestCase):
    def setUp(self):
        n = 70
        self.stock = prices("2026-01-01", n, opens=np.arange(100, 100 + n, dtype=float),
                            closes=np.arange(101, 101 + n, dtype=float))
        self.nifty = prices("2026-01-01", n, opens=np.full(n, 1000.0), closes=np.full(n, 1010.0),
                            skip=("2026-01-07",))  # Yahoo leaves out a day for the index

    def test_returns_from_the_entry_open(self):
        signal = {"signal_date": "2026-01-01", "first_seen_at": "2026-01-01T16:15:00"}
        out = track.measure(signal, self.stock, self.nifty)
        self.assertEqual(out["entry_date"], "2026-01-02")
        self.assertEqual(out["entry_price"], 101.0)
        self.assertAlmostEqual(out["ret_5"], 107.0 / 101.0 - 1)  # close 5 sessions after entry
        self.assertAlmostEqual(out["nifty_5"], 1010.0 / 1000.0 - 1)
        self.assertIsNotNone(out["ret_60"])

    def test_horizons_not_reached_stay_empty(self):
        signal = {"signal_date": "2026-03-20", "first_seen_at": "2026-03-20T16:15:00"}
        out = track.measure(signal, self.stock, self.nifty)
        self.assertIsNotNone(out["ret_5"])
        self.assertIsNone(out["ret_20"])
        self.assertIsNone(out["ret_60"])

    def test_no_session_after_the_signal_yet(self):
        signal = {"signal_date": "2026-12-31", "first_seen_at": "2026-12-31T16:15:00"}
        self.assertIsNone(track.measure(signal, self.stock, self.nifty)["entry_date"])

    def test_missing_nifty_day_uses_the_previous_close(self):
        signal = {"signal_date": "2026-01-06", "first_seen_at": "2026-01-06T16:15:00"}  # entry on the 7th
        out = track.measure(signal, self.stock, self.nifty)
        self.assertEqual(out["entry_date"], "2026-01-07")
        self.assertAlmostEqual(out["nifty_5"], 0.0)  # 1010 previous close to 1010 close


class TestRecordAndUpdate(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(database, "DB_PATH", Path(tmp.name) / "history.db")
        p.start()
        self.addCleanup(p.stop)

    def run_with(self, started_at, status="finished", breakout=True, date="2026-01-01"):
        run_id = database.start_run("Full analysis", "schedule", started_at=started_at)
        stock = {"symbol": "TCS.NS", "name": "TCS", "f_score": 60.0, "breakout": int(breakout),
                 "breakout_date": f"{date}T00:00:00" if breakout else None}
        database.finish_run(run_id, status, stocks=[stock])
        return run_id

    def test_a_signal_is_dated_by_the_first_run_that_saw_it(self):
        first = self.run_with("2026-01-01T16:15:00")
        self.run_with("2026-01-02T16:15:00")  # still a breakout the next day: same signal
        self.run_with("2026-01-02T17:00:00", status="failed", date="2026-01-02")
        self.assertEqual(database.record_signals(), 1)
        self.assertEqual(database.record_signals(), 0)
        row = database.signals().iloc[0]
        self.assertEqual((row["signal_date"], row["first_run_id"], row["first_seen_at"]),
                         ("2026-01-01", first, "2026-01-01T16:15:00"))

    def test_update_measures_pending_signals(self):
        self.run_with("2026-01-01T16:15:00")
        stock = TestMeasure()
        stock.setUp()
        with patch.object(track, "_stock_prices", return_value=stock.stock), \
                patch.object(track, "_benchmark_prices", return_value=stock.nifty):
            self.assertEqual(track.update(), 1)
            row = database.signals().iloc[0]
            self.assertEqual(row["entry_date"], "2026-01-02")
            self.assertIsNotNone(row["measured_at"])
            self.assertEqual(track.update(), 0)  # all horizons done, nothing left to measure

    def test_a_stock_that_cannot_be_priced_is_skipped(self):
        self.run_with("2026-01-01T16:15:00")
        with patch.object(track, "_stock_prices", side_effect=ValueError("gone")), \
                patch.object(track, "_benchmark_prices", return_value=pd.DataFrame()):
            self.assertEqual(track.update(), 0)


class TestMainPicks(unittest.TestCase):
    """Main picks are recorded the day they become one, not on every run they stay one."""

    setUp = TestRecordAndUpdate.setUp

    def pick(self, day, picked, symbol="TCS.NS", status="finished"):
        run_id = database.start_run("Full analysis", "schedule", started_at=f"{day}T16:15:00")
        database.finish_run(run_id, status, stocks=[{"symbol": symbol, "name": "TCS", "main_pick": picked}])

    def recorded(self):
        database.record_main_picks()
        table = database.signals()
        return sorted(table[table["kind"] == database.MAIN_PICK]["signal_date"])

    def test_recorded_once_while_it_stays_a_pick(self):
        for day in ("2026-01-01", "2026-01-02", "2026-03-20"):
            self.pick(day, 1)
        self.assertEqual(self.recorded(), ["2026-01-01"])
        self.assertEqual(database.record_main_picks(), 0)

    def test_a_short_gap_is_not_a_new_pick_but_a_long_one_is(self):
        for day, picked in (("2026-01-01", 1), ("2026-01-05", 0), ("2026-01-06", 1), ("2026-02-10", 0), ("2026-02-11", 1)):
            self.pick(day, picked)
        self.assertEqual(self.recorded(), ["2026-01-01", "2026-02-11"])

    def test_old_and_failed_runs_record_nothing(self):
        self.pick("2026-01-01", None)
        self.pick("2026-01-02", 1, status="failed")
        self.assertEqual(self.recorded(), [])

    def test_update_records_them_too(self):
        self.pick("2026-01-01", 1)
        with patch.object(track, "_stock_prices", return_value=pd.DataFrame()), \
                patch.object(track, "_benchmark_prices", return_value=pd.DataFrame()):
            track.update()
        self.assertEqual(database.signals()["kind"].tolist(), [database.MAIN_PICK])

    def test_an_older_database_gains_the_column(self):
        self.pick("2026-01-01", 1)
        with database.get_connection() as conn:
            conn.execute("ALTER TABLE run_stocks DROP COLUMN main_pick")
            conn.execute("UPDATE meta SET value = '4' WHERE key = 'schema_version'")
        self.assertEqual(self.recorded(), [])
        self.pick("2026-01-02", 1)
        self.assertEqual(self.recorded(), ["2026-01-02"])


class TestTodayPicks(unittest.TestCase):
    """Picks today are recorded the day a stock first passes, like main picks, under their own kind."""

    setUp = TestRecordAndUpdate.setUp

    def pick(self, day, picked, status="finished"):
        run_id = database.start_run("Full analysis", "schedule", started_at=f"{day}T16:15:00")
        database.finish_run(run_id, status, stocks=[{"symbol": "TCS.NS", "name": "TCS", "today_pick": picked}])

    def recorded(self):
        database.record_today_picks()
        table = database.signals()
        return sorted(table[table["kind"] == database.TODAY_PICK]["signal_date"])

    def test_recorded_once_while_it_stays_a_pick(self):
        for day in ("2026-01-01", "2026-01-02"):
            self.pick(day, 1)
        self.assertEqual(self.recorded(), ["2026-01-01"])
        self.assertEqual(database.record_today_picks(), 0)

    def test_a_long_gap_is_a_new_pick(self):
        for day, picked in (("2026-01-01", 1), ("2026-02-10", 0), ("2026-02-11", 1)):
            self.pick(day, picked)
        self.assertEqual(self.recorded(), ["2026-01-01", "2026-02-11"])

    def test_old_and_failed_runs_record_nothing(self):
        self.pick("2026-01-01", None)
        self.pick("2026-01-02", 1, status="failed")
        self.assertEqual(self.recorded(), [])

    def test_update_records_them_and_the_page_names_them(self):
        from src import track_page
        self.pick("2026-01-01", 1)
        with patch.object(track, "_stock_prices", return_value=pd.DataFrame()), \
                patch.object(track, "_benchmark_prices", return_value=pd.DataFrame()):
            track.update()
        self.assertEqual(database.signals()["kind"].tolist(), [database.TODAY_PICK])
        self.assertEqual(track_page.KIND_NAMES[database.TODAY_PICK], "Picks today")

    def test_an_older_database_gains_the_column(self):
        self.pick("2026-01-01", 1)
        with database.get_connection() as conn:
            conn.execute("ALTER TABLE run_stocks DROP COLUMN today_pick")
            conn.execute("UPDATE meta SET value = '6' WHERE key = 'schema_version'")
        self.assertEqual(self.recorded(), [])
        self.pick("2026-01-02", 1)
        self.assertEqual(self.recorded(), ["2026-01-02"])


class TestSummary(unittest.TestCase):
    def test_averages_against_the_nifty(self):
        table = pd.DataFrame({
            "ret_5": [0.10, -0.02, None], "nifty_5": [0.02, 0.01, None],
            "ret_20": [None] * 3, "nifty_20": [None] * 3, "ret_60": [None] * 3, "nifty_60": [None] * 3,
        })
        five, twenty, _ = track.summary(table)
        self.assertEqual((five["count"], five["beat"]), (2, 1))
        self.assertAlmostEqual(five["excess"], ((0.10 - 0.02) + (-0.02 - 0.01)) / 2)
        self.assertEqual(twenty["count"], 0)


class TestSignalRows(unittest.TestCase):
    def test_a_waiting_signal_beside_a_bought_one(self):
        from src import track_page

        shared = {"name": "", "kind": "Main pick", "first_seen_at": "2026-12-28T16:15:08",
                  **{f"{k}_{n}": None for k in ("ret", "nifty") for n in track.HORIZONS}}
        table = pd.DataFrame([{"symbol": "A.NS", "signal_date": "2026-12-25", "entry_date": "2026-12-28", "entry_price": 100.0, **shared},
                              {"symbol": "B.NS", "signal_date": "2026-12-28", "entry_date": None, "entry_price": None, **shared}])
        self.assertEqual([r["entry"] for r in track_page.signal_rows(table)], ["28 Dec 26 at 100.00", "Next open"])


if __name__ == "__main__":
    unittest.main()
