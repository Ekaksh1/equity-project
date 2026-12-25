"""Tests for the saved scan settings: cutoffs and windows (no network)."""

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import changes, results, settings
from src.settings import ScanSettings, SettingsError


class SettingsTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "settings.json"
        p = patch.object(settings, "SETTINGS_FILE", self.file)
        p.start()
        self.addCleanup(p.stop)
        env = patch.dict(os.environ)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("F1_MCAP_THRESHOLD", None)
        self.addCleanup(settings.clear_run_values)


class TestDefaultsAndSaving(SettingsTest):
    def test_defaults(self):
        self.assertEqual(settings.current(), ScanSettings(4, 10e9, 20, 50, 5, 10e7))
        self.assertEqual(settings.current().mcap_cutoff, 1000 * 1e7)  # ₹1,000 crore
        self.assertEqual(settings.current().volume_floor, 10e7)  # ₹10 crore a day
        self.assertEqual(set(settings.sources().values()), {"default"})

    def test_saved_values_are_used_and_kept(self):
        saved = settings.save({"f_score_cutoff": 6, "swing_window": 3})
        self.assertEqual((saved.f_score_cutoff, saved.swing_window, saved.fast_window), (6, 3, 20))
        self.assertEqual(settings.current(), saved)
        self.assertEqual(settings.sources()["f_score_cutoff"], "saved")
        self.assertEqual(settings.sources()["fast_window"], "default")
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"f_score_cutoff": 6, "swing_window": 3})

    def test_saving_again_keeps_earlier_values(self):
        settings.save({"f_score_cutoff": 6})
        settings.save({"swing_window": 3})
        self.assertEqual((settings.current().f_score_cutoff, settings.current().swing_window), (6, 3))

    def test_reset(self):
        settings.save({"f_score_cutoff": 6})
        settings.reset()
        self.assertFalse(self.file.exists())
        self.assertEqual(settings.current(), ScanSettings())


class TestRangeChecks(SettingsTest):
    def refused(self, values: dict, message: str):
        with self.assertRaises(SettingsError) as caught:
            settings.save(values)
        self.assertIn(message, str(caught.exception))
        self.assertFalse(self.file.exists(), "nothing is saved when a value is refused")

    def test_limits(self):
        self.refused({"f_score_cutoff": 10}, "F-Score cutoff must be from 0 to 9")
        self.refused({"swing_window": 1}, "Swing window must be from 2 to 20")
        self.refused({"slow_window": 300}, "Slow moving average must be from 10 to 250")
        self.refused({"mcap_cutoff": -1}, "Market-cap cutoff must be 0 or more")
        self.refused({"volume_floor": -1}, "Volume floor must be 0 or more")

    def test_whole_numbers(self):
        self.refused({"fast_window": 12.5}, "Fast moving average must be a whole number")
        self.refused({"f_score_cutoff": "four"}, "F-Score cutoff must be a number")

    def test_fast_must_be_shorter_than_slow(self):
        self.refused({"fast_window": 50}, "The fast moving average must be shorter than the slow one")
        self.refused({"fast_window": 40, "slow_window": 30}, "shorter than the slow one")

    def test_unknown_names_are_refused(self):
        self.refused({"rsi_window": 14}, "Unknown setting: rsi_window")

    def test_a_bad_saved_value_is_ignored_and_reported(self):
        self.file.write_text(json.dumps({"f_score_cutoff": 12, "swing_window": 3}), encoding="utf-8")
        self.assertEqual((settings.current().f_score_cutoff, settings.current().swing_window), (4, 3))
        self.assertTrue(any("F-Score cutoff" in p for p in settings.problems()), settings.problems())

    def test_an_unreadable_file_means_defaults(self):
        self.file.write_text("{not json", encoding="utf-8")
        self.assertEqual(settings.current(), ScanSettings())
        self.assertTrue(any("could not be read" in p for p in settings.problems()), settings.problems())


