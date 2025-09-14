#!/usr/bin/env python3
"""
Legacy UI entry point - DEPRECATED
==================================

This file is deprecated. Please use the unified entry point instead:

    python run.py                # Launch GUI (default)
    python run.py --mode gui     # Launch GUI explicitly
    python run.py --help         # Show all options

This ensures consistent startup behavior and better error handling.
"""

import sys


def main():
    """Show deprecation message and attempt to start GUI."""
    print("⚠️  Direct execution of main_ui.py is deprecated.")
    print("🔄 Please use the unified entry point instead:")
    print("")
    print("   python run.py                # Launch GUI (default)")
    print("   python run.py --mode gui     # Launch GUI explicitly")
    print("   python run.py --help         # Show all options")
    print("")
    print("🚀 Attempting to start simple GUI...")

    try:
        from nicegui import ui

        from src.UI import homepage, theme
        from src.UI.tickers_ui import symbols_page

        symbols_page()

        @ui.page("/")
        def index_page() -> None:
            with theme.frame():
                homepage.home()

        ui.run(title="Project Dashboard (Legacy)")

    except ImportError as e:
        print(f"❌ Import error: {e}")
        print("💡 Install dependencies with: pip install -r requirements.txt")
        sys.exit(1)
    except Exception as e:
        print(f"❌ Error: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main()
