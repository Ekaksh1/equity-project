from pathlib import Path

from fastapi import Request
from fastapi.responses import RedirectResponse
from nicegui import app, ui

from src import history, pipeline, store, theme
from src.config import FILE_DIR, PROCESS_DATA_FILE_PATH, get_logger
from src.pages.performance import performance_page
from src.pages.settings import settings_page
from src.pages.stocks import stocks_page
from src.pages.today import today_page
from src.utils import cleanup_old_uploads

logger = get_logger(__name__)

PAGES = {"/": today_page, "/stocks": stocks_page, "/performance": performance_page, "/settings": settings_page}
REDIRECTS = {  # old addresses, so bookmarks and links still work
    "/dashboard": "/", "/classic": "/",
    "/results": "/stocks",
    "/track": "/performance", "/backtest": "/performance?tab=backtest",
    "/symbols": "/settings", "/pipeline": "/settings",
}


def redirect_target(old: str, query: str) -> str:
    """Where an old address goes, keeping its query (?stock=INFY.NS)."""
    new = REDIRECTS[old]
    if not query:
        return new
    return f"{new}{'&' if '?' in new else '?'}{query}"


def register_pages() -> None:
    app.add_static_files(theme.FONT_URL, theme.FONT_DIR)
    for path, page in PAGES.items():
        ui.page(path)(page)
    for old in REDIRECTS:
        async def go(request: Request, old: str = old) -> RedirectResponse:
            return RedirectResponse(redirect_target(old, request.url.query), status_code=307)
        app.get(old, include_in_schema=False)(go)


def start_up() -> None:
    """One-time moves at app start. A run going now (the daily run) copies the workbook in itself."""
    steps = [(store.remove_empty_old_database, "Could not delete the old, empty equity.db")]
    if pipeline.run_lock_held():
        logger.info("A run is going; it moves the old workbook into the database itself")
    else:
        steps[:0] = [(store.import_workbook_once, "Could not move the old workbook into the database"),
                     (history.import_workbook_once, "Could not start the run history")]
    for start, problem in steps:
        try:
            start()
        except Exception as e:
            logger.error(f"{problem}: {e}")


def run_app(**kwargs):
    FILE_DIR.mkdir(parents=True, exist_ok=True)
    Path(PROCESS_DATA_FILE_PATH).parent.mkdir(parents=True, exist_ok=True)
    cleanup_old_uploads(FILE_DIR)
    start_up()

    register_pages()

    defaults = {"title": "Equity Analysis Dashboard", "port": 8081, "host": "127.0.0.1", "favicon": "📊", "dark": True, "show": True, "reload": False}
    defaults.update(kwargs)
    try:
        ui.run(**defaults)
    finally:
        pass


if __name__ == "__main__":
    run_app()
