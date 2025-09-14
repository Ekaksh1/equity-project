"""Tickers and symbols management UI"""

from datetime import datetime
from pathlib import Path

import pandas as pd
from nicegui import ui

from src.core.global_constants import PROCESS_DATA_FILE_PATH
from src.UI.theme import card_container, frame


@ui.page("/symbols")
def symbols_page():
    """Create the symbols/tickers management page"""

    with frame():
        # Page title
        ui.label("Stock Symbols Management").classes("text-3xl font-bold text-gray-800 mb-2")
        ui.label("Manage your stock universe and upload symbol lists").classes("text-gray-600 mb-6")

        # Upload section
        with card_container():
            ui.label("Upload Stock Symbols").classes("text-xl font-semibold mb-4")
            ui.label(
                "Upload a CSV file with a SYMBOL column containing stock symbols (without .NS suffix)"
            ).classes("text-gray-600 mb-4")

            # Simple upload button that opens popup
            with ui.row().classes("gap-4"):
                ui.button(
                    "Upload CSV File", icon="upload_file", on_click=open_upload_popup
                ).classes("bg-blue-600 hover:bg-blue-700 text-white px-6 py-3")
                ui.button("Create Sample CSV", icon="download", on_click=create_sample_csv).classes(
                    "bg-green-600 hover:bg-green-700 text-white px-6 py-3"
                )

            # Instructions
            with ui.card().classes("p-4 bg-gray-50 border border-gray-200 mt-4"):
                ui.label("📋 CSV Requirements:").classes("font-semibold text-gray-700 mb-2")
                ui.label("• Must contain a SYMBOL column").classes("text-sm text-gray-600")
                ui.label("• Stock symbols without .NS suffix (e.g., RELIANCE, TCS)").classes(
                    "text-sm text-gray-600"
                )
                ui.label("• Additional columns are preserved").classes("text-sm text-gray-600")

        ui.separator()

        # Current data section
        with card_container():
            ui.label("Current Stock Data").classes("text-xl font-semibold mb-4")

            if Path(PROCESS_DATA_FILE_PATH).exists():
                try:
                    df = pd.read_excel(PROCESS_DATA_FILE_PATH)

                    # Summary stats
                    with ui.row().classes("gap-6 mb-4"):
                        with ui.card().classes("p-4 bg-blue-50 border border-blue-200"):
                            ui.label("Total Stocks").classes("text-blue-600 text-sm font-medium")
                            ui.label(str(len(df))).classes("text-2xl font-bold")

                        if "sector" in df.columns:
                            sectors = df["sector"].nunique()
                            with ui.card().classes("p-4 bg-green-50 border border-green-200"):
                                ui.label("Unique Sectors").classes(
                                    "text-green-600 text-sm font-medium"
                                )
                                ui.label(str(sectors)).classes("text-2xl font-bold")

                        if "Piotroski F1 Score" in df.columns:
                            avg_score = df["Piotroski F1 Score"].mean()
                            with ui.card().classes("p-4 bg-purple-50 border border-purple-200"):
                                ui.label("Avg F-Score").classes(
                                    "text-purple-600 text-sm font-medium"
                                )
                                ui.label(f"{avg_score:.1f}").classes("text-2xl font-bold")

                    # Data table
                    ui.label("Stock Data Preview").classes("text-lg font-semibold mb-2")

                    # Show first 10 rows with key columns
                    display_cols = ["symbol", "name", "sector", "market_capitalization"]
                    if "Piotroski F1 Score" in df.columns:
                        display_cols.append("Piotroski F1 Score")

                    display_df = (
                        df[display_cols].head(10)
                        if all(col in df.columns for col in display_cols)
                        else df.head(10)
                    )

                    # Format market cap for display
                    if "market_capitalization" in display_df.columns:
                        display_df = display_df.copy()
                        display_df["market_capitalization"] = display_df[
                            "market_capitalization"
                        ].apply(lambda x: f"₹{x / 1e9:.1f}B" if pd.notnull(x) else "N/A")

                    # Create table
                    with ui.column().classes("w-full"):
                        table = ui.table.from_pandas(display_df).classes("w-full")
                        table.props("flat bordered")

                        if len(df) > 10:
                            ui.label(f"Showing 10 of {len(df)} stocks").classes(
                                "text-sm text-gray-500 mt-2"
                            )

                except Exception as e:
                    ui.label(f"Error reading data file: {e}").classes("text-red-600")
                    ui.label("The data file may be corrupted or in an unexpected format.").classes(
                        "text-gray-600"
                    )

            else:
                with ui.card().classes("p-8 text-center border-2 border-dashed border-gray-300"):
                    ui.icon("table_chart", size="3rem").classes("text-gray-400 mb-4")
                    ui.label("No Data Available").classes("text-xl font-semibold text-gray-600")
                    ui.label(
                        "Upload a CSV file or run the analysis pipeline to generate data"
                    ).classes("text-gray-500")
                    ui.button(
                        "Go to Dashboard", on_click=lambda: ui.navigate.to("/"), icon="dashboard"
                    ).classes("mt-4 bg-blue-600 hover:bg-blue-700 text-white px-6 py-2")

        ui.separator()

        # Actions section
        with card_container():
            ui.label("Actions").classes("text-xl font-semibold mb-4")

            with ui.row().classes("gap-4"):
                ui.button("Download Current Data", on_click=download_data).classes(
                    "bg-green-600 hover:bg-green-700 text-white px-4 py-2"
                )
                ui.button("Clear All Data", on_click=clear_data).classes(
                    "bg-red-600 hover:bg-red-700 text-white px-4 py-2"
                )
                ui.button("Refresh View", on_click=ui.navigate.reload()).classes(
                    "bg-gray-600 hover:bg-gray-700 text-white px-4 py-2"
                )


