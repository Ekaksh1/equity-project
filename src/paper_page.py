"""The Paper portfolio tab: pretend portfolios trading by fixed rules, side by side."""

from typing import Any, Optional

import pandas as pd
from nicegui import ui

from src import paper, theme
from src.config import get_logger
from src.pages.common import cell, empty, row, stock_link, table, text_cell

logger = get_logger(__name__)

RULES = (f"Pretend money only. Four portfolios each start with {paper.rupees(paper.SHOWN_START)}, buy up "
         f"to {paper.BUYS_A_DAY} a day at the next open, hold up to {paper.SLOTS} stocks, and sell each after "
         f"{paper.HOLD_SESSIONS} sessions. Costs are taken off; dividends are left out.")
SCALE = (f"Amounts are scaled down. The trades really use {paper.rupees(paper.START_CASH)}, because {paper.rupees(paper.SHOWN_START)} "
         f"could not buy whole shares of {paper.SLOTS} stocks, and the flat selling fee would take much more of it.")
RISKY = "Skips stocks with a weak balance sheet warning, a high promoter pledge, or an F-Score of 0 to 3 (since 30 Dec 26)."
OWN_RULES = {
    paper.OPENING: "Buys the best-ranked main picks, whichever way their price is heading.",
    paper.UPTREND: (f"Buys only main picks whose price is trending up, and sells one that falls {paper.UPTREND.stop:.0%} below what "
                    "it paid. A price that opens lower still is sold at that lower price."),
    paper.MODEL: ("Buys the Nifty 500 stocks a formula likes best among those trending up, main picks or not, with the same "
                  f"{paper.MODEL.stop:.0%} limit. The formula learned from 2016-2022 prices and did well on 2023-2026. It cannot "
                  "warn of sudden falls."),
    paper.BOTH: ("Buys a stock only when it is a main pick and one of the formula's favourites too, with the same "
                 f"{paper.BOTH.stop:.0%} limit. Few stocks pass both, so it can hold mostly cash for weeks. This mix has not been "
                 "tested on past prices."),
}

COLOURS = {paper.OPENING.title: theme.CHART_SERIES["price"], paper.UPTREND.title: theme.CHART_SERIES["sma50"],
           paper.MODEL.title: "#B07CE8", paper.BOTH.title: "#F2E05B", "Nifty 50": theme.CHART_SERIES["sma20"]}


def _day(text: str) -> str:
    return pd.Timestamp(text).strftime("%d %b %y")


def _change(fraction: float) -> None:
    text = paper.percent(fraction)
    with cell("num"):
        ui.label(text).classes("" if text == "0.0%" else "up" if fraction > 0 else "down")


def value_chart(histories: dict[str, list[dict[str, Any]]], starts: dict[str, float]) -> dict[str, Any]:
    """Each portfolio by day from SHOWN_START, against the same money in the Nifty 50 from the first day."""
    nifty_by_day = {d["day"]: d["nifty"] for history in histories.values() for d in history if d["nifty"]}
    all_days = sorted({d["day"] for history in histories.values() for d in history})
    first = next((nifty_by_day[d] for d in all_days if d in nifty_by_day), None)
    lines = {}
    for title, history in histories.items():
        values = {d["day"]: round(d["value"] * paper.SHOWN_START / starts[title], 2) for d in history}
        lines[title] = [values.get(d) for d in all_days]
    lines["Nifty 50"] = [round(paper.SHOWN_START * nifty_by_day[d] / first, 2) if first and d in nifty_by_day else None for d in all_days]
    names = list(lines)
    series = [
        {"name": name, "type": "line", "data": data, "showSymbol": False, "connectNulls": True,
         "lineStyle": {"width": 2, "color": colour}, "itemStyle": {"color": colour}}
        for name, data in lines.items() for colour in [COLOURS[name]]
    ]
    return {
        "tooltip": {"trigger": "axis"},
        "legend": {"data": names, "top": 0, "type": "scroll"},
        "grid": {"left": 80, "right": 20, "top": 36, "bottom": 30},
        "xAxis": {"type": "category", "data": [_day(d) for d in all_days]},
        "yAxis": {"type": "value", "scale": True},
        "series": series,
    }


