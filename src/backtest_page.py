"""The Backtest tab: how the price signals did on past prices, after costs."""

import html
from typing import Any, Optional

from nicegui import run, ui

from src import backtest, stock_lists
from src.config import get_logger
from src.pages.common import button, close_then, empty, row, table, text_cell

logger = get_logger(__name__)

TRADES_SHOWN = 200  # per signal; the Nifty 500 makes thousands
HOLDS = {5: "5 sessions (a week)", 20: "20 sessions (a month)", 60: "60 sessions (a quarter)"}


def trade_rows(signal: dict[str, Any]) -> list[dict[str, Any]]:
    """The signal's latest trades, newest first."""
    return [{
        "key": f"{t['symbol']} {t['entry']}",
        "symbol": t["symbol"].removesuffix(".NS"),
        "entry": t["entry"], "exit": t["exit"],
        "net": backtest.pct(t["net"]), "nifty": backtest.pct(t["nifty"]),
        "average": backtest.pct(t["average_stock"]), "edge": backtest.pct(t["edge"]),
        "net_value": t["net"], "edge_value": t["edge"] if t["edge"] is not None else 0,
    } for t in sorted(signal["trades"], key=lambda t: t["entry"], reverse=True)[:TRADES_SHOWN]]


def backtest_tab() -> None:
    """Draw the backtest controls and the latest reports in the current container."""
    ui.html("<h2>Backtest</h2>", sanitize=False)
    ui.label("Price signals on past prices: bought at the next open, after costs, against the average stock and the Nifty 50.").classes("soft")
    chosen = stock_lists.describe(backtest.get_current_csv_file())
    options = {"": f"Chosen list ({chosen.title})" if chosen else "Nifty 500 (no list chosen)"}
    options.update(stock_lists.LISTS)
    with ui.row().classes("items-center gap-3 flex-wrap w-full").style("margin-top: 10px"):
        stocks = ui.select(options, value=backtest.DEFAULT_LIST).props("dense dark outlined").classes("min-w-[220px]")
        hold = ui.select(HOLDS, value=20).props("dense dark outlined").classes("min-w-[200px]")
        develop = button("Run on 2016-2022", primary=True)
        holdout = ui.button("Run on 2023 onwards", color=None).props("flat no-caps").classes("ledger-text-btn")
    ui.label(
        "Try ideas on 2016-2022 only. 2023 onwards is kept aside for one final check: once you "
        "have looked at it, changing the rule and looking again no longer tests anything. "
        "The first run each day downloads about ten years of prices, which takes a few minutes for the Nifty 500."
    ).classes("ledger-note")
    body = ui.column().classes("w-full gap-0")

    def draw() -> None:
        body.clear()
        with body:
            shown = False
            for period, title in (("holdout", "2023 onwards (kept aside)"), ("development", "2016-2022")):
                report = backtest.latest(period)
                if report:
                    _report(report, title)
                    shown = True
            if not shown:
                with ui.column().classes("ledger-section"):
                    empty("No backtest yet. Pick the stocks and the holding time, then run it on 2016-2022.")

    async def start(period: str) -> None:
        develop.disable()
        holdout.disable()
        note = ui.notification("Running the backtest...", spinner=True, timeout=None)
        try:
            await run.io_bound(backtest.run, period, backtest.Settings(hold=int(hold.value)), stocks.value or None)
            message, kind, timeout = "Backtest finished", "positive", 3
        except Exception as e:
            logger.exception("Backtest failed")
            message, kind, timeout = f"Backtest failed: {e}", "negative", 10
        if body.is_deleted:
            return  # you left the page; the report is saved and shows next time
        note.message, note.spinner, note.type, note.timeout = message, False, kind, timeout
        develop.enable()
        holdout.enable()
        draw()

    def confirm_holdout() -> None:
        uses = sum(1 for entry in backtest.read_log() if entry["period"] == "holdout")
        with ui.dialog() as dialog, ui.card().classes("p-6 max-w-lg"):
            ui.html("<h3>Use the kept-aside years?</h3>", sanitize=False)
            ui.label(
                "Run this once, when you are done changing the rule on 2016-2022. If the result "
                "makes you change the rule and run it again, the second answer is no longer a fair test."
            )
            if uses:
                ui.label(f"It has already been used {uses} time(s); the report will say so.").classes("down")
            with ui.row().classes("justify-end w-full gap-2").style("margin-top: 12px"):
                ui.button("Cancel", on_click=dialog.close, color=None).props("flat no-caps").classes("ledger-text-btn")
                button("Run it", close_then(dialog, lambda: start("holdout")), primary=True)
        dialog.open()

    develop.on_click(lambda: start("development"))
    holdout.on_click(confirm_holdout)
    draw()


