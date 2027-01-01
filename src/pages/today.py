"""Today: what changed since the last run, stocks near their high, breakouts and the watchlist."""

import html
from datetime import datetime
from typing import Any, Optional

import pandas as pd
from nicegui import ui

from src import autorun, changes, cloud, database, runner, stock_lists, store, theme, track, views
from src.config import get_current_csv_file, get_logger
from src.pages.common import (
    button,
    cell,
    day_label,
    empty,
    money,
    row,
    score_cell,
    stock_link,
    table,
    text_cell,
    watched_symbols,
)
from src.results import load_results
from src.track_page import summary_text

logger = get_logger(__name__)
SCORE_CHANGES_SHOWN = 8
LOG_LINES_SHOWN = 15
STEP_MARKS = {"waiting": "○", "running": "●", "done": "✓", "failed": "✗", "not run": "–"}


def steps_html(state: runner.RunState) -> str:
    """The run's step list: a mark, the step, its status, the time it took and a detail."""
    cells = []
    for status, name, word, took, detail in views.step_rows(state):
        kind = status.replace(" ", "-")
        cells.append("".join(
            f'<span class="{kind}{" mark" if i == 0 else ""}">{html.escape(text)}</span>'
            for i, text in enumerate((STEP_MARKS.get(status, ""), name, word, took, detail))))
    return f'<div class="run-steps">{"".join(cells)}</div>' if cells else ""


def log_html(state: runner.RunState) -> str:
    lines = []
    for line in state.log[-LOG_LINES_SHOWN:]:
        kind = {"WARNING": "warn", "ERROR": "error", "CRITICAL": "error"}.get(line.level, "")
        lines.append(f'<span class="{kind}">{html.escape(views.log_line_text(line))}</span>')
    return f'<pre class="run-log">{chr(10).join(lines) or "Nothing logged yet."}</pre>'


def _load() -> dict[str, Any]:
    """Everything the page shows, read once when it opens. A missing piece becomes empty."""
    data: dict[str, Any] = {"df": pd.DataFrame(), "watchlist": pd.DataFrame(columns=["symbol", "note"]),
                            "changes": None, "finished": 0, "last_run": None, "signals": pd.DataFrame()}
    if store.has_results():
        try:
            data["df"], _ = load_results()
        except Exception as e:
            logger.warning(f"Could not read results: {e}")
    for key, read in (("watchlist", database.watchlist), ("changes", changes.latest_changes),
                      ("signals", database.signals)):
        try:
            data[key] = read()
        except Exception as e:
            logger.warning(f"Could not read {key}: {e}")
    try:
        data["finished"] = len(database.finished_runs(limit=2))
        runs = database.recent_runs(limit=1)
        data["last_run"] = None if runs.empty else runs.iloc[0].to_dict()
    except Exception as e:
        logger.warning(f"Could not read run history: {e}")
    try:
        data["schedule"] = autorun.status()
    except Exception as e:
        logger.warning(f"Could not read the daily run: {e}")
        data["schedule"] = {"installed": False, "next_run": None}
    data["list"] = stock_lists.describe(get_current_csv_file())
    return data


def today_page() -> None:
    data = _load()
    watched = watched_symbols()
    with theme.page("today"):
        _run_line(data)
        cloud_problem = cloud.problem()
        if cloud_problem:
            ui.label(cloud_problem).classes("down")
        state = views.today_state(data["list"] is not None, not data["df"].empty, data["finished"])
        with ui.element("div").classes("ledger-cols today-cols"):
            with ui.column().classes("ledger-body"):
                if state == "no_list":
                    ui.html("<h2>Pick a stock list to start</h2>", sanitize=False)
                    ui.label("Choose an index such as the Nifty 50 on the Settings page, then run the analysis.").classes("soft")
                    button("Choose a stock list", lambda: ui.navigate.to("/settings"))
                elif state == "no_results":
                    ui.html("<h2>No results yet</h2>", sanitize=False)
                    ui.label(f"Press Run now to analyse {data['list'].title}. It takes a few minutes.").classes("soft")
                else:
                    _since_last_run(data, watched)
            with ui.column().classes("ledger-side"):
                _watching(data)
                _track_record(data["signals"])


def _start_run() -> None:
    """Start a full analysis of the chosen list, as Run now does."""
    csv = get_current_csv_file()
    if csv is None:
        ui.notify("Pick a stock list on the Settings page first.", color="negative")
        return
    if not runner.start(None, csv):
        ui.notify("An analysis is already running.", color="warning")