def paper_tab() -> None:
    """Draw the paper portfolios in the current container."""
    ui.html("<h2>Paper portfolio</h2>", sanitize=False)
    ui.label(RULES).classes("soft")
    ui.label(SCALE).classes("soft")
    try:
        accounts = {rules: paper.account(rules) for rules in paper.PORTFOLIOS}
        histories = {rules: paper.days(rules) for rules in paper.PORTFOLIOS}
    except Exception as e:
        empty(f"Could not read the paper portfolio: {e}")
        return
    started = {rules.title: history for rules, history in histories.items() if history}
    if not started:
        empty("It starts with the next full analysis that has a main pick.")
        return
    if len(max(started.values(), key=len)) > 1:
        starts = {rules.title: account["start_cash"] for rules, account in accounts.items() if account}
        ui.echart(theme.chart(value_chart(started, starts))).classes("w-full").style("height: 300px")
    for rules in paper.PORTFOLIOS:
        _portfolio(rules, accounts[rules], histories[rules])


def _portfolio(rules: paper.Rules, account: Optional[dict[str, Any]], history: list[dict[str, Any]]) -> None:
    with ui.column().classes("ledger-section gap-1"):
        ui.html(f"<h2>{rules.title}</h2>", sanitize=False)
        ui.label(OWN_RULES[rules] + (f" {RISKY}" if rules.skip_risky else "")).classes("soft")
        if account is None or not history:
            needs = "where both agree on a stock" if rules.picks_only else "that has a favourite" if rules.model else "that has a main pick"
            empty(f"It starts with the next full analysis {needs}.")
            return
        held, sold, ordered = (paper.trades(status, rules) for status in ("held", "sold", "ordered"))
        latest, nifty = history[-1], paper.nifty_return(history)
        ui.label(paper.shown(latest["value"], account["start_cash"])).classes("serif").style("font-size: 28px")
        against = f" Nifty 50 {paper.percent(nifty)}." if nifty is not None else ""
        ui.label(f"{paper.percent(latest['value'] / account['start_cash'] - 1)} since {_day(account['started_on'])}.{against}")
        ui.label(f"{paper.shown(latest['cash'], account['start_cash'])} in cash, {len(held)} of {paper.SLOTS} stocks held. "
                 f"Worst fall from a high: {paper.percent(paper.worst_fall([d['value'] for d in history]))}.").classes("soft")
        if ordered:
            ui.label("Buying at the next open: " + ", ".join(t["symbol"].removesuffix(".NS") for t in ordered))
        ui.html("<h3>Holding</h3>", sanitize=False)
        _holding(held, account["start_cash"])
        ui.html("<h3>Closed trades</h3>", sanitize=False)
        _closed(sold)


def _holding(held: list[dict[str, Any]], start_cash: float) -> None:
    if not held:
        empty("Nothing held yet.")
        return
    with table([("Stock", ""), ("Bought", ""), ("Paid", "num"), ("Worth now", "num"), ("Change", "num")]):
        for t in held:
            with row():
                with cell():
                    stock_link(t["symbol"], t["name"] or "")
                text_cell(f"{_day(t['entry_date'])} at {t['entry_price']:,.2f}")
                text_cell(paper.shown(t["paid"], start_cash), "num")
                text_cell(paper.shown(t["shares"] * t["last_price"], start_cash), "num")
                _change(paper.net_return(t))


def _closed(sold: list[dict[str, Any]]) -> None:
    if not sold:
        empty(f"None yet. Each stock is sold after {paper.HOLD_SESSIONS} sessions, about three months.")
        return
    won = sum(paper.net_return(t) > 0 for t in sold)
    ui.label(f"{won} of {len(sold)} closed trades made money after costs.").classes("soft")
    with table([("Stock", ""), ("Bought", ""), ("Sold", ""), ("Result", "num")]):
        for t in reversed(sold):
            with row():
                with cell():
                    stock_link(t["symbol"], t["name"] or "")
                text_cell(f"{_day(t['entry_date'])} at {t['entry_price']:,.2f}")
                text_cell(f"{_day(t['exit_date'])} at {t['exit_price']:,.2f}{paper.ending(t)}")
                _change(paper.net_return(t))
