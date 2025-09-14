"""Homepage dashboard for Equity Analysis"""

import subprocess
import sys
import threading
from pathlib import Path

import pandas as pd
from nicegui import ui
from nicegui.events import UploadEventArguments

from src.core.global_constants import (
    F1_THRESHOLD,
    FILE_DIR,
    PROCESS_DATA_FILE_PATH,
    get_current_csv_file,
    set_uploaded_file_path,
)
from src.core.logging_config import get_ui_logger
from src.UI.theme import card_container

# Use centralized logging
logger = get_ui_logger()


def create_data_preview():
    """Create a preview of important analysis data"""
    with card_container():
        ui.label("📊 Analysis Overview").classes("text-2xl font-bold text-gray-800 mb-4")

        # Check if data exists
        if not Path(PROCESS_DATA_FILE_PATH).exists():
            # No data available
            with ui.card().classes(
                "p-8 text-center border-2 border-dashed border-gray-300 bg-gray-50"
            ):
                ui.icon("table_chart", size="3rem").classes("text-gray-400 mb-3")
                ui.label("No Analysis Data Available").classes(
                    "text-xl font-semibold text-gray-600 mb-2"
                )
                ui.label(
                    "Upload a CSV file and run the analysis pipeline to see results here"
                ).classes("text-gray-500 mb-4")

                # Quick actions for getting started
                with ui.row().classes("gap-3 justify-center"):
                    ui.label("👆 Use buttons above to").classes("text-sm text-gray-400")
            return

        try:
            # Load and analyze data
            df = pd.read_excel(PROCESS_DATA_FILE_PATH)

            # Summary metrics in a grid
            with ui.grid(columns=4).classes("gap-4 mb-6"):
                # Total stocks
                with ui.card().classes("p-4 bg-blue-50 border border-blue-200"):
                    ui.label("Total Stocks").classes("text-blue-600 text-sm font-medium")
                    ui.label(str(len(df))).classes("text-3xl font-bold text-blue-900")
                    ui.label("in portfolio").classes("text-xs text-blue-600")

                # High F-Score stocks
                if "Piotroski F1 Score" in df.columns:
                    high_score_count = len(df[df["Piotroski F1 Score"] >= F1_THRESHOLD])
                    with ui.card().classes("p-4 bg-green-50 border border-green-200"):
                        ui.label("High Quality").classes("text-green-600 text-sm font-medium")
                        ui.label(str(high_score_count)).classes("text-3xl font-bold text-green-900")
                        ui.label(f"F-Score ≥ {F1_THRESHOLD}").classes("text-xs text-green-600")
                else:
                    with ui.card().classes("p-4 bg-gray-50 border border-gray-200"):
                        ui.label("F-Score Analysis").classes("text-gray-600 text-sm font-medium")
                        ui.label("Pending").classes("text-3xl font-bold text-gray-500")
                        ui.label("run analysis first").classes("text-xs text-gray-500")

                # Sectors
                if "sector" in df.columns:
                    sectors = df["sector"].nunique()
                    with ui.card().classes("p-4 bg-purple-50 border border-purple-200"):
                        ui.label("Sectors").classes("text-purple-600 text-sm font-medium")
                        ui.label(str(sectors)).classes("text-3xl font-bold text-purple-900")
                        ui.label("diversification").classes("text-xs text-purple-600")
                else:
                    with ui.card().classes("p-4 bg-gray-50 border border-gray-200"):
                        ui.label("Sector Info").classes("text-gray-600 text-sm font-medium")
                        ui.label("N/A").classes("text-3xl font-bold text-gray-500")
                        ui.label("not available").classes("text-xs text-gray-500")

                # Market cap (total)
                if "market_capitalization" in df.columns:
                    total_mcap = df["market_capitalization"].sum() / 1e12  # Convert to trillions
                    with ui.card().classes("p-4 bg-orange-50 border border-orange-200"):
                        ui.label("Total Market Cap").classes("text-orange-600 text-sm font-medium")
                        ui.label(f"₹{total_mcap:.1f}T").classes(
                            "text-3xl font-bold text-orange-900"
                        )
                        ui.label("combined value").classes("text-xs text-orange-600")
                else:
                    with ui.card().classes("p-4 bg-gray-50 border border-gray-200"):
                        ui.label("Market Cap").classes("text-gray-600 text-sm font-medium")
                        ui.label("N/A").classes("text-3xl font-bold text-gray-500")
                        ui.label("not calculated").classes("text-xs text-gray-500")

            # Top performers preview
            ui.label("🏆 Top Performers Preview").classes("text-lg font-semibold mb-3")

            # Show top 5 stocks by F-Score if available
            if "Piotroski F1 Score" in df.columns:
                top_stocks = df.nlargest(5, "Piotroski F1 Score")[
                    ["symbol", "name", "Piotroski F1 Score", "sector"]
                ]

                with ui.card().classes("p-4 bg-gradient-to-r from-green-50 to-blue-50 border"):
                    for _, stock in top_stocks.iterrows():
                        with ui.row().classes(
                            "justify-between items-center py-2 border-b border-gray-200 last:border-b-0"
                        ):
                            with ui.column().classes("gap-1"):
                                ui.label(stock["symbol"]).classes("font-bold text-gray-900")
                                if pd.notna(stock["name"]):
                                    ui.label(str(stock["name"])[:30]).classes(
                                        "text-sm text-gray-600"
                                    )
                                if pd.notna(stock.get("sector", "")):
                                    ui.label(str(stock["sector"])).classes("text-xs text-blue-600")

                            # F-Score with color coding
                            score = stock["Piotroski F1 Score"]
                            color = "text-green-600" if score >= F1_THRESHOLD else "text-yellow-600"
                            ui.label(f"{score:.1f}").classes(f"text-lg font-bold {color}")
            else:
                with ui.card().classes("p-6 text-center bg-yellow-50 border border-yellow-200"):
                    ui.icon("info", size="2rem").classes("text-yellow-600 mb-2")
                    ui.label("F-Score Analysis Not Yet Complete").classes(
                        "text-lg font-semibold text-yellow-800"
                    )
                    ui.label("Run the analysis pipeline to see top performing stocks").classes(
                        "text-sm text-yellow-700"
                    )

            # Quick summary
            with ui.row().classes("justify-end mt-4"):
                ui.button(
                    "View Complete Results",
                    on_click=lambda: ui.navigate.to("/results"),
                    icon="arrow_forward",
                ).classes("bg-blue-600 hover:bg-blue-700 text-white px-4 py-2")

        except Exception as e:
            # Error loading data
            with ui.card().classes("p-6 text-center bg-red-50 border border-red-200"):
                ui.icon("error", size="2rem").classes("text-red-500 mb-2")
                ui.label("Error Loading Data").classes("text-lg font-semibold text-red-700 mb-2")
                ui.label(f"Could not read analysis file: {str(e)[:100]}...").classes(
                    "text-sm text-red-600"
                )
                ui.label("The data file may be corrupted. Try running the analysis again.").classes(
                    "text-xs text-red-500 mt-2"
                )