def open_upload_popup():
    """Open popup dialog for file upload"""
    with ui.dialog() as upload_dialog, ui.card().classes("w-96"):
        ui.label("Upload CSV File").classes("text-xl font-bold mb-4")
        ui.label("Select a CSV file with stock symbols").classes("text-gray-600 mb-4")

        # File upload component
        ui.upload(
            label="Choose CSV File",
            on_upload=lambda e: handle_upload_in_popup(e, upload_dialog),
            auto_upload=True,
            multiple=False,
        ).classes("w-full mb-4").props('accept=".csv"')

        # Example format
        with ui.expansion("Example CSV Format", icon="info"):
            with ui.code().classes("text-xs bg-gray-100 p-2 rounded"):
                ui.html("SYMBOL<br>RELIANCE<br>TCS<br>INFY<br>HDFC<br>WIPRO")

        # Buttons
        with ui.row().classes("justify-end gap-2 mt-4"):
            ui.button("Cancel", on_click=upload_dialog.close).classes(
                "bg-gray-500 hover:bg-gray-600 text-white"
            )

    upload_dialog.open()


def create_sample_csv():
    """Create and download a sample CSV file"""
    sample_data = """SYMBOL
RELIANCE
TCS
INFY
HDFC
WIPRO
ICICIBANK
SBIN
HDFCBANK
ITC
HINDALCO"""

    ui.download(sample_data.encode("utf-8"), "sample_symbols.csv")
    ui.notify("Sample CSV downloaded!", type="positive")
    ui.notify("Edit the file and upload it back", type="info")


def handle_upload_in_popup(event, dialog):
    """Handle file upload from popup dialog"""
    try:
        # Get file info
        content = event.content.read()
        filename = event.name

        ui.notify(f"Processing {filename}...", type="info")

        # Save and process file
        temp_path = Path("temp_upload.csv")
        with open(temp_path, "wb") as f:
            f.write(content)

        # Read CSV
        df = pd.read_csv(temp_path)

        # Validate
        if "SYMBOL" not in df.columns:
            available = ", ".join(df.columns.tolist())
            ui.notify(f"Error: Need SYMBOL column. Found: {available}", type="negative")
            temp_path.unlink()
            return

        # Clean data
        df["SYMBOL"] = df["SYMBOL"].astype(str).str.strip().str.upper()
        df = df[df["SYMBOL"].str.len() > 0]
        df = df.drop_duplicates(subset=["SYMBOL"])

        if len(df) == 0:
            ui.notify("No valid symbols found", type="negative")
            temp_path.unlink()
            return

        # Save processed file
        upload_dir = Path("uploaded_data")
        upload_dir.mkdir(exist_ok=True)

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        saved_path = upload_dir / f"symbols_{timestamp}.csv"
        df.to_csv(saved_path, index=False)

        # Clean up
        temp_path.unlink()
        dialog.close()

        # Success notification
        ui.notify(f"Successfully uploaded {len(df)} symbols!", type="positive")
        ui.notify(f"Saved as: {saved_path.name}", type="info")

        # Ask about running analysis
        create_analysis_dialog(saved_path)

        # Refresh the page after a delay
        ui.timer(2.0, ui.navigate.reload, once=True)

    except Exception as e:
        ui.notify(f"Upload error: {str(e)}", type="negative")
        if temp_path.exists():
            temp_path.unlink()


