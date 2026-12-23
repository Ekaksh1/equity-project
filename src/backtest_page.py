"""The Backtest tab: how the breakout rule did on past prices, after costs."""

from typing import Any

from nicegui import run, ui

from src import backtest, stock_lists, theme
from src.config import get_logger
from src.results import GRID, INK, MUTED
from src.pages.common import button, empty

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


def backtest_tab() -> None:
    """Draw the backtest controls and the latest reports in the current container."""
    ui.html("<h2>Backtest</h2>", sanitize=False)
    ui.label("The breakout rule on past prices: bought at the next open, after costs, against the Nifty 50.").classes("soft")
    chosen = stock_lists.describe(backtest.get_current_csv_file())
    options = {"": f"Chosen list ({chosen.title})" if chosen else "Nifty 100 (no list chosen)"}
    options.update(stock_lists.LISTS)
    with ui.row().classes("items-center gap-3 flex-wrap w-full").style("margin-top: 10px"):
        stocks = ui.select(options, value="").props("dense dark outlined").classes("min-w-[220px]")
        hold = ui.select(HOLDS, value=20).props("dense dark outlined").classes("min-w-[200px]")
        develop = button("Run on 2016-2022", primary=True)
        holdout = ui.button("Run on 2023 onwards", color=None).props("flat no-caps").classes("ledger-text-btn")
    ui.label(
        "Try ideas on 2016-2022 only. 2023 onwards is kept aside for one final check: once you "
        "have looked at it, changing the rule and looking again no longer tests anything. "
        "The first run downloads about ten years of prices, which takes a minute."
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
                button("Run it", lambda: (dialog.close(), start("holdout")), primary=True)
        dialog.open()

    develop.on_click(lambda: start("development"))
    holdout.on_click(confirm_holdout)
    draw()


def backtest_page() -> None:
    """Old address: the backtest is now a tab on the Performance page."""
    from src.pages.performance import performance_page
    performance_page("backtest")


def _stat(headline: str, detail: str) -> None:
    with ui.column().classes("gap-0"):
        ui.label(headline).classes("serif").style("font-size: 20px")
        ui.label(detail).classes("soft")


def _report(report: dict[str, Any], title: str) -> None:
    s, hold_ = report["summary"], report["buy_and_hold"]
    with ui.column().classes("ledger-section"):
        ui.label(f"{title}: {report['universe']}, held {report['settings']['hold']} sessions").classes("soft")
        ui.html(f"<h2>{backtest.headline(report)}</h2>", sanitize=True)
        ui.label(backtest.verdict(report))
        ui.label(f"Run {report['at'].replace('T', ' ')[:16]}; {report['from']} to {report['to']}; "
                 f"cost {report['settings']['cost'] * 100:.2f}% each way").classes("ledger-note")
        if s.get("trades"):
            with ui.element("div").classes("w-full").style(
                    "display: grid; grid-template-columns: repeat(auto-fit, minmax(190px, 1fr)); gap: 16px; margin: 10px 0"):
                _stat(f"{s['trades']} trades", f"in {s['stocks']} stocks; {backtest.pct(s['won'], sign=False)} made money")
                _stat(f"{backtest.pct(s['average_net'])} a trade",
                      f"after costs (median {backtest.pct(s['median_net'])})")
                _stat(f"{backtest.pct(s['average_nifty'])} Nifty 50",
                      f"over the same days; ahead in {backtest.pct(s['months_beat_nifty'], sign=False)} of {s['months']} months"
                      if s.get("months") else "over the same days")
                if hold_:
                    _stat(f"{backtest.pct(hold_['per_year'])} a year",
                          f"Nifty 50 buy-and-hold, {backtest.pct(hold_['total'])} in all")
        if report["by_year"]:
            ui.html("<h3 style='margin-top:8px'>Ahead of or behind the Nifty 50, by year</h3>", sanitize=False)
            ui.echart(theme.chart(year_options(report["by_year"]))).classes("w-full").style("height: 240px")
        with ui.column().classes("gap-1"):
            for note in backtest.caveats(report):
                ui.label(note).classes("ledger-note")
        if report["trades"]:
            with ui.expansion(f"All {len(report['trades'])} trades").classes("w-full"):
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
                    "dense flat dark").classes("w-full")