def home():
    """Create the main dashboard homepage"""

    # Create hidden upload widget at the top level
    upload = (
        ui.upload(on_upload=_handle_upload, auto_upload=True).props("accept=.csv").classes("hidden")
    )

    # Welcome section
    with card_container():
        ui.label("Welcome to Equity Analysis Dashboard").classes(
            "text-3xl font-bold text-gray-800 mb-2"
        )
        ui.label(
            "Comprehensive stock screening using Piotroski F-Score and technical analysis"
        ).classes("text-gray-600 mb-4")

        with ui.row().classes("gap-4"):
            ui.button(
                "Upload CSV File",
                on_click=lambda: upload.run_method("pickFiles"),
                icon="upload_file",
            ).classes(
                "bg-blue-600 hover:bg-blue-700 text-white px-8 py-3 rounded-lg shadow-md transition-colors text-lg"
            )
            ui.button("Run Analysis Pipeline", on_click=run_analysis, icon="analytics").classes(
                "bg-green-600 hover:bg-green-700 text-white px-8 py-3 rounded-lg shadow-md transition-colors text-lg"
            )

    ui.separator()

    # Data Preview Section
    create_data_preview()

    ui.separator()

    # Quick Actions
    with card_container():
        ui.label("Quick Actions").classes("text-xl font-semibold mb-4")

        with ui.grid(columns=3).classes("gap-4 w-full"):
            with (
                ui.card()
                .classes(
                    "p-4 text-center hover:shadow-lg hover:bg-blue-50 cursor-pointer border border-blue-200 transition-all"
                )
                .on("click", lambda: ui.navigate.to("/results"))
            ):
                ui.icon("table_chart", size="2rem").classes("text-blue-600 mb-2")
                ui.label("View Full Results").classes("font-semibold text-blue-900")
                ui.label("Detailed analysis data").classes("text-sm text-blue-600")

            with (
                ui.card()
                .classes(
                    "p-4 text-center hover:shadow-lg hover:bg-green-50 cursor-pointer border border-green-200 transition-all"
                )
                .on("click", lambda: ui.navigate.to("/symbols"))
            ):
                ui.icon("manage_accounts", size="2rem").classes("text-green-600 mb-2")
                ui.label("Manage Symbols").classes("font-semibold text-green-900")
                ui.label("Upload & manage stocks").classes("text-sm text-green-600")

            with (
                ui.card()
                .classes(
                    "p-4 text-center hover:shadow-lg hover:bg-orange-50 cursor-pointer border border-orange-200 transition-all"
                )
                .on("click", lambda: ui.navigate.to("/pipeline"))
            ):
                ui.icon("settings", size="2rem").classes("text-orange-600 mb-2")
                ui.label("Pipeline Control").classes("font-semibold text-orange-900")
                ui.label("Manage analysis steps").classes("text-sm text-orange-600")

    ui.separator()

    # Recent Activity
    with card_container():
        ui.label("Recent Activity").classes("text-xl font-semibold mb-4")

        # Check log file for recent activity
        log_path = Path("luigi.log")
        if log_path.exists():
            try:
                # Read last few lines of log file
                with open(log_path, encoding="utf-8") as f:
                    lines = f.readlines()
                    recent_lines = lines[-5:] if len(lines) > 5 else lines

                with ui.expansion("View Recent Logs", icon="history").classes("w-full"):
                    for line in recent_lines:
                        ui.label(line.strip()).classes("text-sm font-mono text-gray-600")

            except Exception as e:
                ui.label(f"Could not read log file: {e}").classes("text-sm text-red-600")
        else:
            ui.label("No activity logs found").classes("text-sm text-gray-500")


