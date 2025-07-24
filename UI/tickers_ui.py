import asyncio
from pathlib import Path
from uuid import uuid4

import pandas as pd
from nicegui import ui
from nicegui.events import UploadEventArguments

from global_constants import TEMP_DIR
from UI.theme import frame as theme_frame


def symbols_page():
    @ui.page("/symbols")
    def symbols_upload():
        with theme_frame():
            ui.markdown("# Ticker Symbols").classes("w-full")
            with ui.column().classes("w-full gap-5"):
                ui.upload(
                    multiple=False,
                    auto_upload=True,
                    on_upload=_handle_upload(e=UploadEventArguments),
                ).props("accept=.csv")


def _handle_upload(e: UploadEventArguments) -> None:
    """Save the uploaded symbols file to the temporary directory."""
    try:
        file_path = Path(TEMP_DIR, f"symbols_{uuid4()}.csv")
    except OSError as ex:
        ui.notify(f"Error creating file path: {str(ex)}", color="negative")
        return

    try:
        text = e.content.read().decode("utf-8")
        with open(file_path, "w", encoding="utf-8") as f:
            f.write(text)
    except (OSError, UnicodeDecodeError) as ex:
        ui.notify(f"Error writing file: {str(ex)}", color="negative")
        return

    # pylint: disable=broad-except
    try:
        df = pd.DataFrame()
        if file_path.suffix == ".csv":
            df = pd.read_csv(file_path)
        all_columns = df.columns.tolist()
        all_columns = [_clean_column_name(col) for col in all_columns]
        df.columns = all_columns
        df.to_csv(file_path, index=False)
    except Exception as ex:
        ui.notify(f"Error processing data: {str(ex)}", color="negative")
        return

    try:
        _show_preview(file_path)
    except Exception as ex:
        ui.notify(f"Error showing preview: {str(ex)}", color="negative")


def _clean_column_name(value: str) -> str:
    """Return the column name for the symbols file based on its path."""
    return value.replace("\n", "").strip()


def _show_preview(file_path: Path) -> None:
    """Show a preview of the symbols in the DataFrame."""
    if file_path.exists():
        df = pd.read_csv(file_path)
        if not df.empty:
            ui.label("Preview of the symbols file:").classes("text-lg font-bold")
            ui.table.from_pandas(df.head(5)).classes("w-full")
            _column_selection(file_path)
        else:
            ui.label(
                "No data found in the file. Please upload a valid CSV file."
            ).classes("text-red-500")


def _column_selection(file_path: Path) -> None:
    """Display a column selection dialog for the user to choose the symbol column."""
    df = pd.read_csv(file_path)
    column_name = ui.select(
        label="Select Symbol Column",
        options=df.columns.tolist(),
    ).classes("w-full mb-5")
    column_name.on_value_change(lambda e: _update_symbols(file_path, e.value))


def _update_symbols(file_path: Path, column_name: str) -> None:
    """Update the symbols in the ticker data file."""
    with ui.dialog() as dialog, ui.card():
        ui.label("Do you confirm the column name?")
        ui.label(column_name)
        with ui.row().classes("w-full justify-end"):
            ui.button(
                "Yes", on_click=lambda: _confirm_update(file_path, column_name, dialog)
            )
            ui.button("Close", on_click=dialog.close)
    dialog.open()


async def _confirm_update(file_path: Path, column_name: str, dialog: ui.dialog) -> None:
    """Confirm the column name and update the symbols."""
    df = pd.read_csv(file_path)
    all_symbols = df[column_name].tolist()

    pbar = (
        ui.linear_progress(value=0, size="lg", show_value=False)
        .classes("w-full mt-5")
        .props("outlined")
    )

    for i in enumerate(all_symbols):
        # TODO: update the ticker data
        pbar.value = i / len(all_symbols)
        pbar.update()
        await asyncio.sleep(0.1)  # Simulate some processing time

    file_path.unlink(missing_ok=True)
    dialog.close()
    ui.notify("Symbols updated successfully", color="positive")
