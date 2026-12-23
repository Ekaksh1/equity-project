"""The Backtest page: how the breakout rule did on past prices, after costs."""

from typing import Any

from nicegui import run, ui

from src import backtest, stock_lists, theme
from src.config import get_logger
from src.results import GRID, INK, MUTED
from src.ui import modern_navbar, setup_global_styles

logger = get_logger(__name__)

AHEAD, BEHIND = theme.COLOURS["up"], theme.COLOURS["down"]  # above or below the Nifty 50; bars also sit above or below zero with a signed label
HOLDS = {5: "5 sessions (a week)", 20: "20 sessions (a month)", 60: "60 sessions (a quarter)"}


def year_options(by_year: list[dict[str, Any]]) -> dict[str, Any]:
    """Average gap to the Nifty 50 per year: bars above zero ahead, below zero behind."""
    data = []
    for row in by_year:
        gap = row.get("average_excess")
        value = round(gap * 100, 2) if gap is not None else 0
        data.append({
            "value": value,
            "itemStyle": {"color": AHEAD if value >= 0 else BEHIND,
                          "borderRadius": [4, 4, 0, 0] if value >= 0 else [0, 0, 4, 4]},
            "label": {"formatter": backtest.pct(gap), "position": "top" if value >= 0 else "bottom"},
            "tooltipText": (f"{row['year']}: {row['trades']} trades, average {backtest.pct(row.get('average_net'))} "
                            f"after costs, {backtest.pct(gap)} against the Nifty 50"),
        })
    return {
        "animation": False,
        "grid": {"left": 8, "right": 8, "top": 28, "bottom": 8, "containLabel": True},
        "tooltip": {"trigger": "item", "confine": True, ":formatter": "p => p.data.tooltipText"},
        "xAxis": {"type": "category", "data": [str(r["year"]) for r in by_year], "axisTick": {"show": False},
                  "axisLine": {"lineStyle": {"color": GRID}}, "axisLabel": {"color": MUTED}},
        "yAxis": {"type": "value", "axisLabel": {"color": MUTED, "formatter": "{value}%"},
                  "splitLine": {"lineStyle": {"color": GRID}}},
        "series": [{"type": "bar", "data": data, "barMaxWidth": 32,
                    "label": {"show": True, "color": INK}}],
    }


def trade_rows(report: dict[str, Any]) -> list[dict[str, Any]]:
    return [{
        "key": f"{t['symbol']} {t['entry']}",
        "symbol": t["symbol"].removesuffix(".NS"),
        "entry": t["entry"], "exit": t["exit"],
        "net": backtest.pct(t["net"]), "nifty": backtest.pct(t["nifty"]), "excess": backtest.pct(t["excess"]),
        "net_value": t["net"], "excess_value": t["excess"] if t["excess"] is not None else 0,
    } for t in report["trades"]]


def backtest_page():
    setup_global_styles()
    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()
        with ui.column().classes("main-content w-full p-6"), ui.column().classes("w-full max-w-7xl mx-auto"):
            ui.label("Backtest").classes("text-3xl font-bold text-white")
            ui.label("The Classic Breakout rule on past prices: bought at the next open, after costs, "
                     "against the Nifty 50").classes("text-white/70 mb-4")
            with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
                ui.label("Run").classes("text-xl font-semibold text-gray-900 mb-2")
                chosen = stock_lists.describe(backtest.get_current_csv_file())
                options = {"": f"Chosen list ({chosen.title})" if chosen else "Nifty 100 (no list chosen)"}
                options.update(stock_lists.LISTS)
                with ui.row().classes("items-end gap-4 flex-wrap"):
                    stocks = ui.select(options, value="", label="Stocks").classes("min-w-[220px]")
                    hold = ui.select(HOLDS, value=20, label="Hold each trade").classes("min-w-[220px]")
                    develop = ui.button("Run on 2016-2022", icon="science").classes("modern-button")
                    holdout = ui.button("Run on 2023 onwards", icon="lock_open").props("outline").classes("nav-link")
                ui.label(
                    "Try ideas on 2016-2022 only. 2023 onwards is kept aside for one final check: once you "
                    "have looked at it, changing the rule and looking again no longer tests anything. "
                    "The first run downloads about ten years of prices, which takes a minute."
                ).classes("text-sm text-gray-500 mt-3")
            body = ui.column().classes("w-full")

    def draw() -> None:
        body.clear()
        with body:
            shown = False
            for period, title in (("holdout", "2023 onwards (kept aside)"), ("development", "2016-2022")):
                report = backtest.latest(period)
                if report:
                    _report_card(report, title)
                    shown = True
            if not shown:
                with ui.card().classes("glass-card rounded-2xl p-8 w-full"):
                    ui.label("No backtest yet. Pick the stocks and the holding time, then run it on 2016-2022.").classes(
                        "text-gray-600")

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
            ui.label("Use the kept-aside years?").classes("text-lg font-semibold")
            ui.label(
                "Run this once, when you are done changing the rule on 2016-2022. If the result "
                "makes you change the rule and run it again, the second answer is no longer a fair test."
            ).classes("text-sm text-gray-700")
            if uses:
                ui.label(f"It has already been used {uses} time(s); the report will say so.").classes(
                    "text-sm text-amber-800 mt-2")
            with ui.row().classes("justify-end w-full mt-4 gap-2"):
                ui.button("Cancel", on_click=dialog.close).props("flat")
                ui.button("Run it", on_click=lambda: (dialog.close(), start("holdout"))).classes("modern-button")
        dialog.open()

    develop.on_click(lambda: start("development"))
    holdout.on_click(confirm_holdout)
    draw()