def run_analysis():
    """Trigger analysis pipeline"""
    # Get the current CSV file to use
    current_csv = get_current_csv_file()

    if not current_csv:
        ui.notify(
            "No uploaded CSV files found. Please upload a CSV file with stock symbols first.",
            color="warning",
        )
        return

    ui.notify("Starting equity analysis pipeline...", color="info")
    ui.notify(f"Processing symbols from: {current_csv.name}", color="info")

    def run_luigi_pipeline():
        """Run Luigi pipeline in a separate thread"""
        try:
            # Run the Luigi pipeline with the uploaded CSV file
            cmd = [
                sys.executable,
                "main.py",
                "Step3",
                f"--Step0-csv-file-path={current_csv}",
                "--local-scheduler",
                "--workers=1",
            ]

            result = subprocess.run(
                cmd, capture_output=True, text=True, cwd=Path.cwd(), check=False
            )

            if result.returncode == 0:
                ui.notify("✅ Analysis pipeline completed successfully!", color="positive")
                ui.notify("Check the Recent Activity section for detailed logs.", color="info")
            else:
                ui.notify("❌ Analysis pipeline failed. Check logs for details.", color="negative")
                print(f"Luigi Error: {result.stderr}")

        except Exception as e:
            ui.notify(f"Error running analysis: {str(e)[:100]}...", color="negative")

    # Run Luigi pipeline in background thread
    threading.Thread(target=run_luigi_pipeline, daemon=True).start()


def _handle_upload(e: UploadEventArguments) -> None:
    """Save the uploaded symbols file to the temporary directory with comprehensive validation."""
    file_path = None
    try:
        # Ensure temp directory exists and create file path with timestamp
        FILE_DIR.mkdir(parents=True, exist_ok=True)
        from datetime import datetime

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = FILE_DIR / f"symbols_{timestamp}.csv"

        # Write the uploaded file content
        with open(file_path, "wb") as f:
            f.write(e.content.read())

        logger.info(f"File uploaded: {e.name} -> {file_path}")
        ui.notify(f"File uploaded: {e.name}", color="positive")

    except OSError as ex:
        logger.error(f"File system error during upload: {ex}")
        ui.notify(f"Error creating or writing file: {str(ex)}", color="negative")
        return
    except Exception as ex:
        logger.error(f"Unexpected error during upload: {ex}")
        ui.notify(f"Unexpected error: {str(ex)}", color="negative")
        return

    # Validate and process the CSV structure
    try:
        df = pd.read_csv(file_path)

        # Check for required SYMBOL column
        if "SYMBOL" not in df.columns:
            available_columns = ", ".join(df.columns.tolist())
            error_msg = f"Missing SYMBOL column. Found: {available_columns}"
            logger.warning(error_msg)
            ui.notify(error_msg, color="negative")
            file_path.unlink()  # Clean up invalid file
            return

        # Clean and validate symbol data
        df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
        df = df[df["SYMBOL"].str.len() > 0]  # Remove empty symbols
        df = df.drop_duplicates(subset=["SYMBOL"])  # Remove duplicates

        if len(df) == 0:
            ui.notify("No valid symbols found in uploaded file", color="negative")
            file_path.unlink()  # Clean up invalid file
            return

        # Save cleaned data back to file
        df.to_csv(file_path, index=False)

        # Set this as the current uploaded file globally
        set_uploaded_file_path(file_path)

        logger.info(f"CSV processed successfully: {len(df)} valid symbols")
        ui.notify(f"✅ CSV validated: {len(df)} valid symbols found", color="positive")

    except pd.errors.EmptyDataError:
        ui.notify("Uploaded file is empty", color="negative")
        if file_path and file_path.exists():
            file_path.unlink()
    except pd.errors.ParserError as e:
        ui.notify(f"CSV parsing error: {str(e)[:50]}...", color="negative")
        if file_path and file_path.exists():
            file_path.unlink()
    except Exception as csv_ex:
        logger.error(f"CSV validation error: {csv_ex}")
        ui.notify(f"CSV validation failed: {str(csv_ex)[:50]}...", color="warning")
        # Don't delete the file in this case, might be recoverable
