"""The results page: a filterable table of stocks, with a details view for each."""

from typing import Callable, Optional

import pandas as pd
from nicegui import run, ui

from src import database
from src.config import F_SCORE_STATUS_COLUMN, PIOTROSKI_F1_SCORE_COLUMN, PROCESS_DATA_FILE_PATH, get_logger
from src.models import EquityTicker
from src.results import (
    chart_options,
    currency_for,
    filter_results,
    format_market_cap,
    load_results,
    signal_rows,
    table_rows,
)
from src.ui import _download_csv, _download_excel, modern_navbar, setup_global_styles

logger = get_logger(__name__)

_NUMBER = "v => v == null ? 'N/A' : v.toLocaleString('en-IN', {maximumFractionDigits: 2})"
SIGNAL_ICONS = {
    "pass": ("check_circle", "text-green-700", "Pass"),
    "fail": ("cancel", "text-red-700", "Fail"),
    "unknown": ("help", "text-gray-500", "Unknown"),
}


def _columns() -> list[dict]:
    def column(name: str, label: str, numeric: bool = False, **extra) -> dict:
        col = {"name": name, "label": label, "field": name, "sortable": True, "align": "right" if numeric else "left"}
        if numeric:
            col[":format"] = _NUMBER
        return {**col, **extra}

    return [
        column("watched", "", **{":format": "v => v ? '\u2605' : ''", "classes": "text-amber-600 text-base",
                                 "headerClasses": "w-6"}),
        column("symbol", "Symbol"),
        column("name", "Name", classes="max-w-40 truncate"),
        column("sector", "Sector"),
        column("price", "Price", True),
        column("score", "F-Score", True),
        column("breakout", "Breakout", **{":format": "v => v ?? 'No'"}),
        column("support", "Support", True),
        column("resistance", "Resistance", True),
        column("pe", "P/E", True),
        column("mcap", "Market cap (cr)", True),
        column("status", "Signals"),
    ]


def results_page(sector: Optional[str] = None, stock: Optional[str] = None):
    """Both come from the address: /results?sector=Technology, or /results?stock=TCS.NS to open a stock."""
    setup_global_styles()
    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()
        with ui.column().classes("main-content w-full p-6"), ui.column().classes("w-full max-w-7xl mx-auto"):
            ui.label("Results").classes("text-3xl font-bold text-white")
            if not PROCESS_DATA_FILE_PATH.exists():
                with ui.card().classes("glass-card rounded-2xl p-12 items-center w-full"):
                    ui.icon("table_chart", size="4rem").classes("text-gray-400")
                    ui.label("No results yet").classes("text-xl font-semibold text-gray-700")
                    ui.button("Run an analysis", on_click=lambda: ui.navigate.to("/pipeline"), icon="play_arrow").classes("modern-button")
                return
            try:
                df, swings = load_results()
            except Exception as e:
                logger.error(f"Could not load results: {e}")
                ui.label(f"Could not load the results: {e}").classes("text-white")
                return
            refresh = _results_card(df, swings, sector)
            if stock in set(df["symbol"]):
                ui.timer(0.1, lambda: _open_details(df, swings, stock, refresh), once=True)
            elif stock:
                ui.notify(f"{stock} is not in the latest results", color="warning")


def _watched() -> set[str]:
    try:
        return database.watched_symbols()
    except Exception as e:
        logger.error(f"Could not read the watchlist: {e}")
        return set()


def _results_card(df: pd.DataFrame, swings: pd.DataFrame, start_sector: Optional[str] = None) -> Callable[[], None]:
    """The filters and table. Returns the function that redraws the table."""
    with ui.card().classes("glass-card rounded-2xl p-6 w-full"):
        with ui.row().classes("items-center gap-6 w-full"):
            query = ui.input("Search symbol or name").props("clearable dense").classes("w-56")
            sectors = sorted(df["sector"].dropna().unique())
            sector = ui.select({None: "All sectors", **{s: s for s in sectors}}, value=start_sector if start_sector in sectors else None, label="Sector").props("dense").classes("w-48")
            with ui.column().classes("gap-0 w-48"):
                score_label = ui.label("Any F-Score").classes("text-xs text-gray-600")
                min_score = ui.slider(min=0, max=100, step=5, value=0).props('aria-label="Minimum F-Score"')
            breakouts = ui.switch("Breakouts only")
            watched_only = ui.switch("Watched only")
            ui.button("Clear", on_click=lambda: clear(), icon="filter_alt_off").props("flat")
        with ui.row().classes("items-center justify-between w-full"):
            count = ui.label().classes("text-sm text-gray-600")
            with ui.row().classes("gap-2"):
                ui.button("CSV", on_click=lambda: _download_csv(shown()), icon="download").props("flat")
                ui.button("Excel", on_click=lambda: _download_excel(shown()), icon="download").props("flat")

        table = ui.table(columns=_columns(), rows=[], row_key="symbol", pagination={"rowsPerPage": 25, "sortBy": "score", "descending": True})
        table.classes("w-full cursor-pointer").props("flat bordered dense").style("font-variant-numeric: tabular-nums")
        table.props('no-data-label="No stocks match these filters"')
        table.on("rowClick", lambda e: _open_details(df, swings, e.args[1]["symbol"], refresh), [[], ["symbol"], None])
        ui.label("Click a stock for its signals and price chart.").classes("text-sm text-gray-600")

    watched: set[str] = _watched()

    def shown() -> pd.DataFrame:
        return filter_results(df, query.value, sector.value, breakouts.value, min_score.value,
                              watched if watched_only.value else None)

    def refresh() -> None:
        watched.clear()
        watched.update(_watched())
        visible = shown()
        table.rows = table_rows(visible, watched)
        count.set_text(f"{len(visible)} of {len(df)} stocks, {int(visible['breakout'].sum())} breakouts")
        score_label.set_text(f"F-Score {min_score.value:g} or more" if min_score.value else "Any F-Score")

    def clear() -> None:
        query.value, sector.value, breakouts.value, min_score.value, watched_only.value = "", None, False, 0, False

    for control in (query, sector, breakouts, min_score, watched_only):
        control.on_value_change(refresh)
    refresh()
    return refresh