def _run_line(data: dict[str, Any]) -> None:
    schedule = data["schedule"]
    list_name = data["list"].title if data["list"] else ""
    with ui.element("div").classes("ledger-line"):
        line = ui.label()
        ui.element("span").style("margin-left: auto")
        run_now = button("Run now", primary=True)
    bar = ui.linear_progress(value=0, show_value=False).props("size=3px").classes("w-full")
    error = ui.label().classes("down")
    steps = ui.html("", sanitize=False).classes("w-full")
    log_box = ui.expansion("Log").classes("w-full")
    with log_box:
        log = ui.html("", sanitize=False).classes("w-full")
    seen = {"busy": False, "steps": None, "log": None}

    def start() -> None:
        _start_run()
        refresh()

    def refresh() -> None:
        if line.is_deleted:
            return
        state = runner.get_state()
        since = views.daily_run_since()
        text, enabled = views.run_line(state, data["last_run"], list_name, schedule.get("installed", False),
                                       schedule.get("next_run"), since, datetime.now())
        line.set_text(text)
        run_now.set_enabled(enabled and data["list"] is not None)
        bar.set_visibility(state.running)
        bar.set_value(state.done / state.total if state.running and state.total else 0)
        error.set_visibility(bool(state.error) and not state.running)
        error.set_text(f"The last run failed: {state.error}" if state.error else "")
        shown = steps_html(state)
        if shown != seen["steps"]:
            steps.set_content(shown)
            seen["steps"] = shown
        visible = views.show_steps(state, datetime.now())
        steps.set_visibility(visible)
        log_box.set_visibility(visible)
        logged = log_html(state)
        if logged != seen["log"]:
            log.set_content(logged)
            seen["log"] = logged
        busy = state.running or since is not None
        if seen["busy"] and not busy:
            ui.navigate.reload()  # show the new results
        seen["busy"] = busy

    run_now.on_click(start)
    refresh()
    ui.timer(1.0, refresh)


def _since_last_run(data: dict[str, Any], watched: set[str]) -> None:
    found: Optional[changes.RunChanges] = data["changes"]
    ui.html("<h2>Since the last run</h2>", sanitize=False)
    if found is not None:
        ui.label(views.change_summary(found, watched)).classes("soft")

    _picks(data["df"], watched)
    with ui.expansion("More: near the high and breakouts").classes("w-full"):
        _more(data, watched)
    _later(data, watched)


def _picks(df: pd.DataFrame, watched: set[str]) -> None:
    picks = views.today_picks(df, watched)
    with ui.column().classes("ledger-section"):
        ui.html("<h3>Picks today</h3>", sanitize=False)
        total = picks["total"]
        if not total:
            empty("Nothing passes today: no stock has an F-Score of 8 or more near its 52-week high.")
            return
        shown = len(picks["rows"])
        count = "1 stock passes" if total == 1 else f"{total} stocks pass"
        ui.label(f"{count}: F-Score 8 or more, within 10% of the 52-week high"
                 + (f". Showing the {shown} closest to their high." if shown < total else ".")
                 + " Ideas to look into, not buy signals.").classes("soft")
        with table([("Stock", ""), ("F-Score", ""), ("Price", "num"), ("Day", "num"), ("From high", "num")]):
            for r in picks["rows"]:
                with row():
                    with cell():
                        stock_link(r["symbol"], r["name"], watched)
                    with cell():
                        score_cell(r["score"])
                    text_cell(money(r["price"], r["symbol"], r["currency"]), "num")
                    with cell("num"):
                        day_label(r["day"])
                    text_cell(f"{r['below']:.1f}% below", "num")


def _more(data: dict[str, Any], watched: set[str]) -> None:
    found: Optional[changes.RunChanges] = data["changes"]
    near = views.near_high_rows(data["df"])
    if near:
        with ui.column().classes("ledger-section"):
            ui.html("<h3>Near the 52-week high</h3>", sanitize=False)
            ui.label("Within 10% of the year's highest price, closest first. In Indian studies this "
                     "beat plain momentum.").classes("soft")
            with table([("Stock", ""), ("F-Score", ""), ("Price", "num"), ("From high", "num")]):
                for r in near:
                    with row():
                        with cell():
                            stock_link(r["symbol"], r["name"], watched)
                        with cell():
                            score_cell(r["score"])
                        text_cell(money(r["price"], r["symbol"], r["currency"]), "num")
                        text_cell(f"{r['below']:.1f}% below", "num")

    with ui.column().classes("ledger-section"):
        ui.html("<h3>Breakouts today</h3>", sanitize=False)
        ui.label("Not a buy signal: from 2016 to 2022, breakouts did no better than the average stock "
                 "over the next 20 sessions.").classes("soft")
        rows = views.breakouts_today(data["df"], found)
        rows.sort(key=lambda r: r["symbol"] not in watched)  # stable: watched first, then by F-Score
        if not rows:
            empty("No breakouts in the latest run.")
        else:
            with table([("Stock", ""), ("F-Score", ""), ("Price", "num"), ("Day", "num"), ("Since", ""), ("", "")]):
                for r in rows:
                    with row():
                        with cell():
                            stock_link(r["symbol"], r["name"], watched)
                        with cell():
                            score_cell(r["score"])
                        text_cell(money(r["price"], r["symbol"], r["currency"]), "num")
                        with cell("num"):
                            day_label(r["day"])
                        text_cell(r["date"])
                        with cell():
                            if r["new"]:
                                ui.label("New").style(f"color: {theme.COLOURS['accent']}; font-weight: 600")
        if found and found.ended_breakouts:
            with ui.row().classes("items-baseline gap-2 flex-wrap"):
                ui.label("Ended:").classes("soft")
                for stock in sorted(found.ended_breakouts, key=lambda s: s.symbol not in watched):
                    stock_link(stock.symbol, stock.name, watched)


