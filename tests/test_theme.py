"""Tests for the shared look and the run lock probe."""

import json
import unittest

from src import pipeline, theme


class ThemeTests(unittest.TestCase):
    def test_colours_match_the_spec(self):
        self.assertEqual(theme.COLOURS["bg"], "#2A2A2C")
        self.assertEqual(theme.COLOURS["side"], "#323235")
        self.assertEqual(theme.COLOURS["accent"], "#E8798B")
        self.assertEqual(theme.COLOURS["up"], "#6CC79A")
        self.assertEqual(theme.COLOURS["down"], "#E8798B")

    def test_fonts_are_in_the_repo(self):
        for name in ("Newsreader.ttf", "Newsreader-Italic.ttf", "PublicSans.ttf", "PublicSans-Italic.ttf"):
            self.assertGreater((theme.FONT_DIR / name).stat().st_size, 50_000, name)

    def test_css_uses_local_fonts_only(self):
        self.assertIn("@font-face", theme.CSS)
        self.assertIn("/fonts/Newsreader.ttf", theme.CSS)
        self.assertIn("/fonts/PublicSans.ttf", theme.CSS)
        self.assertNotIn("googleapis", theme.CSS)

    def test_chart_keeps_data_and_sets_colours(self):
        options = {"series": [{"type": "bar", "data": [1, 2]}], "xAxis": {}, "yAxis": {}}
        styled = theme.chart(options)
        self.assertEqual(styled["series"][0]["data"], [1, 2])
        self.assertEqual(styled["textStyle"]["color"], theme.COLOURS["ink"])
        self.assertEqual(options, {"series": [{"type": "bar", "data": [1, 2]}], "xAxis": {}, "yAxis": {}})
        json.dumps(styled)

    def test_menu_has_the_four_pages(self):
        self.assertEqual([path for path, _ in theme.MENU.values()], ["/", "/stocks", "/performance", "/settings"])


def _contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    hi, lo = sorted([lum(a), lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


class ChartColourTests(unittest.TestCase):
    def test_chart_lines_readable_on_the_dark_background(self):
        from src import backtest_page, results
        lines = [results.PRICE_COLOR, results.SMA20_COLOR, results.SMA50_COLOR, results.EMA20_COLOR,
                 results.INK, results.MUTED, backtest_page.AHEAD, backtest_page.BEHIND]
        for colour in lines:
            self.assertGreaterEqual(_contrast(colour, theme.COLOURS["bg"]), 4.5, colour)

    def test_ahead_and_behind_are_gain_and_loss(self):
        from src import backtest_page
        self.assertEqual((backtest_page.AHEAD, backtest_page.BEHIND), (theme.COLOURS["up"], theme.COLOURS["down"]))


class RunLockProbeTests(unittest.TestCase):
    def test_free_then_held_then_free(self):
        self.assertFalse(pipeline.run_lock_held())
        with pipeline._exclusive_run():
            self.assertTrue(pipeline.run_lock_held())
        self.assertFalse(pipeline.run_lock_held())


if __name__ == "__main__":
    unittest.main()