class TestWhichValueWins(SettingsTest):
    def test_environment_beats_saved(self):
        settings.save({"mcap_cutoff": 1e11})
        os.environ["F1_MCAP_THRESHOLD"] = "2e10"
        self.assertEqual(settings.current().mcap_cutoff, 2e10)
        self.assertEqual(settings.sources()["mcap_cutoff"], "environment")

    def test_a_bad_environment_value_is_ignored(self):
        os.environ["F1_MCAP_THRESHOLD"] = "lots"
        self.assertEqual(settings.current().mcap_cutoff, 10e9)
        self.assertTrue(any("F1_MCAP_THRESHOLD" in p for p in settings.problems()))

    def test_run_values_beat_everything_and_are_not_saved(self):
        settings.save({"f_score_cutoff": 6})
        os.environ["F1_MCAP_THRESHOLD"] = "2e10"
        settings.use_for_this_run({"f_score_cutoff": 7, "mcap_cutoff": 1e9})
        self.assertEqual((settings.current().f_score_cutoff, settings.current().mcap_cutoff), (7, 1e9))
        self.assertEqual(settings.sources()["f_score_cutoff"], "command line")
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8")), {"f_score_cutoff": 6})
        settings.clear_run_values()
        self.assertEqual(settings.current().f_score_cutoff, 6)

    def test_run_values_are_checked_against_the_saved_ones(self):
        settings.save({"slow_window": 30})
        with self.assertRaises(SettingsError):
            settings.use_for_this_run({"fast_window": 40})


class TestSettingsAreUsed(SettingsTest):
    def test_what_changed_uses_the_cutoff(self):
        settings.use_for_this_run({"f_score_cutoff": 6})
        change = changes.ScoreChange("TCS.NS", "TCS", 5, 6, "")
        self.assertEqual(change.crossed, "now 6 or more")

    def test_chart_lines_follow_the_windows(self):
        settings.use_for_this_run({"fast_window": 10, "slow_window": 30})
        hist = pd.DataFrame({"Open": [1.0] * 40, "High": [1.0] * 40, "Low": [1.0] * 40, "Close": [1.0] * 40,
                             "Volume": [1] * 40}, index=pd.date_range("2026-01-01", periods=40))
        options = results.chart_options(hist, pd.DataFrame(columns=["Date", "Swing Type", "Swing Price"]), None, None)
        names = [s.get("name") for s in options["series"]]
        self.assertIn("SMA 10", names)
        self.assertIn("SMA 30", names)
        self.assertNotIn("SMA 20", names)


if __name__ == "__main__":
    unittest.main()


class TestCommandLine(SettingsTest):
    def parse(self, *argv):
        import run
        parser = run.build_parser()
        args = parser.parse_args(list(argv))
        run.apply_setting_options(args, parser)

    def test_options_apply_to_this_run_only(self):
        self.parse("--mode", "cli", "--fscore-cutoff", "6", "--mcap-cutoff-crore", "1000", "--swing-window", "3")
        now = settings.current()
        self.assertEqual((now.f_score_cutoff, now.mcap_cutoff, now.swing_window), (6, 1e10, 3))
        self.assertFalse(self.file.exists())

    def test_volume_floor_in_crore(self):
        self.parse("--mode", "cli", "--volume-floor-crore", "2.5")
        self.assertEqual(settings.current().volume_floor, 2.5e7)

    def test_save_settings_keeps_them(self):
        self.parse("--fast-window", "10", "--slow-window", "30", "--save-settings")
        settings.clear_run_values()
        self.assertEqual((settings.current().fast_window, settings.current().slow_window), (10, 30))

    def test_bad_values_stop_with_the_reason(self):
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.parse("--fscore-cutoff", "12")
        with self.assertRaises(SystemExit), patch("sys.stderr"):
            self.parse("--save-settings")
        self.assertEqual(settings.current(), ScanSettings())

    def test_no_options_change_nothing(self):
        self.parse("--mode", "cli")
        self.assertEqual(settings.sources(), dict.fromkeys(settings.NAMES, "default"))
