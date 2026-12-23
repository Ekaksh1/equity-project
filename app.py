from pathlib import Path

from nicegui import app, ui

from src import history, theme
from src.config import FILE_DIR, PROCESS_DATA_FILE_PATH, get_logger
from src.results_page import results_page
from src.backtest_page import backtest_page
from src.track_page import track_page
from src.ui import home, pipeline_page, symbols_page
from src.utils import cleanup_old_uploads

logger = get_logger(__name__)


def run_app(**kwargs):
    FILE_DIR.mkdir(parents=True, exist_ok=True)
    Path(PROCESS_DATA_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)
    cleanup_old_uploads(FILE_DIR)
    try:
        history.import_workbook_once()
    except Exception as e:
        logger.error(f"Could not start the run history: {e}")

    app.add_static_files(theme.FONT_URL, theme.FONT_DIR)
    ui.page("/")(home)
    ui.page("/dashboard")(home)
    ui.page("/classic")(home)
    ui.page("/results")(results_page)
    ui.page("/pipeline")(pipeline_page)
    ui.page("/symbols")(symbols_page)
    ui.page("/track")(track_page)
    ui.page("/backtest")(backtest_page)

    defaults = {"title": "Equity Analysis Dashboard", "port": 8081, "host": "127.0.0.1", "favicon": "📊", "dark": True, "show": True, "reload": False}
    defaults.update(kwargs)
    try:
        ui.run(**defaults)
    finally:
        pass


if __name__ == "__main__":
    run_app()
