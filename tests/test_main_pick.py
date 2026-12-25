import unittest

import pandas as pd

from src import views
from src.config import F_SCORE_COLUMN


def frame():
    return pd.DataFrame({
        "symbol": ["A.NS", "B.NS", "C.NS", "D.NS", "E.NS", "F.NS", "G.NS"],
        "name": ["Alpha", "Beta", "Gamma", "Delta", "Echo", "Fox", "Golf"],
        F_SCORE_COLUMN: [8, 9, 7, 6, 8, None, 9],
        "value": [True, False, True, True, False, True, True],
        "near_high": [False, True, True, True, False, True, False],
        "below_52w_high": [0.3, 0.05, 0.02, 0.01, 0.4, 0.01, 0.5],
        "thin": [False, False, False, False, False, False, True],
        "breakout": [False] * 7,
        "current_price": [100.0, 200.0, 300.0, 400.0, 500.0, 600.0, 700.0],
        "previous_close": [None] * 7,
    })


class MainPickTests(unittest.TestCase):
    def test_strong_and_cheap_or_near_high(self):
        # D is cheap and near but only 6; E is strong but neither; F has no score; G is thin.
        self.assertEqual(frame()[views.main_pick(frame())]["symbol"].tolist(), ["A.NS", "B.NS", "C.NS"])

    def test_old_results_without_flags_pick_nothing(self):
        df = frame().drop(columns=["value", "near_high", "thin"])
        self.assertFalse(views.main_pick(df).any())

    def test_chip(self):
        self.assertEqual(views.chip_filter(frame(), "pick", set())["symbol"].tolist(), ["A.NS", "B.NS", "C.NS"])
        self.assertEqual(views.chip_counts(frame(), set())["pick"], 3)
        self.assertEqual(views.CHIPS[1], "pick")
        self.assertEqual(views.CHIP_LABELS["pick"], "Main pick")

    def test_rows_highest_score_first_then_closest_to_high(self):
        rows = views.main_pick_rows(frame())
        self.assertEqual([r["symbol"] for r in rows], ["B.NS", "A.NS", "C.NS"])
        self.assertEqual(rows[0]["why"], "Near 52-week high")
        self.assertEqual(rows[1]["why"], "Cheap by P/B")
        self.assertEqual(rows[2]["why"], "Cheap by P/B and near 52-week high")
        self.assertEqual(len(views.main_pick_rows(frame(), limit=2)), 2)

    def test_rows_empty_frame(self):
        self.assertEqual(views.main_pick_rows(pd.DataFrame()), [])

    def test_reason_for_one_stock(self):
        df = frame().set_index("symbol")
        self.assertEqual(views.pick_reason(df.loc["A.NS"]), "F-Score 8, cheap by P/B")
        self.assertEqual(views.pick_reason(df.loc["C.NS"]), "F-Score 7, cheap by P/B and near 52-week high")
        self.assertEqual(views.pick_reason(df.loc["D.NS"]), "")
        self.assertEqual(views.pick_reason(df.loc["G.NS"]), "")


class WeakWarningTests(unittest.TestCase):
    def test_weak_only_below_four(self):
        self.assertTrue(views.is_weak(3))
        self.assertTrue(views.is_weak(0))
        self.assertFalse(views.is_weak(4))
        self.assertFalse(views.is_weak(None))
        self.assertIn("lagged", views.WEAK_WARNING)

    def test_watch_rows_mark_weak(self):
        df = frame()
        df.loc[df["symbol"] == "E.NS", F_SCORE_COLUMN] = 2
        rows = views.watch_rows(pd.DataFrame({"symbol": ["E.NS", "A.NS", "Z.NS"], "note": [None] * 3}), df)
        self.assertEqual([r["weak"] for r in rows], [True, False, False])


if __name__ == "__main__":
    unittest.main()
