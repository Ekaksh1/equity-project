import logging
from pathlib import Path

from nicegui import ui

from src.config import PROCESS_DATA_FILE_PATH, FILE_DIR, get_current_csv_file, get_logger
from src.pipeline import run_full_pipeline, run_step
from src.ui import welcome_page, home, results_page, pipeline_page, symbols_page
from src.utils import cleanup_old_uploads

logger = get_logger(__name__)


def run_app(**kwargs):
    FILE_DIR.mkdir(parents=True, exist_ok=True)
    Path(PROCESS_DATA_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)
    cleanup_old_uploads(FILE_DIR)

    ui.page("/")(welcome_page)
    ui.page("/dashboard")(home)
    ui.page("/classic")(home)
    ui.page("/results")(results_page)
    ui.page("/pipeline")(pipeline_page)
    ui.page("/symbols")(symbols_page)

    defaults = {"title": "Equity Analysis Dashboard", "port": 8081, "host": "127.0.0.1", "favicon": "📊", "dark": False, "show": True, "reload": False}
    defaults.update(kwargs)
    try:
        ui.run(**defaults)
    finally:
        pass


if __name__ == "__main__":
    run_app()
