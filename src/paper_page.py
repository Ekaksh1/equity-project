"""The Paper portfolio tab: pretend money trading the main picks by fixed rules."""

from typing import Any

import pandas as pd
from nicegui import ui

from src import paper, theme
from src.config import get_logger
from src.pages.common import cell, empty, row, stock_link, table, text_cell

logger = get_logger(__name__)

RULES = (f"Pretend money only. Buys up to {paper.BUYS_A_DAY} main picks a day at the next open, holds up to {paper.SLOTS} "
         f"stocks, and sells each after {paper.HOLD_SESSIONS} sessions. Costs are taken off; dividends are left out.")


def _day(text: str) -> str:
    return pd.Timestamp(text).strftime("%d %b %y")


def _change(fraction: float) -> None:
    text = paper.percent(fraction)
    with cell("num"):
        ui.label(text).classes("" if text == "0.0%" else "up" if fraction > 0 else "down")


def value_chart(history: list[dict[str, Any]], start_cash: float) -> dict[str, Any]:
    """The portfolio against the same money in the Nifty 50 from its first day."""
    first = next((d["nifty"] for d in history if d["nifty"]), None)
    nifty = [round(start_cash * d["nifty"] / first) if first and d["nifty"] else None for d in history]
    names = ["Paper portfolio", "Nifty 50"]
    series = [
        {"name": name, "type": "line", "data": data, "showSymbol": False, "connectNulls": True,
         "lineStyle": {"width": 2, "color": colour}, "itemStyle": {"color": colour}}
        for name, data, colour in zip(names, ([round(d["value"]) for d in history], nifty),
                                      (theme.CHART_SERIES["price"], theme.CHART_SERIES["sma20"]))
    ]
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": names, "top": 0},
        "grid": {"left": 80, "right": 20, "top": 36, "bottom": 30},
        "xAxis": {"type": "category", "data": [_day(d["day"]) for d in history]},
        "yAxis": {"type": "value", "scale": True},
        "series": series,
    }


def paper_tab() -> None:
    """Draw the paper portfolio in the current container."""
    ui.html("<h2>Paper portfolio</h2>", sanitize=False)
    ui.label(RULES).classes("soft")
    try:
        account, history = paper.account(), paper.days()
        held, sold, ordered = paper.trades("held"), paper.trades("sold"), paper.trades("ordered")
    except Exception as e:
        empty(f"Could not read the paper portfolio: {e}")
        return
    if account is None or not history:
        empty("It starts with the next full analysis that has a main pick.")
        return

    latest = history[-1]
    nifty = paper.nifty_return(history)
    with ui.column().classes("ledger-section gap-1"):
        ui.label(paper.rupees(latest["value"])).classes("serif").style("font-size: 28px")
        against = f" Nifty 50 {paper.percent(nifty)}." if nifty is not None else ""
        ui.label(f"{paper.percent(latest['value'] / account['start_cash'] - 1)} since {_day(account['started_on'])}.{against}")
        ui.label(f"{paper.rupees(latest['cash'])} in cash, {len(held)} of {paper.SLOTS} stocks held. "
                 f"Worst fall from a high: {paper.percent(paper.worst_fall([d['value'] for d in history]))}.").classes("soft")
        if ordered:
            ui.label("Buying at the next open: " + ", ".join(t["symbol"].removesuffix(".NS") for t in ordered))
        if len(history) > 1:
            ui.echart(theme.chart(value_chart(history, account["start_cash"]))).classes("w-full").style("height: 300px")

    with ui.column().classes("ledger-section"):
        ui.html("<h3>Holding</h3>", sanitize=False)
        if held:
            with table([("Stock", ""), ("Bought", ""), ("Shares", "num"), ("Paid", "num"), ("Worth now", "num"), ("Change", "num")]):
                for t in held:
                    with row():
                        with cell():
                            stock_link(t["symbol"], t["name"] or "")
                        text_cell(f"{_day(t['entry_date'])} at {t['entry_price']:,.2f}")
                        text_cell(f"{t['shares']:,g}", "num")
                        text_cell(paper.rupees(t["paid"]), "num")
                        text_cell(paper.rupees(t["shares"] * t["last_price"]), "num")
                        _change(paper.net_return(t))
        else:
            empty("Nothing held yet.")

    with ui.column().classes("ledger-section"):
        ui.html("<h3>Closed trades</h3>", sanitize=False)
        if not sold:
            empty(f"None yet. The first closes {paper.HOLD_SESSIONS} sessions after it is bought, about three months.")
            return
        won = sum(paper.net_return(t) > 0 for t in sold)
        ui.label(f"{won} of {len(sold)} closed trades made money after costs.").classes("soft")
        with table([("Stock", ""), ("Bought", ""), ("Sold", ""), ("Result", "num")]):
            for t in reversed(sold):
                with row():
                    with cell():
                        stock_link(t["symbol"], t["name"] or "")
                    text_cell(f"{_day(t['entry_date'])} at {t['entry_price']:,.2f}")
                    text_cell(f"{_day(t['exit_date'])} at {t['exit_price']:,.2f}{', stopped trading' if t['stopped'] else ''}")
                    _change(paper.net_return(t))
