#!/usr/bin/env python3
"""
Unified Entry Point for Equity Analysis Project
===============================================

This is the single entry point for the entire equity analysis application.
It supports both GUI and CLI modes with comprehensive argument parsing.

Usage:
    python run.py                          # Launch GUI application (default)
    python run.py --mode gui               # Launch GUI application explicitly
    python run.py --mode cli               # Run CLI pipeline (full analysis)
    python run.py --mode cli --step 0      # Run specific pipeline step
    python run.py --help                   # Show help information

Features:
- Unified entry point for all application functionality
- GUI mode: Web-based dashboard with NiceGUI
- CLI mode: Luigi pipeline for batch processing
- Flexible step execution
- Comprehensive error handling and logging
"""

import argparse
import logging
import sys
from pathlib import Path

# Use centralized logging configuration
from src.core.logging_config import get_logger

logger = get_logger(__name__)


def setup_argument_parser() -> argparse.ArgumentParser:
    """Setup comprehensive command-line argument parsing."""
    parser = argparse.ArgumentParser(
        prog="run.py",
        description="Unified Equity Analysis Application",
        epilog="""
Examples:
  python run.py                     # Launch GUI (default)
  python run.py --mode gui          # Launch GUI explicitly
  python run.py --mode cli          # Run full CLI pipeline
  python run.py --mode cli --step 0 # Run step 0 (data gathering)
  python run.py --mode cli --step 1 # Run step 1 (F1 score calculation)
  python run.py --mode cli --step 2 # Run step 2 (breakout scanning)
  python run.py --mode cli --step 3 # Run step 3 (swing analysis)
        """,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )

    # Mode selection
    parser.add_argument(
        "--mode",
        choices=["gui", "cli"],
        default="gui",
        help="Application mode: gui for web interface, cli for command-line pipeline (default: gui)",
    )

    # CLI-specific options
    parser.add_argument(
        "--step",
        type=int,
        choices=[0, 1, 2, 3],
        help="Run specific pipeline step (CLI mode only): 0=data gathering, 1=F1 scores, 2=breakouts, 3=swings",
    )

    parser.add_argument(
        "--csv-file",
        type=str,
        help="Path to CSV file containing stock symbols (required for step 0)",
    )

    # GUI-specific options
    parser.add_argument(
        "--port", type=int, default=8080, help="Port for GUI web server (default: 8080)"
    )

    parser.add_argument(
        "--host", type=str, default="127.0.0.1", help="Host for GUI web server (default: 127.0.0.1)"
    )

    parser.add_argument(
        "--no-browser", action="store_true", help="Don't automatically open browser for GUI mode"
    )

    # General options
    parser.add_argument("--debug", action="store_true", help="Enable debug logging")

    parser.add_argument("--version", action="version", version="Equity Analysis v1.0.0")

    return parser


def check_dependencies() -> tuple[bool, list[str]]:
    """Check if required dependencies are available."""
    missing_deps = []

    # Check core dependencies
    try:
        import pathlib

        import pandas
    except ImportError as e:
        missing_deps.append(f"Core: {e}")

    # Check GUI dependencies
    try:
        import nicegui
    except ImportError:
        missing_deps.append("nicegui (required for GUI mode)")

    # Check CLI dependencies
    try:
        import luigi
        import psutil
        import tqdm
        import yfinance
    except ImportError as e:
        missing_deps.append(f"CLI pipeline: {e}")

    return len(missing_deps) == 0, missing_deps


def run_gui_mode(args: argparse.Namespace) -> None:
    """Launch the GUI application."""
    try:
        print("🚀 Starting Equity Analysis Dashboard...")
        print("📊 Backend: Luigi Pipeline for financial analysis")
        print("🖥️  Frontend: NiceGUI web interface")
        print(f"🌐 Opening at: http://{args.host}:{args.port}")
        print("-" * 50)

        # Import GUI components
        from app import EquityAnalysisApp

        # Create and run the application
        app = EquityAnalysisApp()
        app.run(
            host=args.host,
            port=args.port,
            show=not args.no_browser,
            title="Equity Analysis Dashboard",
            favicon="📊",
        )

    except ImportError as e:
        logger.error(f"GUI dependencies not available: {e}")
        print("\n❌ GUI mode requires additional dependencies.")
        print("📦 Install with: pip install nicegui")
        sys.exit(1)
    except Exception as e:
        logger.error(f"GUI mode failed: {e}")
        sys.exit(1)