def create_analysis_dialog(csv_path: Path):
    """Create dialog asking if user wants to start analysis with uploaded data"""
    with ui.dialog() as dialog, ui.card():
        ui.label("Upload Successful!").classes("text-xl font-bold mb-4")
        ui.label(f"Uploaded file: {csv_path.name}").classes("text-gray-600 mb-4")

        ui.label("Would you like to start the analysis pipeline with this data?").classes("mb-4")

        with ui.row().classes("gap-4 justify-end"):
            ui.button(
                "Start Analysis", on_click=lambda: start_pipeline_with_data(csv_path, dialog)
            ).classes("bg-blue-600 hover:bg-blue-700 text-white")
            ui.button("Later", on_click=dialog.close).classes(
                "bg-gray-600 hover:bg-gray-700 text-white"
            )

    dialog.open()


def start_pipeline_with_data(csv_path: Path, dialog):
    """Start the Luigi pipeline with the uploaded CSV data"""
    dialog.close()

    # Import centralized pipeline runner
    from pipeline_runner import run_single_step

    # Use centralized pipeline runner for Step 0
    run_single_step(
        step=0,  # Step 0 (data gathering)
        csv_path=csv_path,
        on_success=lambda msg: (
            ui.notify("Pipeline step completed successfully!", type="positive"),
            ui.notify("Check the logs for detailed progress", type="info"),
            ui.timer(2.0, ui.navigate.reload, once=True),
        ),
        on_error=lambda msg: ui.notify(f"Pipeline error: {msg}", type="negative"),
        on_progress=lambda msg: ui.notify("Starting Luigi pipeline...", type="info"),
    )


def download_data():
    """Download current data as CSV"""
    if Path(PROCESS_DATA_FILE_PATH).exists():
        try:
            # Read the data
            df = pd.read_excel(PROCESS_DATA_FILE_PATH)

            # Create download filename with timestamp
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            download_filename = f"equity_analysis_{timestamp}.csv"

            # Convert to CSV and prepare for download
            csv_content = df.to_csv(index=False)

            # In NiceGUI, we can use ui.download to trigger file download
            ui.download(csv_content.encode("utf-8"), download_filename)
            ui.notify(f"Downloaded: {download_filename}", type="positive")
            ui.notify(f"Contains {len(df)} stocks", type="info")

        except Exception as e:
            ui.notify(f"Error preparing download: {str(e)}", type="negative")
    else:
        ui.notify("No data available to download", type="negative")


def clear_data():
    """Clear all data (with confirmation)"""

    def perform_clear():
        try:
            if Path(PROCESS_DATA_FILE_PATH).exists():
                Path(PROCESS_DATA_FILE_PATH).unlink()
            ui.notify("All data cleared successfully", type="positive")
            ui.navigate.reload()
        except Exception as e:
            ui.notify(f"Error clearing data: {str(e)}", type="negative")

    # Create confirmation dialog
    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.label("⚠️ Confirm Data Deletion").classes("text-xl font-bold mb-4 text-red-600")
        ui.label("Are you sure you want to clear all data?").classes("mb-2")
        ui.label("This action cannot be undone.").classes("text-sm text-gray-600 mb-4")

        with ui.row().classes("gap-3 justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).classes(
                "bg-gray-500 hover:bg-gray-600 text-white px-4 py-2"
            )
            ui.button(
                "Delete All Data", on_click=lambda: (perform_clear(), dialog.close())
            ).classes("bg-red-600 hover:bg-red-700 text-white px-4 py-2")

    dialog.open()