def _report(report: dict[str, Any], title: str) -> None:
    hold = report["buy_and_hold"]
    with ui.column().classes("ledger-section"):
        ui.label(f"{title}: {report['universe']}, held {report['settings']['hold']} sessions").classes("soft")
        ui.html(f"<h2>{html.escape(backtest.headline(report))}</h2>", sanitize=False)
        _comparison(report["signals"])
        ui.label("t shows how far a gap stands out from month-to-month swings: 2 or more is unlikely to be luck.").classes("ledger-note")
        for signal in report["signals"]:
            if signal.get("note"):
                ui.label(signal["note"]).classes("ledger-note")
            elif "basket_swing" in signal["summary"]:
                ui.label(basket_note(signal)).classes("ledger-note")
        ui.html("<h3 style='margin-top:8px'>Against the average stock, by year</h3>", sanitize=False)
        _years(report["signals"])
        with ui.column().classes("gap-1"):
            if hold:
                ui.label(f"Nifty 50 buy-and-hold over the whole period: {backtest.pct(hold['per_year'])} a year, "
                         f"{backtest.pct(hold['total'])} in all.").classes("ledger-note")
            ui.label(f"Run {report['at'].replace('T', ' ')[:16]}; {report['from']} to {report['to']}; "
                     f"cost {report['settings']['cost'] * 100:.2f}% each way; stocks trading under "
                     f"\u20b9{report['settings']['volume_floor'] / 1e7:g} crore a day at the time are skipped.").classes("ledger-note")
            for note in backtest.caveats(report):
                ui.label(note).classes("ledger-note")
        for signal in report["signals"]:
            if signal["trades"]:
                _trades(signal)


def basket_note(signal: dict[str, Any]) -> str:
    """The calm basket is held a month at a time, and its case is smoother returns, so say both."""
    s = signal["summary"]
    return (f"{signal['title']}: the calmest fifth, held a month at a time. "
            f"It swung {backtest.pct(s.get('basket_swing'), sign=False)} a year against "
            f"{backtest.pct(s.get('average_swing'), sign=False)} for the average stock; its worst fall was "
            f"{backtest.pct(s.get('basket_worst_fall'))} against {backtest.pct(s.get('average_worst_fall'))}.")


def _tone(value: Optional[float]) -> str:
    return "num" if value is None else "num up" if value > 0 else "num down"


def _comparison(signals: list[dict[str, Any]]) -> None:
    headers = [("Signal", ""), ("Trades", "num"), ("A trade, after costs", "num"), ("Gap to average stock", "num"),
               ("t", "num"), ("Gap to Nifty 50", "num"), ("Against the average stock", "")]
    with ui.element("div").classes("w-full overflow-x-auto"), table(headers):
        for signal in signals:
            s = signal["summary"]
            with row():
                text_cell(signal["title"])
                text_cell(s["trades"], "num")
                text_cell(backtest.pct(s.get("average_net")), "num")
                text_cell(backtest.pct(s.get("average_edge")), _tone(s.get("average_edge")))
                text_cell(backtest.t_text(s.get("t_edge")), "num")
                text_cell(backtest.pct(s.get("average_excess")), _tone(s.get("average_excess")))
                text_cell(backtest.verdict(s))


def _years(signals: list[dict[str, Any]]) -> None:
    by_year = {signal["key"]: {y["year"]: y for y in signal["by_year"]} for signal in signals}
    with ui.element("div").classes("w-full overflow-x-auto"), \
            table([("Year", "")] + [(signal["title"], "num") for signal in signals]):
        for year in sorted({year for years in by_year.values() for year in years}):
            with row():
                text_cell(year)
                for signal in signals:
                    found = by_year[signal["key"]].get(year)
                    edge = found.get("average_edge") if found else None
                    text_cell(f"{backtest.pct(edge)} ({found['trades']})" if found else "No trades", _tone(edge))


def _trades(signal: dict[str, Any]) -> None:
    count = len(signal["trades"])
    title = f"{signal['title']}: " + (f"latest {TRADES_SHOWN} of {count} trades" if count > TRADES_SHOWN else f"all {count} trades")
    with ui.expansion(title).classes("w-full"):
        columns = [
            {"name": "symbol", "label": "Stock", "field": "symbol", "align": "left", "sortable": True},
            {"name": "entry", "label": "Bought", "field": "entry", "align": "left", "sortable": True},
            {"name": "exit", "label": "Sold", "field": "exit", "align": "left"},
            {"name": "net", "label": "After costs", "field": "net", "align": "right", "sortable": True,
             ":sort": "(a, b, rowA, rowB) => rowA.net_value - rowB.net_value"},
            {"name": "average", "label": "Average stock", "field": "average", "align": "right"},
            {"name": "edge", "label": "Gap", "field": "edge", "align": "right", "sortable": True,
             ":sort": "(a, b, rowA, rowB) => rowA.edge_value - rowB.edge_value"},
            {"name": "nifty", "label": "Nifty 50", "field": "nifty", "align": "right"},
        ]
        ui.table(columns=columns, rows=trade_rows(signal), row_key="key", pagination=25).props(
            "dense flat dark").classes("w-full")
