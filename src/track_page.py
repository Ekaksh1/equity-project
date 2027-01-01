"""The Track record tab: how breakouts and main picks did after you could have bought them."""

from typing import Any, Optional
from urllib.parse import quote

import pandas as pd
from nicegui import run, ui

from src import database, track
from src.config import get_logger
from src.pages.common import button, empty

logger = get_logger(__name__)

KIND_NAMES = {database.BREAKOUT: "Breakout", database.MAIN_PICK: "Main pick", database.TODAY_PICK: "Picks today"}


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
            "signal": KIND_NAMES.get(row["kind"], row["kind"]),
            "day": _day(row["signal_date"]),
            "first_seen": pd.Timestamp(row["first_seen_at"]).strftime("%d %b %y, %H:%M"),
            "entry": f"{_day(row['entry_date'])} at {row['entry_price']:,.2f}" if pd.notna(row["entry_date"]) else "Next open",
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


def track_tab() -> None:
    """Draw the track record in the current container."""
    with ui.row().classes("items-start justify-between w-full gap-4"):
        with ui.column().classes("gap-0"):
            ui.html("<h2>Track record</h2>", sanitize=False)
            ui.label("Each breakout and main pick from the time the app first found it, bought at the next open.").classes("soft")
        refresh = button("Update returns")
    body = ui.column().classes("w-full gap-0")

    def draw() -> None:
        body.clear()
        try:
            table = database.signals()
        except Exception as e:
            with body:
                empty(f"Could not read the track record: {e}")
            return
        with body:
            for kind in KIND_NAMES:
                _summary(table[table["kind"] == kind], kind)
            _signals(table)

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


def _summary(table: pd.DataFrame, kind: str) -> None:
    with ui.column().classes("ledger-section"):
        name = KIND_NAMES[kind].lower()
        ui.html(f"<h3>{KIND_NAMES[kind]}s against the Nifty 50</h3>", sanitize=False)
        count = len(table)
        if not count:
            empty(f"No {name}s recorded yet. Each run's new {name}s are added here, and the daily "
                  "run measures them as the days pass.")
            return
        so_far = f"{count} {name}{'s' * (count != 1)} so far."
        if count < track.MIN_SIGNALS_TO_JUDGE:
            ui.label(
                f"{so_far} With fewer than {track.MIN_SIGNALS_TO_JUDGE}, the averages below "
                "are mostly luck, so treat them as a record, not a verdict."
            ).classes("soft")
        else:
            ui.label(so_far).classes("soft")
        with ui.element("div").classes("w-full").style(
                "display: grid; grid-template-columns: repeat(auto-fit, minmax(220px, 1fr)); gap: 18px; margin-top: 8px"):
            for row in track.summary(table):
                headline, detail = summary_text(row)
                with ui.column().classes("gap-1"):
                    ui.label(headline).classes("serif").style("font-size: 18px")
                    ui.label(detail).classes("soft")
        ui.label(
            "Returns run from the entry open to the close 5, 20 and 60 sessions later, before costs "
            "and taxes. The Nifty 50 is measured over the same days."
        ).classes("ledger-note")


def _signals(table: pd.DataFrame) -> None:
    if table.empty:
        return
    with ui.column().classes("ledger-section"):
        ui.html("<h3>All signals</h3>", sanitize=False)
        columns = [
            {"name": "symbol", "label": "Stock", "field": "symbol", "align": "left", "sortable": True},
            {"name": "signal", "label": "Signal", "field": "signal", "align": "left", "sortable": True},
            {"name": "signal_date", "label": "Date", "field": "day", "align": "left", "sortable": True,
             ":sort": "(a, b, rowA, rowB) => rowA.signal_date.localeCompare(rowB.signal_date)"},
            {"name": "first_seen", "label": "First seen", "field": "first_seen", "align": "left"},
            {"name": "entry", "label": "Bought", "field": "entry", "align": "left"},
        ] + [{"name": f"r{n}", "label": f"{n} sessions", "field": f"r{n}", "align": "right"} for n in track.HORIZONS]
        ui.label("Each return is the stock / the Nifty 50 over the same days. Click a stock to open it.").classes("soft")
        grid = ui.table(columns=columns, rows=signal_rows(table), row_key="key", pagination=25).props(
            "dense flat dark wrap-cells").classes("w-full cursor-pointer")
        grid.on("rowClick", lambda e: ui.navigate.to(f"/stocks?stock={quote(e.args[1]['symbol'])}"))
