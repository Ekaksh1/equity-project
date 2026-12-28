"""Tests for the paper portfolio (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import history, paper, store
from src.config import F_SCORE_COLUMN
from tests.helpers import use_temp_store


def bars(days, price=100.0, splits=None) -> pd.DataFrame:
    index = pd.DatetimeIndex(days).tz_localize("Asia/Kolkata")
    values = price if isinstance(price, list) else [price] * len(days)
    return pd.DataFrame({"Open": values, "Close": values, "Stock Splits": [(splits or {}).get(i, 0.0) for i in range(len(days))]},
                        index=index)


def picks(*rows) -> pd.DataFrame:
    return pd.DataFrame([{"symbol": s, "name": s[:-3], F_SCORE_COLUMN: score, "avg_traded_value": traded,
                          "near_high": True, "value": False, "thin": False} for s, score, traded in rows])


class PaperCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        use_temp_store(self, Path(folder.name))
        self.days = pd.bdate_range("2026-12-28", periods=80)

    def run_day(self, n, stocks, prices=None, nifty=None, at="16:20"):
        """The full analysis on the evening of session n; every stock costs 100 unless given."""
        seen = self.days[:n + 1]
        table = {k: v.iloc[:n + 1] for k, v in (prices or {}).items()}
        with patch.object(paper, "_load_stocks", return_value=stocks), \
                patch.object(paper.track, "_stock_prices", side_effect=lambda s: table.get(s, bars(seen))), \
                patch.object(paper.track, "_benchmark_prices", return_value=nifty if nifty is not None else bars(seen, 1000.0)):
            return paper.update(f"{self.days[n].date()}T{at}:00+05:30")


class TestBuying(PaperCase):
    def test_orders_the_two_best_picks_and_buys_at_the_next_open(self):
        stocks = picks(("LOW.NS", 7, 9e9), ("BIG.NS", 8, 5e8), ("SMALL.NS", 8, 2e8), ("US", 9, 9e9))
        self.run_day(0, stocks)
        self.assertEqual([t["symbol"] for t in paper.trades("ordered")], ["BIG.NS", "SMALL.NS"])
        self.assertEqual(paper.account()["cash"], 1_000_000)
        self.run_day(1, stocks)
        held = paper.trades("held")
        self.assertEqual([t["symbol"] for t in held], ["BIG.NS", "SMALL.NS"])
        self.assertEqual(held[0]["entry_date"], "2026-12-29")
        self.assertEqual(held[0]["shares"], 498)  # 50,000 / (100 + 0.2185%), whole shares
        self.assertAlmostEqual(paper.account()["cash"], 1_000_000 - 2 * 498 * 100 * 1.002185, places=2)
        self.assertEqual([t["symbol"] for t in paper.trades("ordered")], ["LOW.NS"])  # nothing held is bought again

    def test_running_twice_the_same_day_changes_nothing(self):
        stocks = picks(*[(f"S{i}.NS", 8, i) for i in range(1, 9)])
        self.run_day(0, stocks)
        self.run_day(0, stocks, at="18:00")
        self.assertEqual(len(paper.trades("ordered")), 2)
        self.assertEqual(len(paper.days()), 1)

    def test_a_share_dearer_than_the_slot_is_passed_over(self):
        stocks = picks(("DEAR.NS", 9, 9e9), ("OK.NS", 7, 1e8))
        self.run_day(0, stocks, {"DEAR.NS": bars(self.days, 60_000.0)})
        self.assertEqual([t["symbol"] for t in paper.trades("ordered")], ["OK.NS"])

    def test_never_more_than_twenty_and_cash_never_goes_negative(self):
        stocks = picks(*[(f"S{i}.NS", 8, i) for i in range(1, 41)])
        for n in range(15):
            self.run_day(n, stocks)
        self.assertEqual(len(paper.trades("held")), 20)
        self.assertEqual(paper.trades("ordered"), [])
        self.assertGreaterEqual(paper.account()["cash"], 0)

    def test_an_order_with_no_price_is_cancelled(self):
        stopped = bars(self.days[:1])
        self.run_day(0, picks(("GONE.NS", 8, 1)), {"GONE.NS": stopped})
        for n in range(1, 7):
            self.run_day(n, picks(), {"GONE.NS": stopped})
        self.assertEqual(paper.trades("ordered"), [])
        self.assertEqual(len(paper.trades("cancelled")), 1)

    def test_no_account_before_there_are_results(self):
        self.run_day(0, pd.DataFrame())
        self.assertIsNone(paper.account())
        self.assertIsNone(paper.message())


class TestRealResults(PaperCase):
    def test_finds_the_main_picks_in_the_saved_results(self):
        store.write_stocks(pd.DataFrame([{"symbol": "A.NS", "name": "A", F_SCORE_COLUMN: 8, "price_to_book": 1.0,
                                          "avg_traded_value": 1e9, "thin": False}]))
        self.assertEqual(list(paper._candidates(paper._load_stocks(), set())["symbol"]), ["A.NS"])


class TestHolding(PaperCase):
    def test_sells_at_the_open_after_sixty_sessions(self):
        price = bars(self.days, [100.0] * 61 + [110.0] * 19)  # bought at session 1, sold at session 61
        self.run_day(0, picks(("A.NS", 8, 1)), {"A.NS": price})
        self.run_day(1, picks(), {"A.NS": price})
        self.run_day(60, picks(("A.NS", 8, 1)), {"A.NS": price})
        self.assertIn("Selling next session: A", paper.message())
        self.assertEqual(paper.trades("ordered"), [])  # still held, so not bought again
        self.run_day(61, picks(), {"A.NS": price})
        sold = paper.trades("sold")[0]
        self.assertEqual((sold["exit_date"], sold["exit_price"]), (str(self.days[61].date()), 110.0))
        gain = 498 * 110 * (1 - 0.002035) - 16 - 498 * 100 * 1.002185
        self.assertAlmostEqual(paper.account()["cash"], 1_000_000 + gain, places=2)
        self.assertAlmostEqual(paper.net_return(sold), gain / (498 * 100 * 1.002185))
        self.assertIn("Sold: A (+9.", paper.message())

    def test_a_split_changes_the_shares_not_the_value(self):
        before = bars(self.days)
        self.run_day(0, picks(("A.NS", 8, 1)), {"A.NS": before})
        self.run_day(1, picks(), {"A.NS": before})
        value = paper.days()[-1]["value"]
        after = bars(self.days, 50.0, splits={2: 2.0})  # Yahoo restates the older prices too
        self.run_day(2, picks(), {"A.NS": after})
        self.run_day(3, picks(), {"A.NS": after})
        held = paper.trades("held")[0]
        self.assertEqual((held["shares"], held["entry_price"]), (996, 50.0))
        self.assertAlmostEqual(paper.days()[-1]["value"], value)

    def test_a_split_listed_late_is_still_applied_once(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.run_day(1, picks())
        value = paper.days()[-1]["value"]
        unlisted = bars(self.days, [100.0] * 2 + [50.0] * 78)  # the price halves with no split on record
        self.run_day(2, picks(), {"A.NS": unlisted})
        listed = bars(self.days, 50.0, splits={2: 2.0})
        for n in (3, 4):
            self.run_day(n, picks(), {"A.NS": listed})
        self.assertEqual(paper.trades("held")[0]["shares"], 996)
        self.assertAlmostEqual(paper.days()[-1]["value"], value)

    def test_a_split_already_in_the_entry_price_is_not_applied(self):
        on_entry = bars(self.days, 50.0, splits={1: 2.0})
        self.run_day(0, picks(("A.NS", 8, 1)))
        for n in (1, 2):
            self.run_day(n, picks(), {"A.NS": on_entry})
        held = paper.trades("held")[0]
        self.assertEqual((held["shares"], held["entry_price"]), (997, 50.0))

    def test_a_split_before_a_catch_up_purchase_is_not_applied(self):
        prices = bars(self.days, 50.0, splits={2: 2.0})
        self.run_day(0, picks(("A.NS", 8, 1)))
        for n in (3, 4):  # days 1 and 2 were missed, so the entry price is already restated
            self.run_day(n, picks(), {"A.NS": prices})
        self.assertEqual(paper.trades("held")[0]["shares"], 997)

    def test_a_zero_price_counts_as_missing(self):
        price = bars(self.days, [100.0, 0.0] + [100.0] * 78)
        self.run_day(0, picks(("A.NS", 8, 1)), {"A.NS": price})
        self.run_day(1, picks(), {"A.NS": price})
        self.assertEqual(paper.trades("held"), [])
        self.run_day(2, picks(), {"A.NS": price})
        self.assertEqual(paper.trades("held")[0]["entry_date"], str(self.days[2].date()))

    def test_missing_prices_keep_the_last_known_value(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.run_day(1, picks())
        value = paper.days()[-1]["value"]
        self.run_day(2, picks(), {"A.NS": pd.DataFrame()})
        self.assertAlmostEqual(paper.days()[-1]["value"], value)


class TestStoppedTrading(PaperCase):
    def hold_until(self, last, prices, picked=pd.DataFrame()):  # noqa: B008
        """Buy A at session 1, then run every session up to last with these prices for it."""
        self.run_day(0, picks(("A.NS", 8, 1)))
        for n in range(1, last + 1):
            self.run_day(n, picked, {"A.NS": prices(n)})

    def check_sold(self):
        sold = paper.trades("sold")[0]
        self.assertEqual((sold["stopped"], sold["exit_price"], sold["exit_date"]), (1, 100.0, str(self.days[22].date())))
        self.assertAlmostEqual(sold["received"], 498 * 100 * (1 - 0.002035) - 16)
        self.assertIn("Sold: A (-0.5%, stopped trading)", paper.message())

    def test_sold_at_the_last_price_after_twenty_sessions_without_one(self):
        ends = bars(self.days[:3])  # last price at session 2
        self.hold_until(21, lambda n: ends)
        self.assertEqual(len(paper.trades("held")), 1)
        self.run_day(22, picks(), {"A.NS": ends})
        self.check_sold()

    def test_also_when_yahoo_drops_the_stock(self):
        self.hold_until(22, lambda n: bars(self.days[:3]) if n < 3 else pd.DataFrame())
        self.check_sold()

    def test_a_price_in_between_starts_the_count_again(self):
        gap = bars(self.days[[0, 1, 2, 15]])
        self.hold_until(30, lambda n: gap[gap.index <= self.days[n].tz_localize("Asia/Kolkata")])
        self.assertEqual(len(paper.trades("held")), 1)

    def test_it_is_not_bought_again(self):
        self.hold_until(24, lambda n: bars(self.days[:3]), picks(("A.NS", 8, 1)))
        self.assertEqual(len(paper.trades("sold")), 1)
        self.assertEqual(paper.trades("ordered"), [])


class TestHook(PaperCase):
    def run_kind(self, kind, error=None):
        with patch.object(paper, "update", side_effect=error) as update, patch("src.track.update"):
            with history.recorded_run(kind, "schedule", None):
                pass
        return update

    def test_only_a_full_analysis_trades(self):
        self.assertEqual(self.run_kind("Full analysis").call_count, 1)
        self.assertEqual(self.run_kind("F-Scores").call_count, 0)

    def test_a_problem_never_fails_the_run(self):
        self.run_kind("Full analysis", error=RuntimeError("boom"))


class TestMessage(PaperCase):
    def test_says_what_happened(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.assertIn("Buying next session: A", paper.message())
        rising = bars(self.days[:2], [1000.0, 1002.0])
        self.run_day(1, picks(("B.NS", 8, 1)), nifty=rising)
        self.assertEqual(paper.message().splitlines(), [
            "Paper portfolio, 29 Dec: ₹9,99,891 (0.0%)", "Nifty 50 since start: +0.2%", "Bought: A. Sold: none",
            "Buying next session: B", "Holding 1 of 20"])

    def test_rupees_use_indian_grouping(self):
        self.assertEqual([paper.rupees(v) for v in (999, 100000, 12345678, -50000)], ["₹999", "₹1,00,000", "₹1,23,45,678", "-₹50,000"])

    def test_worst_fall(self):
        self.assertAlmostEqual(paper.worst_fall([100, 120, 90, 110]), -0.25)
        self.assertEqual(paper.worst_fall([]), 0.0)


if __name__ == "__main__":
    unittest.main()