def run_cli_mode(args: argparse.Namespace) -> None:
    """Run the CLI pipeline."""
    try:
        # Import CLI components
        import luigi

        from src.analysis.main import Step0, Step1, Step2, Step3
        from src.core.global_constants import get_current_csv_file

        print("⚙️ Starting CLI Pipeline Mode...")

        # Determine which step to run
        if args.step is not None:
            step_name = f"Step{args.step}"
            print(f"🎯 Running specific step: {step_name}")

            # For Step0, we need a CSV file
            if args.step == 0:
                csv_file = None
                if args.csv_file:
                    csv_file = Path(args.csv_file)
                    if not csv_file.exists():
                        print(f"❌ CSV file not found: {csv_file}")
                        sys.exit(1)
                else:
                    # Try to get from global constants
                    csv_file = get_current_csv_file()
                    if not csv_file:
                        print("❌ No CSV file specified and no uploaded file found.")
                        print("💡 Use --csv-file argument or upload via GUI first.")
                        sys.exit(1)

                print(f"📁 Using CSV file: {csv_file}")
                luigi_args = [step_name, f"--Step0-csv-file-path={csv_file}", "--local-scheduler"]
            else:
                luigi_args = [step_name, "--local-scheduler"]
        else:
            # Run full pipeline (all steps)
            print("🚀 Running full pipeline (all steps)...")
            luigi_args = ["Step3", "--local-scheduler"]  # Step3 depends on all previous steps

        # Configure Luigi logging
        if args.debug:
            luigi_args.extend(["--log-level", "DEBUG"])
        else:
            luigi_args.extend(["--log-level", "INFO"])

        # Run Luigi pipeline
        print(f"🔄 Executing Luigi with args: {luigi_args}")
        success = luigi.run(luigi_args)

        if success:
            print("✅ Pipeline completed successfully!")
            print("📊 Results saved to process_data.xlsx")
        else:
            print("❌ Pipeline failed. Check logs for details.")
            sys.exit(1)

    except ImportError as e:
        logger.error(f"CLI dependencies not available: {e}")
        print("\n❌ CLI mode requires additional dependencies.")
        print("📦 Install with: pip install luigi yfinance psutil tqdm")
        sys.exit(1)
    except Exception as e:
        logger.error(f"CLI mode failed: {e}")
        print(f"❌ CLI execution failed: {e}")
        sys.exit(1)


def main() -> None:
    """Main application entry point."""
    try:
        # Parse command-line arguments
        parser = setup_argument_parser()
        args = parser.parse_args()

        # Setup logging level
        if args.debug:
            logging.getLogger().setLevel(logging.DEBUG)
            logger.debug("Debug logging enabled")

        # Display startup banner
        print("=" * 60)
        print("🏦 EQUITY ANALYSIS APPLICATION")
        print("=" * 60)
        print(f"📍 Working directory: {Path.cwd()}")
        print(f"🐍 Python version: {sys.version.split()[0]}")
        print(f"🎯 Mode: {args.mode.upper()}")

        # Check dependencies
        deps_ok, missing_deps = check_dependencies()
        if not deps_ok:
            print("\n⚠️  DEPENDENCY WARNING:")
            for dep in missing_deps:
                print(f"   - Missing: {dep}")
            print("\n📦 Install missing dependencies with:")
            print("   pip install -r requirements.txt")

            # Continue anyway - specific mode will handle its own deps

        print("-" * 60)

        # Route to appropriate mode
        if args.mode == "gui":
            run_gui_mode(args)
        elif args.mode == "cli":
            run_cli_mode(args)
        else:
            logger.error(f"Unknown mode: {args.mode}")
            parser.print_help()
            sys.exit(1)

    except KeyboardInterrupt:
        print("\n👋 Application stopped by user")
        sys.exit(0)
    except SystemExit:
        # Re-raise SystemExit to preserve exit codes
        raise
    except Exception as e:
        logger.error(f"Unexpected error in main: {e}", exc_info=True)
        print(f"\n❌ Fatal error: {e}")
        print("🐛 Check logs for detailed traceback")
        sys.exit(1)


if __name__ == "__main__":
    main()
