"""The track record page: how breakout signals did after you could have bought them."""

from typing import Any, Optional
from urllib.parse import quote

import pandas as pd
from nicegui import run, ui

from src import database, track
from src.config import get_logger
from src.ui import modern_navbar, setup_global_styles

logger = get_logger(__name__)


def _pct(value: Optional[float]) -> str:
    return "" if value is None or pd.isna(value) else f"{value * 100:+.1f}%"


def _cell(row: dict[str, Any], n: int) -> str:
    stock, nifty = row.get(f"ret_{n}"), row.get(f"nifty_{n}")
    if stock is None or pd.isna(stock):
        return "Waiting"
    return f"{_pct(stock)} / {_pct(nifty)}" if nifty is not None and pd.notna(nifty) else _pct(stock)


def _day(text: Optional[str]) -> str:
    return pd.Timestamp(text).strftime("%d %b %y") if text else ""


def signal_rows(table: pd.DataFrame) -> list[dict[str, Any]]:
    rows = []
    for row in table.to_dict("records"):
        rows.append({
            "key": f"{row['symbol']} {row['signal_date']} {row['kind']}",
            "symbol": row["symbol"],
            "name": row.get("name") or "",
            "signal_date": row["signal_date"],
            "breakout": _day(row["signal_date"]),
            "first_seen": pd.Timestamp(row["first_seen_at"]).strftime("%d %b %y, %H:%M"),
            "entry": f"{_day(row['entry_date'])} at {row['entry_price']:,.2f}" if row.get("entry_date") else "Next open",
            **{f"r{n}": _cell(row, n) for n in track.HORIZONS},
        })
    return rows


def summary_text(row: dict[str, Any]) -> tuple[str, str]:
    """A headline and a detail line for one horizon."""
    n = row["horizon"]
    if not row["count"]:
        return f"{n} sessions", "No signal has been held this long yet"
    return (
        f"{n} sessions: {_pct(row['excess'])} vs Nifty",
        f"{row['count']} signals, average {_pct(row['average'])} against Nifty {_pct(row['nifty'])}; "
        f"beat it {row['beat']} of {row['count']} times (median {_pct(row['median_excess'])})",
    )


def track_page():
    setup_global_styles()
    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()
        with ui.column().classes("main-content w-full p-6"), ui.column().classes("w-full max-w-7xl mx-auto"):
            with ui.row().classes("items-center justify-between w-full mb-4"):
                with ui.column():
                    ui.label("Track record").classes("text-3xl font-bold text-white")
                    ui.label("Each breakout from the time the app first found it, bought at the next open").classes("text-white/70")
                refresh = ui.button("Update returns", icon="refresh").classes("modern-button")
            body = ui.column().classes("w-full")

    def draw() -> None:
        body.clear()
        try:
            table = database.signals()
        except Exception as e:
            with body:
                ui.label(f"Could not read the track record: {e}").classes("text-white")
            return
        with body:
            _summary_card(table)
            _signals_card(table)

    async def update() -> None:
        refresh.disable()
        try:
            measured = await run.io_bound(track.update)
            message, kind = (f"Measured {measured} signals" if measured else "Nothing left to measure"), "positive"
        except Exception as e:
            message, kind = f"Could not update: {e}", "negative"
        if body.is_deleted:
            return  # you left the page
        ui.notify(message, color=kind, multi_line=True)
        refresh.enable()
        draw()

    refresh.on_click(update)
    draw()


def _summary_card(table: pd.DataFrame) -> None:
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
        ui.label("Against the Nifty 50").classes("text-xl font-semibold text-gray-900 mb-1")
        count = len(table)
        if count < track.MIN_SIGNALS_TO_JUDGE:
            ui.label(
                f"{count} signals so far. With fewer than {track.MIN_SIGNALS_TO_JUDGE}, the averages below "
                "are mostly luck, so treat them as a record, not a verdict."
            ).classes("text-sm text-gray-600 mb-4")
        else:
            ui.label(f"{count} signals so far.").classes("text-sm text-gray-600 mb-4")
        with ui.grid(columns=3).classes("w-full gap-6"):
            for row in track.summary(table):
                headline, detail = summary_text(row)
                with ui.column().classes("gap-1"):
                    ui.label(headline).classes("text-lg font-semibold text-gray-900")
                    ui.label(detail).classes("text-sm text-gray-600")
        ui.label(
            "Returns run from the entry open to the close 5, 20 and 60 sessions later, before costs "
            "and taxes. The Nifty 50 is measured over the same days."
        ).classes("text-xs text-gray-500 mt-4")


def _signals_card(table: pd.DataFrame) -> None:
    with ui.card().classes("glass-card rounded-2xl p-8 w-full"):
        ui.label("Signals").classes("text-xl font-semibold text-gray-900 mb-4")
        if table.empty:
            ui.label(
                "No breakouts recorded yet. Each run's breakouts are added here, and the daily "
                "run measures them as the days pass."
            ).classes("text-gray-600")
            return
        columns = [
            {"name": "symbol", "label": "Stock", "field": "symbol", "align": "left", "sortable": True},
            {"name": "signal_date", "label": "Breakout", "field": "breakout", "align": "left", "sortable": True,
             ":sort": "(a, b, rowA, rowB) => rowA.signal_date.localeCompare(rowB.signal_date)"},
            {"name": "first_seen", "label": "First seen", "field": "first_seen", "align": "left"},
            {"name": "entry", "label": "Bought", "field": "entry", "align": "left"},
        ] + [{"name": f"r{n}", "label": f"{n} sessions", "field": f"r{n}", "align": "right"} for n in track.HORIZONS]
        ui.label("Each return is the stock / the Nifty 50 over the same days. Click a stock for its details.").classes(
            "text-sm text-gray-500 mb-2")
        grid = ui.table(columns=columns, rows=signal_rows(table), row_key="key", pagination=25).props("dense flat").classes("w-full")
        grid.on("rowClick", lambda e: ui.navigate.to(f"/results?stock={quote(e.args[1]['symbol'])}"))