def _stat(headline: str, detail: str) -> None:
    with ui.column().classes("gap-1"):
        ui.label(headline).classes("text-lg font-semibold text-gray-900")
        ui.label(detail).classes("text-sm text-gray-600")


def _report_card(report: dict[str, Any], title: str) -> None:
    s, hold_ = report["summary"], report["buy_and_hold"]
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
        ui.label(f"{title}: {report['universe']}, held {report['settings']['hold']} sessions").classes(
            "text-xl font-semibold text-gray-900")
        ui.label(f"Run {report['at'].replace('T', ' ')[:16]}; {report['from']} to {report['to']}; "
                 f"cost {report['settings']['cost'] * 100:.2f}% each way").classes("text-sm text-gray-500 mb-3")
        ui.label(backtest.verdict(report)).classes("text-gray-900 mb-4")
        if s.get("trades"):
            with ui.grid(columns=4).classes("w-full gap-6"):
                _stat(f"{s['trades']} trades", f"in {s['stocks']} stocks; {backtest.pct(s['won'], sign=False)} made money")
                _stat(f"{backtest.pct(s['average_net'])} a trade",
                      f"after costs (median {backtest.pct(s['median_net'])}); Nifty 50 same days {backtest.pct(s['average_nifty'])}")
                months = (f"ahead in {backtest.pct(s['months_beat_nifty'], sign=False)} of {s['months']} months"
                          if s.get("months") else "")
                _stat(f"{backtest.pct(s['average_excess'])} vs Nifty",
                      f"beat it in {backtest.pct(s['beat_nifty'], sign=False)} of trades; {months}")
                if hold_:
                    _stat(f"{backtest.pct(hold_['per_year'])} a year",
                          f"Nifty 50 buy-and-hold, {backtest.pct(hold_['total'])} in all")
        if report["by_year"]:
            ui.label("Average gap to the Nifty 50, by year of entry").classes("font-semibold text-gray-900 mt-6")
            ui.echart(year_options(report["by_year"])).classes("w-full").style("height: 240px")
        with ui.column().classes("gap-1 mt-4"):
            for note in backtest.caveats(report):
                ui.label(f"• {note}").classes("text-sm text-gray-600")
        if report["trades"]:
            with ui.expansion(f"All {len(report['trades'])} trades").classes("w-full mt-4"):
                columns = [
                    {"name": "symbol", "label": "Stock", "field": "symbol", "align": "left", "sortable": True},
                    {"name": "entry", "label": "Bought", "field": "entry", "align": "left", "sortable": True},
                    {"name": "exit", "label": "Sold", "field": "exit", "align": "left"},
                    {"name": "net", "label": "After costs", "field": "net", "align": "right", "sortable": True,
                     ":sort": "(a, b, rowA, rowB) => rowA.net_value - rowB.net_value"},
                    {"name": "nifty", "label": "Nifty 50", "field": "nifty", "align": "right"},
                    {"name": "excess", "label": "Gap", "field": "excess", "align": "right", "sortable": True,
                     ":sort": "(a, b, rowA, rowB) => rowA.excess_value - rowB.excess_value"},
                ]
                ui.table(columns=columns, rows=trade_rows(report), row_key="key", pagination=25).props(
                    "dense flat").classes("w-full")