def _later(data: dict[str, Any], watched: set[str]) -> None:
    found: Optional[changes.RunChanges] = data["changes"]
    sections = views.later_sections(found)
    ordered = views.ordered_score_changes(found, watched, hidden=views.thin_symbols(data["df"])) if found else []
    if "score_changes" in sections and ordered:
        with ui.column().classes("ledger-section"):
            ui.html("<h3>Biggest F-Score changes</h3>", sanitize=False)
            _score_table(ordered[:SCORE_CHANGES_SHOWN], watched)
            if len(ordered) > SCORE_CHANGES_SHOWN:
                with ui.expansion(f"All {len(ordered)} F-Score changes").classes("w-full"):
                    _score_table(ordered[SCORE_CHANGES_SHOWN:], watched)
    if {"added", "removed", "not_fetched"} & set(sections):
        with ui.column().classes("ledger-section"):
            for title, stocks, links in (("added", found.added, True), ("removed", found.removed, False)):
                if title in sections:
                    with ui.expansion(f"{len(stocks)} {'stock' if len(stocks) == 1 else 'stocks'} {title}").classes("w-full"):
                        with ui.row().classes("gap-3 flex-wrap"):
                            for stock in stocks:
                                if links:
                                    stock_link(stock.symbol, stock.name, watched)
                                else:  # no longer in the results, so there is nothing to open
                                    ui.label(stock.name or stock.symbol)
            if "not_fetched" in sections:
                with ui.expansion(f"Could not fetch {len(found.not_fetched)} in the latest run").classes("w-full"):
                    for symbol, reason in found.not_fetched.items():
                        ui.label(f"{symbol}: {reason}").classes("soft")
                    with ui.row().classes("items-center gap-3 flex-wrap"):
                        button("Try these again", on_click=_start_run)
                        ui.label("Runs the analysis again. Saved data is reused, so mostly these stocks "
                                 "are downloaded.").classes("ledger-note")


def _score_table(items: list, watched: set[str]) -> None:
    with table([("Stock", ""), ("F-Score", ""), ("Why", "")]):
        for change in items:
            with row():
                with cell():
                    stock_link(change.symbol, change.name, watched)
                before = "none" if change.before is None else f"{change.before:g}"
                after = "none" if change.after is None else f"{change.after:g}"
                text_cell(f"{before} to {after}")
                with cell():
                    if change.crossed:
                        ui.label(f"Breakout scan: {change.crossed}")
                    for signal, was, now in change.flipped:
                        ui.label(f"{signal}: {was} to {now}").classes("ledger-note")
                    if change.after is None or not change.flipped:
                        ui.label(change.status).classes("ledger-note")


def _watching(data: dict[str, Any]) -> None:
    ui.html("<h2>Watching</h2>", sanitize=False)
    rows = views.watch_rows(data["watchlist"], data["df"])
    if not rows:
        empty("Open a stock on the Stocks page and press Watch to keep it here, with a note of why.")
        return
    for r in rows:
        with ui.row().classes("w-full justify-between items-start no-wrap gap-3").style(
                f"padding: 6px 0; border-bottom: 1px solid {theme.COLOURS['rule']}"):
            with ui.column().classes("gap-0").style("min-width: 0"):
                if r["missing"]:
                    ui.label(r["symbol"])
                    ui.label("No longer on the list").classes("ledger-note")
                else:
                    stock_link(r["symbol"], r["name"])
                if r["note"]:
                    ui.label(r["note"]).classes("ledger-note")
                if r["weak"]:
                    ui.label(views.WEAK_WARNING).classes("down")
                if r["distress"]:
                    ui.label(r["distress"]).classes("down")
                if r["pledge"]:
                    ui.label(r["pledge"]).classes("down")
            if not r["missing"]:
                with ui.column().classes("gap-0 items-end"):
                    ui.label(money(r["price"], r["symbol"], r["currency"]))
                    day_label(r["day"])
                    if r["score_text"]:
                        ui.label(r["score_text"]).classes("soft")


def _track_record(signals: pd.DataFrame) -> None:
    signals = signals[signals["kind"] == database.BREAKOUT] if not signals.empty else signals
    ui.html("<h3 style='margin-top:18px'>Breakouts so far</h3>", sanitize=False)
    rows = [r for r in track.summary(signals) if r["horizon"] == 20] if not signals.empty else []
    if not rows or not rows[0]["count"]:
        recorded = len(signals)
        empty(f"{recorded} recorded, none measured yet. Each breakout is measured 5, 20 and 60 sessions after."
              if recorded else "None recorded yet. Each breakout is measured 5, 20 and 60 sessions after.")
    else:
        headline, detail = summary_text(rows[0])
        ui.label(headline)
        ui.label(detail).classes("soft")
    ui.link("See the track record", "/performance").classes("soft")
