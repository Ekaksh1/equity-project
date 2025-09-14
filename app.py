#!/usr/bin/env python3
"""
Unified Equity Analysis Application
Combines Luigi pipeline backend with NiceGUI frontend
"""

import logging
import sys
from datetime import datetime
from pathlib import Path

import pandas as pd
from nicegui import ui

from src.core.global_constants import FILE_DIR, PROCESS_DATA_FILE_PATH, get_current_csv_file

# Import frontend components
from src.UI import homepage, theme
from src.UI.tickers_ui import symbols_page

# Import backend components (with fallbacks)
try:
    BACKEND_AVAILABLE = True
except ImportError as e:
    print(f"⚠️  Backend dependencies not available: {e}")
    BACKEND_AVAILABLE = False
    Step0 = Step1 = Step2 = Step3 = luigi = None

# Import centralized logging
try:
    from src.core.logging_config import get_ui_logger

    logger = get_ui_logger()
except ImportError:
    # Fallback to basic logging if centralized config not available
    logging.basicConfig(level=logging.INFO)
    logger = logging.getLogger(__name__)


class EquityAnalysisApp:
    """Unified Equity Analysis Application"""

    def __init__(self):
        self.luigi_worker = None
        self.setup_ui()

    def setup_ui(self):
        """Setup the NiceGUI frontend"""

        # Setup theme
        theme.setup_theme()

        # Register pages
        self.register_pages()

        # Add navigation menu
        self.setup_navigation()

    def register_pages(self):
        """Register all UI pages"""

        @ui.page("/")
        def index_page():
            """Homepage with dashboard and analysis controls"""
            with theme.frame():
                homepage.home()

        @ui.page("/results")
        def results_page():
            """Results and data visualization page"""
            with theme.frame():
                self.create_results_page()

        @ui.page("/pipeline")
        def pipeline_page():
            """Pipeline management and monitoring page"""
            with theme.frame():
                self.create_pipeline_page()

        # Register the symbols page (from tickers_ui.py)
        symbols_page()

    def setup_navigation(self):
        """Setup global navigation"""

        @ui.page("/nav")
        def nav_test():
            """Test navigation functionality"""
            with ui.column():
                ui.label("Navigation Test")
                ui.button("Home", on_click=lambda: ui.navigate.to("/"))
                ui.button("Results", on_click=lambda: ui.navigate.to("/results"))
                ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline"))
                ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols"))

    def create_results_page(self):
        """Create the results and data visualization page"""
        ui.label("📊 Analysis Results").classes("text-3xl font-bold mb-6")

        # Back button
        ui.button("← Back to Home", on_click=lambda: ui.navigate.to("/")).classes(
            "mb-4 bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded"
        )

        if Path(PROCESS_DATA_FILE_PATH).exists():
            try:
                df = pd.read_excel(PROCESS_DATA_FILE_PATH)

                # Summary statistics
                with ui.card().classes("p-6 mb-6"):
                    ui.label("📈 Portfolio Summary").classes("text-xl font-bold mb-4")

                    with ui.grid(columns=4).classes("gap-4"):
                        # Total stocks
                        with ui.card().classes("p-4 bg-blue-50"):
                            ui.label("Total Stocks").classes("text-blue-600 font-medium")
                            ui.label(str(len(df))).classes("text-2xl font-bold")

                        # High F-Score stocks
                        if "Piotroski F1 Score" in df.columns:
                            high_score = len(df[df["Piotroski F1 Score"] >= 30])
                            with ui.card().classes("p-4 bg-green-50"):
                                ui.label("High F-Score (≥30)").classes("text-green-600 font-medium")
                                ui.label(str(high_score)).classes("text-2xl font-bold")

                        # Sectors
                        if "sector" in df.columns:
                            sectors = df["sector"].nunique()
                            with ui.card().classes("p-4 bg-purple-50"):
                                ui.label("Sectors").classes("text-purple-600 font-medium")
                                ui.label(str(sectors)).classes("text-2xl font-bold")

                        # Market cap
                        if "market_capitalization" in df.columns:
                            total_mcap = df["market_capitalization"].sum() / 1e12
                            with ui.card().classes("p-4 bg-orange-50"):
                                ui.label("Total Market Cap").classes("text-orange-600 font-medium")
                                ui.label(f"₹{total_mcap:.1f}T").classes("text-2xl font-bold")

                # Data table
                with ui.card().classes("p-6"):
                    ui.label("📋 Stock Data").classes("text-xl font-bold mb-4")

                    # Select key columns for display
                    display_cols = ["symbol", "name"]
                    if "sector" in df.columns:
                        display_cols.append("sector")
                    if "market_capitalization" in df.columns:
                        display_cols.append("market_capitalization")
                    if "Piotroski F1 Score" in df.columns:
                        display_cols.append("Piotroski F1 Score")

                    # Filter and format data
                    display_df = df[display_cols].head(50)  # Show first 50

                    # Format market cap
                    if "market_capitalization" in display_df.columns:
                        display_df = display_df.copy()
                        display_df["market_capitalization"] = display_df[
                            "market_capitalization"
                        ].apply(lambda x: f"₹{x / 1e9:.1f}B" if pd.notnull(x) and x > 0 else "N/A")

                    # Create table
                    table = ui.table.from_pandas(display_df).classes("w-full")
                    table.props("flat bordered dense")

                    if len(df) > 50:
                        ui.label(f"Showing 50 of {len(df)} stocks").classes(
                            "text-sm text-gray-500 mt-2"
                        )

                # Download options
                with ui.card().classes("p-6 mt-6"):
                    ui.label("📥 Export Data").classes("text-xl font-bold mb-4")
                    with ui.row().classes("gap-4"):
                        ui.button(
                            "Download CSV", on_click=lambda: self.download_data(df), icon="download"
                        ).classes("bg-green-600 hover:bg-green-700 text-white")
                        ui.button(
                            "Download Excel",
                            on_click=lambda: self.download_excel(df),
                            icon="download",
                        ).classes("bg-blue-600 hover:bg-blue-700 text-white")

            except Exception as e:
                ui.label(f"❌ Error loading data: {e}").classes("text-red-600 text-lg")
                ui.label("The data file may be corrupted or in an unexpected format.").classes(
                    "text-gray-600"
                )
        else:
            # No data available
            with ui.card().classes("p-12 text-center border-2 border-dashed border-gray-300"):
                ui.icon("table_chart", size="4rem").classes("text-gray-400 mb-4")
                ui.label("No Analysis Results Available").classes(
                    "text-2xl font-bold text-gray-600 mb-2"
                )
                ui.label(
                    "Upload stock symbols and run the analysis pipeline to generate results"
                ).classes("text-gray-500 mb-6")

                with ui.row().classes("gap-4 justify-center"):
                    ui.button(
                        "Upload Symbols", on_click=lambda: ui.navigate.to("/symbols"), icon="upload"
                    ).classes("bg-blue-600 hover:bg-blue-700 text-white px-6 py-3")
                    ui.button(
                        "Go to Homepage", on_click=lambda: ui.navigate.to("/"), icon="home"
                    ).classes("bg-gray-600 hover:bg-gray-700 text-white px-6 py-3")

    def create_pipeline_page(self):
        """Create the pipeline management page"""
        ui.label("⚙️ Pipeline Management").classes("text-3xl font-bold mb-6")

        # Back button
        ui.button("← Back to Home", on_click=lambda: ui.navigate.to("/")).classes(
            "mb-4 bg-gray-600 hover:bg-gray-700 text-white px-4 py-2 rounded"
        )

        # Pipeline controls
        with ui.card().classes("p-6 mb-6"):
            ui.label("🚀 Pipeline Controls").classes("text-xl font-bold mb-4")

            with ui.row().classes("gap-4"):
                ui.button(
                    "Run Full Pipeline", on_click=self.run_full_pipeline, icon="play_arrow"
                ).classes("bg-blue-600 hover:bg-blue-700 text-white px-6 py-3")

                ui.button(
                    "Run Step 1 Only", on_click=lambda: self.run_single_step(1), icon="looks_one"
                ).classes("bg-green-600 hover:bg-green-700 text-white px-6 py-3")

                ui.button(
                    "Run Step 2 Only", on_click=lambda: self.run_single_step(2), icon="looks_two"
                ).classes("bg-orange-600 hover:bg-orange-700 text-white px-6 py-3")

                ui.button(
                    "Run Step 3 Only", on_click=lambda: self.run_single_step(3), icon="looks_3"
                ).classes("bg-purple-600 hover:bg-purple-700 text-white px-6 py-3")

        # Pipeline status
        with ui.card().classes("p-6"):
            ui.label("📊 Pipeline Status").classes("text-xl font-bold mb-4")

            # Check Luigi log for status
            log_path = Path("luigi.log")
            if log_path.exists():
                try:
                    with open(log_path, encoding="utf-8") as f:
                        lines = f.readlines()
                        recent_lines = lines[-20:] if len(lines) > 20 else lines

                    with ui.expansion("View Recent Logs (Last 20 lines)", icon="history").classes(
                        "w-full"
                    ):
                        for line in recent_lines:
                            ui.label(line.strip()).classes("text-xs font-mono text-gray-600 mb-1")

                except Exception as e:
                    ui.label(f"Error reading log file: {e}").classes("text-red-600")
            else:
                ui.label("No log file found. Run the pipeline to generate logs.").classes(
                    "text-gray-500"
                )

    def download_data(self, df):
        """Download data as CSV"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"equity_analysis_{timestamp}.csv"
            csv_content = df.to_csv(index=False)
            ui.download(csv_content.encode("utf-8"), filename)
            ui.notify(f"Downloaded: {filename}", color="positive")
        except Exception as e:
            ui.notify(f"Download error: {e}", color="negative")

    def download_excel(self, df):
        """Download data as Excel (convert to CSV for simplicity)"""
        try:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"equity_analysis_{timestamp}.xlsx.csv"
            csv_content = df.to_csv(index=False)
            ui.download(csv_content.encode("utf-8"), filename)
            ui.notify(f"Downloaded: {filename} (CSV format)", color="positive")
        except Exception as e:
            ui.notify(f"Download error: {e}", color="negative")

    def run_full_pipeline(self):
        """Run the complete Luigi pipeline"""
        if not BACKEND_AVAILABLE:
            ui.notify(
                "❌ Backend not available. Install dependencies: pip install luigi",
                color="negative",
            )
            return

        # Import here to avoid circular imports
        from pipeline_runner import run_full_pipeline

        current_csv = get_current_csv_file()
        if current_csv:
            ui.notify(f"Processing: {current_csv.name}", color="info")

        # Use centralized pipeline runner
        run_full_pipeline(
            csv_path=current_csv,
            on_success=lambda msg: ui.notify(f"✅ {msg}", color="positive"),
            on_error=lambda msg: ui.notify(f"❌ {msg}", color="negative"),
            on_progress=lambda msg: ui.notify(f"🔄 {msg}", color="info"),
        )

    def run_single_step(self, step_num):
        """Run a single pipeline step"""
        if not BACKEND_AVAILABLE:
            ui.notify(
                "❌ Backend not available. Install dependencies: pip install luigi",
                color="negative",
            )
            return

        # Import here to avoid circular imports
        from pipeline_runner import run_single_step

        # Convert UI step numbering (1-3) to internal step numbering (0-2)
        internal_step = step_num - 1

        # Use centralized pipeline runner
        run_single_step(
            step=internal_step,
            csv_path=get_current_csv_file() if internal_step == 0 else None,
            on_success=lambda msg: ui.notify(f"✅ {msg}", color="positive"),
            on_error=lambda msg: ui.notify(f"❌ {msg}", color="negative"),
            on_progress=lambda msg: ui.notify(f"🔄 {msg}", color="info"),
        )

    def run(self, **kwargs):
        """Run the application"""
        # Ensure directories exist
        FILE_DIR.mkdir(parents=True, exist_ok=True)
        Path(PROCESS_DATA_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)

        # Set default UI configuration
        default_kwargs = {
            "title": "Equity Analysis Dashboard",
            "port": 8080,
            "host": "127.0.0.1",
            "favicon": "📊",
            "dark": False,
            "show": True,
            "reload": False,  # Disable auto-reload to prevent continuous restart loop
        }
        default_kwargs.update(kwargs)

        # Run the NiceGUI app
        ui.run(**default_kwargs)


def main():
    """Legacy main function - use run.py instead"""
    print("⚠️  Direct execution of app.py is deprecated.")
    print("🔄 Please use the unified entry point instead:")
    print("")
    print("   python run.py                # Launch GUI (default)")
    print("   python run.py --mode gui     # Launch GUI explicitly")
    print("   python run.py --help         # Show all options")
    print("")
    print("🚀 Attempting to start GUI application...")

    try:
        print("🚀 Starting Equity Analysis Dashboard...")
        print("📊 Backend: Luigi Pipeline for financial analysis")
        print("🖥️  Frontend: NiceGUI web interface")
        print("🌐 Opening at: http://127.0.0.1:8080")
        print("-" * 50)

        app = EquityAnalysisApp()
        app.run()

    except ImportError as e:
        print(f"❌ Import Error: {e}")
        print("\n📋 Required packages are listed in requirements.txt")
        print("\n💡 Install all dependencies with:")
        print("   pip install -r requirements.txt")
        print("\n📦 Key packages include:")
        print("  - nicegui (web UI framework)")
        print("  - luigi (data pipeline)")
        print("  - pandas (data analysis)")
        print("  - yfinance (financial data)")
        print("  - psutil (system monitoring)")
        print("  - tqdm (progress bars)")
        sys.exit(1)

    except KeyboardInterrupt:
        print("\n👋 Application stopped by user")
        sys.exit(0)

    except Exception as e:
        print(f"❌ Error starting application: {e}")
        sys.exit(1)


# Note: Direct execution moved to run.py
# This file now serves as a library module for GUI components
if __name__ in {"__main__", "__mp_main__"}:
    main()
