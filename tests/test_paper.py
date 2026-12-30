"""Tests for the paper portfolio (no network)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import history, paper, store
from src.config import (
    F_SCORE_COLUMN,
    PLEDGE_COLUMN,
    PLEDGE_KIND_COLUMN,
    PLEDGE_QUARTER_COLUMN,
    Z_SCORE_COLUMN,
)
from tests.helpers import use_temp_store


def bars(days, price=100.0, splits=None, low=None) -> pd.DataFrame:
    index = pd.DatetimeIndex(days).tz_localize("Asia/Kolkata")
    values = price if isinstance(price, list) else [price] * len(days)
    return pd.DataFrame({"Open": values, "Low": low or values, "Close": values, "Stock Splits": [(splits or {}).get(i, 0.0) for i in range(len(days))]},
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


class TestUptrend(PaperCase):
    """The second portfolio: buys only in an uptrend, and sells 20% down."""

    def run_trend(self, n, stocks, prices=None, rising=True):
        seen = self.days[:n + 1]
        table = {k: v.iloc[:n + 1] for k, v in (prices or {}).items()}
        with patch.object(paper, "_load_stocks", return_value=stocks), \
                patch.object(paper, "in_uptrend", side_effect=rising if callable(rising) else lambda p: rising), \
                patch.object(paper.track, "_stock_prices", side_effect=lambda s: table.get(s, bars(seen))), \
                patch.object(paper.track, "_benchmark_prices", return_value=bars(seen, 1000.0)):
            return paper.update(f"{self.days[n].date()}T16:20:00+05:30", paper.UPTREND)

    def buy(self, price):
        self.run_trend(0, picks(("A.NS", 8, 1)), {"A.NS": price})

    def sold(self):
        return paper.trades("sold", paper.UPTREND)

    def test_what_counts_as_an_uptrend(self):
        days = pd.bdate_range("2026-01-01", periods=260)
        up = [100.0 + i for i in range(260)]
        self.assertTrue(paper.in_uptrend(bars(days, up)))
        self.assertFalse(paper.in_uptrend(bars(days, up[::-1])))
        self.assertFalse(paper.in_uptrend(bars(days, up[:-1] + [320.0])))  # fell below its 50-day average
        self.assertFalse(paper.in_uptrend(bars(days[:199], up[:199])))  # too little history to tell

    def test_passes_over_a_pick_that_is_not_rising_until_it_is(self):
        stocks = picks(("BEST.NS", 9, 1), ("NEXT.NS", 8, 1))
        price = {"BEST.NS": bars(self.days, [90.0] * 2 + [110.0] * 78)}
        above_100 = lambda p: p["Close"].iloc[-1] >= 100  # noqa: E731
        self.run_trend(0, stocks, price, above_100)
        self.assertEqual([t["symbol"] for t in paper.trades("ordered", paper.UPTREND)], ["NEXT.NS"])
        self.run_trend(2, stocks, price, above_100)
        self.assertEqual([t["symbol"] for t in paper.trades("ordered", paper.UPTREND)], ["BEST.NS"])

    def test_the_two_portfolios_keep_separate_money(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.assertIsNone(paper.account(paper.UPTREND))
        self.run_trend(0, picks(("B.NS", 8, 1)))
        self.run_trend(1, picks())
        self.assertEqual([t["symbol"] for t in paper.trades("ordered")], ["A.NS"])
        self.assertEqual([t["symbol"] for t in paper.trades("held", paper.UPTREND)], ["B.NS"])
        self.assertEqual(paper.account()["cash"], 1_000_000)

    def test_sells_at_the_limit_when_the_day_dips_to_it(self):
        price = bars(self.days, low=[100.0, 100.0, 100.0, 79.0] + [100.0] * 76)
        self.buy(price)
        for n in (1, 2):
            self.run_trend(n, picks(), {"A.NS": price})
        self.assertEqual(self.sold(), [])
        self.run_trend(3, picks(), {"A.NS": price})
        sold = self.sold()[0]
        self.assertEqual((sold["exit_price"], sold["exit_date"], sold["cut"]), (80.0, str(self.days[3].date()), 1))
        self.assertAlmostEqual(paper.account(paper.UPTREND)["cash"],
                               1_000_000 - 498 * 100 * 1.002185 + 498 * 80 * (1 - 0.002035) - 16, places=2)

    def test_sells_at_the_open_when_it_opens_below_the_limit(self):
        price = bars(self.days, [100.0] * 2 + [75.0] * 78)
        self.buy(price)
        for n in (1, 2):
            self.run_trend(n, picks(), {"A.NS": price})
        self.assertEqual(self.sold()[0]["exit_price"], 75.0)

    def test_a_fall_on_the_day_it_is_bought_counts(self):
        price = bars(self.days, low=[100.0, 70.0] + [100.0] * 78)
        self.buy(price)
        self.run_trend(1, picks(), {"A.NS": price})
        self.assertEqual(self.sold()[0]["exit_price"], 80.0)

    def test_a_fall_on_a_missed_day_is_found_later(self):
        price = bars(self.days, low=[100.0] * 3 + [70.0] + [100.0] * 76)
        self.buy(price)
        self.run_trend(1, picks(), {"A.NS": price})
        self.run_trend(5, picks(), {"A.NS": price})
        self.assertEqual(self.sold()[0]["exit_date"], str(self.days[3].date()))

    def test_a_split_is_not_a_fall(self):
        self.buy(bars(self.days))
        self.run_trend(1, picks())
        self.run_trend(2, picks(), {"A.NS": bars(self.days, 50.0, splits={2: 2.0})})
        self.assertEqual(self.sold(), [])

    def test_a_split_yahoo_lists_late_is_not_a_fall(self):
        self.buy(bars(self.days))
        self.run_trend(1, picks())
        unlisted = bars(self.days, [100.0] * 2 + [50.0] * 78)
        for n in (2, 3, 4):
            self.run_trend(n, picks(), {"A.NS": unlisted})
        self.assertEqual(self.sold(), [])
        self.run_trend(5, picks(), {"A.NS": bars(self.days, 50.0, splits={2: 2.0})})
        self.run_trend(12, picks(), {"A.NS": bars(self.days, 50.0, splits={2: 2.0})})
        self.assertEqual(self.sold(), [])

    def test_a_real_collapse_is_sold_once_no_split_turns_up(self):
        price = bars(self.days, [100.0] * 2 + [50.0] * 78)
        self.buy(price)
        for n in range(1, 9):
            self.run_trend(n, picks(), {"A.NS": price})
        self.assertEqual(self.sold()[0]["exit_price"], 50.0)

    def test_still_sells_after_sixty_sessions(self):
        price = bars(self.days, low=[100.0] * 61 + [70.0] * 19)  # the later fall comes after the sale at the open
        self.buy(price)
        self.run_trend(1, picks(), {"A.NS": price})
        self.run_trend(61, picks(), {"A.NS": price})
        self.assertEqual((self.sold()[0]["exit_price"], self.sold()[0]["cut"]), (100.0, 0))

    def test_the_first_portfolio_has_no_limit(self):
        price = bars(self.days, [100.0] * 2 + [75.0] * 78)
        self.run_day(0, picks(("A.NS", 8, 1)), {"A.NS": price})
        for n in (1, 2):
            self.run_day(n, picks(), {"A.NS": price})
        self.assertEqual(len(paper.trades("held")), 1)

    def test_the_message_covers_both(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.assertNotIn("Uptrend", paper.message())
        self.run_trend(0, picks(("B.NS", 8, 1)))
        self.assertEqual(paper.message().splitlines()[-2:], [
            "Uptrend portfolio: ₹1,000.00 (0.0%). Bought: none. Sold: none", "Buying next session: B. Holding 0 of 20"])
        self.run_day(1, picks())
        self.assertEqual(paper.message().splitlines()[-1], "Uptrend portfolio: not updated today")


class TestModel(PaperCase):
    """The third portfolio: buys the trend model's favourites, main picks or not, and sells 20% down."""

    def run_model(self, n, liked, prices=None):
        seen = self.days[:n + 1]
        stocks = pd.DataFrame([{"symbol": s, "name": s[:-3]} for s in ("A.NS", "B.NS", "C.NS", "D.NS")])
        with patch.object(paper, "_load_stocks", return_value=stocks), \
                patch.object(paper.trend_model, "favourites", side_effect=liked if isinstance(liked, Exception) else [liked]), \
                patch.object(paper.track, "_stock_prices", side_effect=lambda s: (prices or {}).get(s, bars(self.days)).iloc[:n + 1]), \
                patch.object(paper.track, "_benchmark_prices", return_value=bars(seen, 1000.0)):
            return paper.update(f"{self.days[n].date()}T16:20:00+05:30", paper.MODEL)

    def symbols(self, status):
        return [t["symbol"] for t in paper.trades(status, paper.MODEL)]

    def test_buys_its_favourites_best_first_and_not_twice(self):
        self.run_model(0, ["C.NS", "A.NS", "B.NS"])
        self.assertEqual(self.symbols("ordered"), ["C.NS", "A.NS"])
        self.assertEqual(paper.trades("ordered", paper.MODEL)[0]["name"], "C")
        self.run_model(1, ["C.NS", "A.NS", "B.NS"])
        self.assertEqual((self.symbols("held"), self.symbols("ordered")), (["C.NS", "A.NS"], ["B.NS"]))

    def test_does_not_start_without_favourites(self):
        self.assertFalse(self.run_model(0, []))
        self.assertIsNone(paper.account(paper.MODEL))

    def test_a_problem_with_the_model_still_values_and_sells(self):
        price = {"A.NS": bars(self.days, [100.0] * 2 + [75.0] * 78)}
        self.run_model(0, ["A.NS"], price)
        self.run_model(1, [], price)
        with self.assertLogs(paper.logger, "WARNING"):
            self.assertTrue(self.run_model(2, RuntimeError("boom"), price))
        self.assertEqual(paper.trades("sold", paper.MODEL)[0]["exit_price"], 75.0)

    def test_the_message_covers_it(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.run_model(0, ["B.NS"])
        self.assertEqual(paper.message().splitlines()[-2:], [
            "Model portfolio: ₹1,000.00 (0.0%). Bought: none. Sold: none", "Buying next session: B. Holding 0 of 20"])


class TestBoth(PaperCase):
    """The fourth portfolio: buys a stock only when it is a main pick and a favourite of the trend model."""

    def run_both(self, n, stocks, liked, prices=None):
        with patch.object(paper, "_load_stocks", return_value=stocks), \
                patch.object(paper.trend_model, "favourites", side_effect=liked if isinstance(liked, Exception) else [liked]), \
                patch.object(paper.track, "_stock_prices", side_effect=lambda s: (prices or {}).get(s, bars(self.days)).iloc[:n + 1]), \
                patch.object(paper.track, "_benchmark_prices", return_value=bars(self.days[:n + 1], 1000.0)):
            return paper.update(f"{self.days[n].date()}T16:20:00+05:30", paper.BOTH)

    def symbols(self, status):
        return [t["symbol"] for t in paper.trades(status, paper.BOTH)]

    def test_buys_only_what_both_choose_in_the_models_order(self):
        stocks = picks(("A.NS", 9, 9e9), ("B.NS", 7, 1e8), ("WEAK.NS", 5, 9e9), ("UNLIKED.NS", 9, 9e9))
        self.run_both(0, stocks, ["WEAK.NS", "B.NS", "A.NS"])
        self.assertEqual(self.symbols("ordered"), ["B.NS", "A.NS"])
        self.run_both(1, stocks, ["WEAK.NS", "B.NS", "A.NS"])
        self.assertEqual((self.symbols("held"), self.symbols("ordered")), (["B.NS", "A.NS"], []))

    def test_does_not_start_until_they_agree(self):
        stocks = picks(("A.NS", 9, 1), ("WEAK.NS", 5, 1))
        self.assertFalse(self.run_both(0, stocks, ["WEAK.NS"]))
        self.assertIsNone(paper.account(paper.BOTH))
        self.assertTrue(self.run_both(1, stocks, ["A.NS"]))

    def test_waits_in_cash_and_still_sells_when_they_stop_agreeing(self):
        price = {"A.NS": bars(self.days, [100.0] * 2 + [75.0] * 78)}
        self.run_both(0, picks(("A.NS", 8, 1)), ["A.NS"], price)
        self.run_both(1, picks(("A.NS", 8, 1)), [], price)
        with self.assertLogs(paper.logger, "WARNING"):
            self.assertTrue(self.run_both(2, picks(("B.NS", 8, 1)), RuntimeError("boom"), price))
        self.assertEqual(paper.trades("sold", paper.BOTH)[0]["exit_price"], 75.0)
        self.assertEqual(self.symbols("ordered"), [])

    def test_the_message_covers_it(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.run_both(0, picks(("B.NS", 8, 1)), ["B.NS"])
        self.assertEqual(paper.message().splitlines()[-2:], [
            "Both-agree portfolio: ₹1,000.00 (0.0%). Bought: none. Sold: none", "Buying next session: B. Holding 0 of 20"])


class TestRisky(PaperCase):
    """Every portfolio but the first skips stocks the app warns about."""

    def stocks(self):
        rows = picks(("DEBT.NS", 9, 9e9), ("PLEDGED.NS", 9, 8e9), ("OK.NS", 8, 1e8), ("UNKNOWN.NS", 7, 1e8), ("WEAK.NS", 3, 1e8))
        return rows.assign(**{"sector": "Industrials", Z_SCORE_COLUMN: [0.53, 5.0, 1.1, None, 5.0], PLEDGE_COLUMN: [0.0, 0.25, 0.24, None, 0.0],
                              PLEDGE_QUARTER_COLUMN: "2026-09-30", PLEDGE_KIND_COLUMN: "pledged"})

    def ordered(self, rules, stocks, liked=()):
        prices = bars(pd.bdate_range(end=self.days[0], periods=250), [100.0 + i / 10 for i in range(250)])  # rising
        with patch.object(paper, "_load_stocks", return_value=stocks), patch.object(paper.trend_model, "favourites", return_value=list(liked)), \
                patch.object(paper.track, "_stock_prices", return_value=prices), \
                patch.object(paper.track, "_benchmark_prices", return_value=bars(self.days[:1], 1000.0)):
            paper.update(f"{self.days[0].date()}T16:20:00+05:30", rules)
        return [t["symbol"] for t in paper.trades("ordered", rules)]

    def test_skips_weak_balance_sheets_high_pledges_and_low_scores(self):
        self.assertEqual(self.ordered(paper.UPTREND, self.stocks()), ["OK.NS", "UNKNOWN.NS"])
        liked = ["WEAK.NS", "DEBT.NS", "PLEDGED.NS", "UNKNOWN.NS", "OK.NS"]
        self.assertEqual(self.ordered(paper.MODEL, self.stocks(), liked), ["UNKNOWN.NS", "OK.NS"])
        self.assertEqual(self.ordered(paper.BOTH, self.stocks(), liked), ["UNKNOWN.NS", "OK.NS"])

    def test_the_first_portfolio_still_buys_them(self):
        self.assertEqual(self.ordered(paper.OPENING, self.stocks()), ["DEBT.NS", "PLEDGED.NS"])

    def test_all_risky_buys_nothing(self):
        stocks = self.stocks().iloc[:2]
        self.assertEqual(self.ordered(paper.UPTREND, stocks), [])
        self.assertEqual(self.ordered(paper.MODEL, stocks, ["DEBT.NS"]), [])

    def test_a_low_z_score_does_not_count_for_a_bank(self):
        stocks = self.stocks().iloc[:1].assign(sector="Financial Services")
        self.assertEqual(self.ordered(paper.UPTREND, stocks), ["DEBT.NS"])


class TestHook(PaperCase):
    def run_kind(self, kind, error=None):
        with patch.object(paper, "update", side_effect=error) as update, patch("src.track.update"):
            with history.recorded_run(kind, "schedule", None):
                pass
        return update

    def test_only_a_full_analysis_trades_in_every_portfolio(self):
        self.assertEqual([c.args[1] for c in self.run_kind("Full analysis").call_args_list], [paper.OPENING, paper.UPTREND, paper.MODEL, paper.BOTH])
        self.assertEqual(self.run_kind("F-Scores").call_count, 0)

    def test_a_problem_never_fails_the_run(self):
        self.assertEqual(self.run_kind("Full analysis", error=RuntimeError("boom")).call_count, 4)  # the others still get their turn


class TestMessage(PaperCase):
    def test_says_what_happened(self):
        self.run_day(0, picks(("A.NS", 8, 1)))
        self.assertIn("Buying next session: A", paper.message())
        rising = bars(self.days[:2], [1000.0, 1002.0])
        self.run_day(1, picks(("B.NS", 8, 1)), nifty=rising)
        self.assertEqual(paper.message().splitlines(), [
            "Paper portfolio, 29 Dec: ₹999.89 (0.0%)", "Nifty 50 since start: +0.2%", "Bought: A. Sold: none",
            "Buying next session: B", "Holding 1 of 20"])

    def test_amounts_are_shown_as_if_it_started_with_1000(self):
        self.assertEqual([paper.shown(v, 1_000_000.0) for v in (1_000_000, 998_787.21, 49_270.32, 1_250_000)],
                         ["₹1,000.00", "₹998.79", "₹49.27", "₹1,250.00"])
        self.assertEqual(paper.shown(110.0, 100.0), "₹1,100.00")  # by its own start, whatever that was

    def test_rupees_use_indian_grouping(self):
        self.assertEqual([paper.rupees(v) for v in (999, 100000, 12345678, -50000)], ["₹999", "₹1,00,000", "₹1,23,45,678", "-₹50,000"])

    def test_worst_fall(self):
        self.assertAlmostEqual(paper.worst_fall([100, 120, 90, 110]), -0.25)
        self.assertEqual(paper.worst_fall([]), 0.0)


if __name__ == "__main__":
    unittest.main()