def _watch_controls(symbol: str, on_change: Optional[Callable[[], None]]) -> None:
    """Star the stock and keep a note of why."""
    saved = database.watchlist()
    row = saved[saved["symbol"] == symbol]
    state = {"watched": not row.empty}
    with ui.row().classes("items-start gap-3 w-full no-wrap"):
        star = ui.button().props("flat dense no-caps").classes("text-amber-700")
        note = ui.textarea("Why you are watching it", value=row["note"].iloc[0] if not row.empty else "")
        note.props("autogrow outlined dense").classes("flex-grow")
        save = ui.button("Save note", icon="save").props("flat dense no-caps")

    def show() -> None:
        star.props(f'icon={"star" if state["watched"] else "star_border"}')
        star.text = "Watching" if state["watched"] else "Watch"

    def changed(message: str) -> None:
        show()
        ui.notify(message, color="positive")
        if on_change:
            on_change()

    def toggle() -> None:
        if state["watched"]:
            database.unwatch(symbol)
            state["watched"] = False
            changed(f"Stopped watching {symbol}")
        else:
            database.watch(symbol, note.value)
            state["watched"] = True
            changed(f"Watching {symbol}")

    def save_note() -> None:
        database.watch(symbol, note.value)
        state["watched"] = True
        changed("Note saved")

    star.on_click(toggle)
    save.on_click(save_note)
    show()


async def _open_details(df: pd.DataFrame, swings: pd.DataFrame, symbol: str,
                        on_change: Optional[Callable[[], None]] = None) -> None:
    stock = df[df["symbol"] == symbol].iloc[0]
    mark = currency_for(symbol)
    with ui.dialog() as dialog, ui.card().classes("w-full p-6 gap-4").style("max-width: 1000px"):
        with ui.row().classes("items-start justify-between w-full no-wrap"):
            with ui.column().classes("gap-0"):
                ui.label(stock["name"] if pd.notna(stock["name"]) else symbol).classes("text-xl font-bold text-gray-900")
                about = [str(v) for v in (symbol, stock["sector"], stock["industry"]) if pd.notna(v)]
                ui.label(" · ".join(about)).classes("text-sm text-gray-600")
            ui.button(icon="close", on_click=dialog.close).props('flat round dense aria-label="Close"')
        _watch_controls(symbol, on_change)

        def money(value) -> str:
            return "N/A" if pd.isna(value) else f"{mark}{value:,.2f}"

        def plain(value, suffix: str = "") -> str:
            return "N/A" if pd.isna(value) else f"{value:,.2f}{suffix}"

        with ui.grid().classes("grid-cols-2 sm:grid-cols-4 gap-4 w-full"):
            for label, value in (
                ("Price", money(stock["current_price"])),
                ("Support", money(stock["support"])),
                ("Resistance", money(stock["resistance"])),
                ("Breakout", "Yes" if stock["breakout"] else "No"),
                ("Market cap", format_market_cap(stock["market_capitalization"], symbol)),
                ("P/E", plain(stock["pe_ratio"])),
                ("Dividend yield", plain(stock["dividend_yield"], "%")),
                ("Beta", plain(stock["beta"])),
            ):
                with ui.column().classes("gap-0"):
                    ui.label(label).classes("text-xs text-gray-600")
                    ui.label(value).classes("text-base font-semibold text-gray-900")

        ui.label("Price, last 12 months").classes("text-lg font-semibold text-gray-900")
        chart = ui.column().classes("w-full items-center")
        with chart:
            ui.spinner(size="lg")

        score = stock[PIOTROSKI_F1_SCORE_COLUMN]
        status = stock[F_SCORE_STATUS_COLUMN]
        ui.label("F-Score" + ("" if pd.isna(score) else f" {score:g}")).classes("text-lg font-semibold text-gray-900")
        ui.label(status if pd.notna(status) else "Not scored yet").classes("text-sm text-gray-600")
        rows = signal_rows(stock)
        if rows:
            with ui.column().classes("w-full gap-1"):
                for name, result, figures in rows:
                    icon, color, word = SIGNAL_ICONS[result]
                    with ui.row().classes("items-center w-full gap-3 py-1 border-b border-gray-100"):
                        ui.icon(icon, size="sm").classes(color)
                        ui.label(word).classes("w-16 text-sm text-gray-700")
                        ui.label(name).classes("w-48 text-sm font-medium text-gray-900")
                        ui.label(figures or "No figures from Yahoo").classes("text-sm text-gray-600")
    dialog.on("hide", dialog.delete)
    dialog.open()

    hist = await run.io_bound(EquityTicker(symbol, fetch=False).get_historical_data, 1)
    if chart.is_deleted:
        return
    chart.clear()
    with chart:
        if hist is None or hist.empty:
            ui.label("Could not load the price history.").classes("text-sm text-gray-600")
        else:
            options = chart_options(hist, swings[swings["symbol"] == symbol], stock["support"], stock["resistance"])
            ui.echart(options).classes("w-full").style("height: 410px")
