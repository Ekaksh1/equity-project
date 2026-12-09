#!/usr/bin/env python3
"""Unified entry point for Equity Analysis Project."""

import argparse
import logging
import sys
from pathlib import Path

logger = logging.getLogger(__name__)

STEP_NAMES = {0: "Step0", 1: "Step1", 2: "Step2", 3: "Step3"}


def validate_project_structure() -> tuple[bool, list[str]]:
    missing = []
    for d in ["src", "src/config.py", "src/models.py", "src/pipeline.py", "src/ui.py"]:
        if not Path(d).exists():
            missing.append(f"Missing: {d}")
    return len(missing) == 0, missing


def main():
    parser = argparse.ArgumentParser(prog="run.py", description="Equity Analysis Application")
    parser.add_argument("--mode", choices=["gui", "cli", "test"], default="gui", help="Application mode")
    parser.add_argument("--step", type=int, choices=list(STEP_NAMES.keys()), help="Run specific pipeline step (0-3)")
    parser.add_argument("--csv-file", type=str, help="Path to CSV file with stock symbols")
    parser.add_argument("--port", type=int, default=8081, help="GUI port (default: 8081)")
    parser.add_argument("--host", type=str, default="127.0.0.1", help="GUI host")
    parser.add_argument("--no-browser", action="store_true", help="Don't open browser")
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")
    parser.add_argument("--version", action="version", version="Equity Analysis v2.0")
    args = parser.parse_args()

    from src.config import LOGS_DIR

    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=logging.DEBUG if args.debug else logging.INFO,
        format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
        handlers=[
            logging.StreamHandler(),
            logging.FileHandler(LOGS_DIR / "equity_analysis.log", encoding="utf-8"),
        ],
    )

    ok, missing = validate_project_structure()
    if not ok:
        for m in missing:
            logger.error(m)
        sys.exit(1)

    if args.mode == "gui":
        from app import run_app
        run_app(host=args.host, port=args.port, show=not args.no_browser)

    elif args.mode == "cli":
        from src.pipeline import run_full_pipeline, run_step
        if args.step is not None:
            csv_path = Path(args.csv_file) if args.csv_file else None
            result = run_step(args.step, csv_path)
            logger.info(f"Step {args.step} complete: {result} records")
        else:
            csv_path = Path(args.csv_file) if args.csv_file else None
            result = run_full_pipeline(csv_path)
            logger.info(f"Pipeline complete: {result}")

    elif args.mode == "test":
        import unittest
        loader = unittest.TestLoader()
        suite = loader.discover("tests")
        runner = unittest.TextTestRunner(verbosity=2)
        result = runner.run(suite)
        sys.exit(0 if result.wasSuccessful() else 1)


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        logging.info("Application stopped by user")
        sys.exit(0)