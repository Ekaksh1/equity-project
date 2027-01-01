#!/usr/bin/env python3
"""Unified entry point for Equity Analysis Project."""

import argparse
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parent
STEP_NAMES = {0: "Step0", 1: "Step1", 2: "Step2", 3: "Step3", 4: "Step4"}


def validate_project_structure() -> tuple[bool, list[str]]:
    missing = []
    for d in ["src", "src/config.py", "src/models.py", "src/pipeline.py", "src/pages"]:
        if not (PROJECT_ROOT / d).exists():
            missing.append(f"Missing: {d}")
    return len(missing) == 0, missing


# Scan settings: each option sets that setting for this run only, unless --save-settings is given.
SETTING_OPTIONS = {
    "fscore_cutoff": ("f_score_cutoff", 1),
    "mcap_cutoff_crore": ("mcap_cutoff", 1e7),  # crore to rupees
    "fast_window": ("fast_window", 1),
    "slow_window": ("slow_window", 1),
    "swing_window": ("swing_window", 1),
    "volume_floor_crore": ("volume_floor", 1e7),  # crore to rupees
}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="run.py", description="Equity Analysis Application")
    parser.add_argument(
        "--mode", choices=["gui", "cli", "test", "scheduled", "check-data", "backtest", "phone-test", "whatsapp-test", "cloud-copy", "cloud-restore"],
        default="gui",
        help="Application mode; 'scheduled' runs a full analysis only if one is due after the NSE close; "
             "'check-data' checks that Yahoo still sends the data the app reads; "
             "'phone-test' makes your ntfy channel, or sends a test message to your phone once it exists; "
             "'whatsapp-test' makes the WhatsApp settings file, or sends a test message once it is filled in; "
             "'cloud-copy' makes the Supabase settings file, or copies the database there once it is filled in; "
             "'cloud-restore' brings the database back from Supabase",
    )
    parser.add_argument("--replace", action="store_true",
                        help="With cloud-restore: use the cloud copy even if this PC has runs it does not")
    parser.add_argument("--install-schedule", action="store_true", help="Turn on the daily automatic run (Windows Task Scheduler)")
    parser.add_argument("--remove-schedule", action="store_true", help="Turn off the daily automatic run")
    parser.add_argument("--step", type=int, choices=list(STEP_NAMES.keys()), help="Run specific pipeline step (0-5; 4 reads promoter pledges and 5 bank results from NSE)")
    parser.add_argument("--csv-file", type=str, help="Path to CSV file with stock symbols")
    parser.add_argument(
        "--list", choices=["nifty50", "niftynext50", "nifty100", "nifty200", "nifty500", "niftymidcap150", "niftysmallcap250"],
        help="Use a Nifty index list instead of a CSV file (downloaded from niftyindices.com)",
    )
    parser.add_argument("--period", choices=["development", "holdout"], default="development",
                        help="Backtest period: development (2016-2022) or holdout (2023 on, kept aside; use once)")
    parser.add_argument("--hold", type=int, default=20, help="Backtest: sessions to hold each trade (default: 20)")
    parser.add_argument("--port", type=int, default=8081, help="GUI port (default: 8081)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="GUI host")
    parser.add_argument("--no-browser", action="store_true", help="Don't open browser")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    parser.add_argument("--version", action="version", version="Equity Analysis v2.0")
    scan = parser.add_argument_group(
        "scan settings", "Each applies to this run only; add --save-settings to keep them for every run.")
    scan.add_argument("--fscore-cutoff", type=float, metavar="N", help="F-Score the breakout scan needs, 0-9 (default 4)")
    scan.add_argument("--mcap-cutoff-crore", type=float, metavar="CR",
                      help="Market cap a stock needs to be scored, in crore rupees (default 1000)")
    scan.add_argument("--fast-window", type=float, metavar="DAYS", help="Fast moving average, 5-100 days (default 20)")
    scan.add_argument("--slow-window", type=float, metavar="DAYS", help="Slow moving average, 10-250 days (default 50)")
    scan.add_argument("--swing-window", type=float, metavar="DAYS", help="Days each side of a swing, 2-20 (default 5)")
    scan.add_argument("--volume-floor-crore", type=float, metavar="CR",
                      help="Average daily traded value below which a stock is thin, in crore (default 10; 0 turns it off)")
    scan.add_argument("--save-settings", action="store_true", help="Save the scan settings given for every later run")
    return parser


def setting_values(args: argparse.Namespace) -> dict:
    """The scan settings given on the command line, by their saved names."""
    return {name: getattr(args, option) * scale for option, (name, scale) in SETTING_OPTIONS.items()
            if getattr(args, option, None) is not None}


def apply_setting_options(args: argparse.Namespace, parser: argparse.ArgumentParser) -> None:
    """Use the scan settings given for this run, or save them with --save-settings."""
    from src import settings

    values = setting_values(args)
    if args.save_settings and not values:
        parser.error("--save-settings needs at least one scan setting, such as --fscore-cutoff 5")
    if not values:
        return
    try:
        if args.save_settings:
            settings.save(values)
            logger.info(f"Saved scan settings: {settings.current()}")
        else:
            settings.use_for_this_run(values)
            logger.info(f"Scan settings for this run: {settings.current()}")
    except settings.SettingsError as e:
        parser.error(str(e))


def run_cloud(mode: str, replace: bool) -> int:
    from src import cloud, pipeline

    cloud.make_settings_file()
    if not cloud.is_set_up():
        print(f"Put your Supabase connection link in {cloud.SETTINGS_FILE}, then run this again.")
        return 1
    try:
        if mode == "cloud-copy":
            cloud.copy_now()
            print("Copied. Your results are now in Supabase too.")
        elif pipeline.run_lock_held():
            print("An analysis is running. Try again when it has finished.")
            return 1
        else:
            rows = cloud.restore(replace=replace)
            print(f"Brought back {rows.get('runs', 0)} runs and {sum(rows.values()):,} rows in all.")
    except cloud.CloudError as e:
        print(e)
        return 1
    return 0


def main():
    parser = build_parser()
    args = parser.parse_args()

    if sys.stdout is None or sys.stderr is None:
        # pythonw (used by the scheduled task) has no console; progress bars need somewhere to write.
        import os
        sys.stdout = sys.stdout or open(os.devnull, "w")
        sys.stderr = sys.stderr or open(os.devnull, "w")

    if args.mode == "test":
        # Loads tests/__init__.py before the config, so tests use a throwaway data folder.
        import tests  # noqa: F401

    from src.config import setup_logging

    setup_logging(logging.DEBUG if args.debug else logging.INFO)

    ok, missing = validate_project_structure()
    if not ok:
        for m in missing:
            logger.error(m)
        sys.exit(1)

    apply_setting_options(args, parser)

    if args.install_schedule or args.remove_schedule:
        from src import autorun
        if args.install_schedule:
            autorun.install()
            logger.info(f"The analysis now runs {autorun.run_time_text()}.")
        else:
            autorun.remove()
        return

    if args.mode == "backtest":
        from src import backtest
        report = backtest.run(args.period, backtest.Settings(hold=args.hold), list_key=args.list)
        print(backtest.report_text(report))
        return

    if args.mode == "check-data":
        from src import data_check
        result = data_check.run_check()
        logger.info(data_check.summary(result))
        for stock, problems in result["problems"].items():
            logger.warning(f"{stock}: {'; '.join(problems)}")
        sys.exit(1 if result["problems"] else 0)

    if args.mode == "scheduled":
        from src import autorun
        sys.exit(autorun.run_if_due())

    if args.mode == "phone-test":
        from src import ntfy
        if not ntfy.is_set_up():
            ntfy.make_settings_file()
            print(f"Your channel name is in {ntfy.SETTINGS_FILE}. Add it in the ntfy app, then run this again.")
            sys.exit(0 if ntfy.is_set_up() else 1)
        sent = ntfy.send("Test message. Daily summaries will arrive here.")
        print("ntfy accepted it. Check your phone." if sent else "Not sent. The line above says why.")
        sys.exit(0 if sent else 1)

    if args.mode == "whatsapp-test":
        from src import whatsapp
        whatsapp.make_settings_file()
        if not whatsapp.is_set_up():
            print(f"Put your phone number (with +91) and CallMeBot key in {whatsapp.SETTINGS_FILE}, then run this again.")
            sys.exit(1)
        sent = whatsapp.send("Equity project: test message. Daily summaries will arrive here.")
        print("CallMeBot accepted it. Check WhatsApp in a minute." if sent else "Not sent. The line above says why.")
        sys.exit(0 if sent else 1)

    if args.mode in ("cloud-copy", "cloud-restore"):
        sys.exit(run_cloud(args.mode, args.replace))

    if args.mode == "gui":
        from app import run_app
        run_app(host=args.host, port=args.port, show=not args.no_browser)

    elif args.mode == "cli":
        from src.pipeline import run_full_pipeline, run_step
        csv_path = Path(args.csv_file) if args.csv_file else None
        if args.list:
            if csv_path:
                parser.error("use either --list or --csv-file, not both")
            from src import stock_lists
            info, warning = stock_lists.use(args.list)
            if warning:
                logger.warning(warning)
            logger.info(f"Using {info.summary}")
            csv_path = info.path
        if args.step is not None:
            result = run_step(args.step, csv_path)
            logger.info(f"Step {args.step} complete: {result} records")
        else:
            result = run_full_pipeline(csv_path)
            logger.info(f"Pipeline complete: {result}")

    elif args.mode == "test":
        import unittest
        loader = unittest.TestLoader()
        suite = loader.discover(str(PROJECT_ROOT / "tests"), top_level_dir=str(PROJECT_ROOT))
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logging.info("Application stopped by user")
        sys.exit(0)
