from datetime import datetime
from io import BytesIO
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import pandas as pd
from nicegui import run as background
from nicegui import ui
from nicegui.events import UploadEventArguments

from src import autorun, changes, data_check, database, history, runner, stock_lists
from src.config import (
    F1_THRESHOLD,
    F_SCORE_STATUS_COLUMN,
    FILE_DIR,
    LOG_FILE_PATH,
    PROCESS_DATA_FILE_PATH,
    get_current_csv_file,
    set_uploaded_file_path,
)
from src.results import (
    bar_options,
    download_frame,
    load_results,
    watchlist_rows,
    score_distribution,
    sector_counts,
    signal_pass_counts,
)
from src.utils import (
    ensure_directory,
    normalize_stock_symbol,
    safe_read_csv,
    safe_read_excel,
    safe_write_csv,
    sanitize_filename,
    validate_csv_structure,
    validate_stock_symbol,
)


# ==================== DESIGN SYSTEM ====================

def setup_global_styles():
    """Set up modern design system with CSS variables and global styles"""
    ui.add_head_html("""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

        :root {
            --primary: #6366f1;
            --primary-dark: #4f46e5;
            --primary-light: #818cf8;
            --secondary: #0ea5e9;
            --accent: #f59e0b;
            --success: #10b981;
            --warning: #f59e0b;
            --danger: #ef4444;
            --background: #f8fafc;
            --surface: #ffffff;
            --surface-elevated: #ffffff;
            --text-primary: #0f172a;
            --text-secondary: #475569;
            --text-muted: #94a3b8;
            --border: #e2e8f0;
            --border-light: #f1f5f9;
            --shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
            --shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
            --shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
            --shadow-xl: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04);
            --radius-sm: 0.375rem;
            --radius-md: 0.5rem;
            --radius-lg: 0.75rem;
            --radius-xl: 1rem;
            --radius-2xl: 1.5rem;
        }

        /* Set on body only: a rule on every element would override the icon font. */
        body {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            margin: 0;
            padding: 0;
        }

        .glass-card {
            background: rgba(255, 255, 255, 0.95);
            backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.2);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
        }

        .gradient-text {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .modern-button {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border: none;
            border-radius: var(--radius-lg);
            color: white;
            font-weight: 600;
            padding: 0.75rem 1.5rem;
            transition: all 0.3s ease;
            box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
        }

        .modern-button:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(102, 126, 234, 0.6);
        }

        .modern-button:active {
            transform: translateY(0);
        }

        .stat-card {
            background: white;
            border-radius: var(--radius-xl);
            padding: 1.5rem;
            box-shadow: var(--shadow-lg);
            transition: all 0.3s ease;
            border: 1px solid var(--border-light);
        }

        .stat-card:hover {
            transform: translateY(-4px);
            box-shadow: var(--shadow-xl);
        }

        .icon-button {
            width: 48px;
            height: 48px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            transition: all 0.3s ease;
        }

        .icon-button:hover {
            transform: scale(1.1);
        }

        .nav-link {
            color: var(--text-secondary);
            font-weight: 500;
            padding: 0.5rem 1rem;
            border-radius: var(--radius-md);
            transition: all 0.2s ease;
        }

        .nav-link:hover {
            color: var(--primary);
            background: rgba(99, 102, 241, 0.1);
        }

        .nav-link.active {
            color: var(--primary);
            background: rgba(99, 102, 241, 0.1);
        }

        .data-table {
            border-radius: var(--radius-lg);
            overflow: hidden;
            box-shadow: var(--shadow-md);
        }

        .input-field {
            border: 2px solid var(--border);
            border-radius: var(--radius-md);
            padding: 0.75rem 1rem;
            transition: all 0.2s ease;
            background: white;
        }

        .input-field:focus {
            border-color: var(--primary);
            outline: none;
            box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
        }

        .loading-spinner {
            border: 3px solid var(--border-light);
            border-top: 3px solid var(--primary);
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
        }

        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }

        .fade-in {
            animation: fadeIn 0.5s ease-in;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
    </style>
    """)


# ==================== COMPONENTS ====================

def modern_navbar():
    """Create a modern, glassmorphism navigation bar"""
    ui.add_head_html("""
    <style>
        .modern-navbar {
            background: rgba(255, 255, 255, 0.9);
            backdrop-filter: blur(20px);
            border-bottom: 1px solid rgba(255, 255, 255, 0.2);
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            z-index: 1000;
            height: 72px;
        }

        .navbar-content {
            max-width: 1400px;
            margin: 0 auto;
            padding: 0 2rem;
            height: 100%;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .navbar-brand {
            font-size: 1.5rem;
            font-weight: 700;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .navbar-links {
            display: flex;
            gap: 0.5rem;
        }

        .main-content {
            padding-top: 88px;
            min-height: 100vh;
        }
    </style>
    """)

    with ui.row().classes("modern-navbar w-full"):
        with ui.row().classes("navbar-content w-full"):
            ui.label("EquityFlow").classes("navbar-brand cursor-pointer").on("click", lambda: ui.navigate.to("/"))
            with ui.row().classes("navbar-links"):
                ui.button("Dashboard", on_click=lambda: ui.navigate.to("/dashboard")).classes("nav-link")
                ui.button("Results", on_click=lambda: ui.navigate.to("/results")).classes("nav-link")
                ui.button("Track record", on_click=lambda: ui.navigate.to("/track")).classes("nav-link")
                ui.button("Backtest", on_click=lambda: ui.navigate.to("/backtest")).classes("nav-link")
                ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes("nav-link")
                ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline")).classes("nav-link")


def metric_card_modern(title: str, value: str, subtitle: str = None, icon: str = None, color: str = "primary"):
    """Create a modern metric card with icon"""
    colors = {
        "primary": "#6366f1",
        "success": "#10b981",
        "warning": "#f59e0b",
        "danger": "#ef4444",
        "info": "#0ea5e9"
    }
    card_color = colors.get(color, colors["primary"])

    with ui.card().classes("stat-card w-full"):
        with ui.row().classes("items-center justify-between mb-4"):
            with ui.column():
                ui.label(title).classes("text-sm font-medium text-gray-500 uppercase tracking-wide")
                ui.label(value).classes("text-3xl font-bold text-gray-900")
            if icon:
                with ui.card().classes(f"icon-button").style(f"background: {card_color}"):
                    ui.icon(icon, size="lg").classes("text-white")
        if subtitle:
            ui.label(subtitle).classes("text-sm text-gray-500")


def feature_card(title: str, description: str, icon: str, action=None):
    """Create a modern feature card"""
    with ui.card().classes("stat-card w-full cursor-pointer").on("click", action if action else lambda: None):
        with ui.column().classes("items-center text-center p-6"):
            with ui.card().classes("icon-button mb-4"):
                ui.icon(icon, size="lg").classes("text-white")
            ui.label(title).classes("text-lg font-semibold text-gray-900 mb-2")
            ui.label(description).classes("text-sm text-gray-500")


def modern_table(df: pd.DataFrame):
    """Create a modern data table"""
    with ui.card().classes("data-table w-full overflow-hidden"):
        df = df.astype(object).where(df.notna(), "N/A")
        ui.table.from_pandas(df).classes("w-full").props("flat bordered")


def run_panel(buttons: list[ui.button]):
    """Live progress and the outcome of the last run. Disables ``buttons`` while running."""
    with ui.card().classes("glass-card rounded-2xl p-6 mb-8 w-full") as panel:
        with ui.row().classes("items-center gap-3 w-full"):
            icon = ui.icon("sync", size="sm")
            title = ui.label().classes("text-lg font-semibold text-gray-900")
        note = ui.label().classes("text-sm text-gray-600")
        bar = ui.linear_progress(value=0, show_value=False).classes("w-full")
        with ui.expansion("Stocks that could not be fetched", icon="warning").classes("w-full") as failed:
            failed_list = ui.column().classes("gap-1")
    seen = {"running": runner.get_state().running, "listed": None}

    def refresh():
        state = runner.get_state()
        panel.set_visibility(state.running or state.finished is not None)
        for button in buttons:
            button.set_enabled(not state.running)
        bar.set_visibility(state.running)
        failed.set_visibility(bool(state.failures) and not state.running)
        if state.running:
            icon.props("name=sync color=primary")
            title.set_text(f"{state.title}: {state.activity.lower()}")
            note.set_text(f"{state.done} of {state.total} done, now {state.symbol}" if state.total else "Please wait")
            bar.set_value(state.done / state.total if state.total else 0)
        elif state.finished:
            icon.props("name=error color=negative" if state.error else "name=check_circle color=positive")
            title.set_text(f"{state.title} {'failed' if state.error else 'finished'} at {state.finished:%H:%M}")
            missed = f", {len(state.failures)} could not be fetched" if state.failures else ""
            note.set_text(state.error or state.summary + missed)
            if seen["listed"] != state.finished:
                seen["listed"] = state.finished
                failed_list.clear()
                with failed_list:
                    for symbol, reason in state.failures.items():
                        ui.label(f"{symbol}: {reason}").classes("text-sm text-gray-700")
        if seen["running"] and not state.running:
            ui.navigate.reload()  # show the new results
        seen["running"] = state.running

    refresh()
    ui.timer(0.5, refresh)


def _chart_card(title: str, note: str, options: dict, height: int, on_click=None) -> None:
    with ui.card().classes("glass-card rounded-2xl p-6 w-full gap-1"):
        ui.label(title).classes("text-lg font-semibold text-gray-900")
        ui.label(note).classes("text-sm text-gray-600")
        ui.echart(options, on_point_click=on_click).classes("w-full").style(f"height: {height}px")


def summary_charts(df: pd.DataFrame) -> None:
    """Graphs of the latest results: score spread, sectors and how often each signal passes."""
    df = df.assign(**{"Piotroski F1 Score": pd.to_numeric(df.get("Piotroski F1 Score"), errors="coerce")})
    if "sector" not in df.columns:
        df["sector"] = None
    scored = int(df["Piotroski F1 Score"].notna().sum())

    with ui.grid().classes("grid-cols-1 lg:grid-cols-3 gap-6 w-full mb-8"):
        bands, counts = score_distribution(df)
        _chart_card(
            "F-Score spread",
            f"{scored} of {len(df)} stocks scored. Breakout scan needs above {F1_THRESHOLD:g}.",
            # Each bar is labelled by where its band starts: 30 means 30 to 40.
            bar_options([b.split("-")[0] for b in bands], counts, [str(n) if n else "" for n in counts],
                        [f"F-Score {b}: {n} stock{'s' * (n != 1)}" for b, n in zip(bands, counts)]),
            9 * 34 + 40,
        )

        sectors, counts = sector_counts(df)
        _chart_card(
            "Stocks by sector",
            "Click a sector to see its stocks.",
            bar_options(sectors, counts, [str(n) for n in counts],
                        [f"{s}: {n} stock{'s' * (n != 1)}" for s, n in zip(sectors, counts)], horizontal=True, clickable=True),
            max(160, 34 * len(sectors) + 40),
            on_click=lambda e: e.name not in ("Other", "Unknown") and ui.navigate.to(f"/results?sector={quote(e.name)}"),
        )

        signals = signal_pass_counts(df)
        shares = [round(100 * passed / known) if known else 0 for _, passed, known in signals]
        _chart_card(
            "How often each signal passes",
            "Share of scored stocks passing, out of those with data.",
            bar_options(
                [name for name, _, _ in signals], shares,
                [f"{passed} of {known}" if known else "no data" for _, passed, known in signals],
                [f"{name}: {passed} of {known} passed ({share}%)" if known else f"{name}: no data"
                 for (name, passed, known), share in zip(signals, shares)],
                horizontal=True, max_value=100,
            ),
            9 * 34 + 40,
        )


def _schedule_text(info: dict) -> str:
    if not info["installed"]:
        return f"Off. Turn it on to analyse your list {autorun.run_time_text()}, on NSE trading days only."
    text = f"On: {autorun.run_time_text()}. Holidays and days already analysed are skipped."
    when = autorun.next_run_text(info["next_run"])
    return f"{text} {when}" if when else text


def _last_scheduled_text(info: dict) -> str:
    run = info["last_run"]
    if not run:
        return "No scheduled run yet."
    result = {"finished": "finished", "failed": "failed", "interrupted": "was cut off"}.get(run["status"], run["status"])
    text = f"Last scheduled run: {_when(run['started_at'])}, {result}"
    return f"{text}: {run['error']}" if run.get("error") else f"{text}."


def schedule_card() -> None:
    """Turn the daily automatic run on or off."""
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
        ui.label("Daily automatic run").classes("text-xl font-semibold text-gray-900 mb-2")
        state = ui.label("Checking...").classes("text-gray-700")
        last = ui.label("").classes("text-sm text-gray-500 mb-4")
        with ui.row().classes("gap-3"):
            on_button = ui.button("Turn on", icon="schedule").classes("modern-button")
            off_button = ui.button("Turn off", icon="cancel").classes("nav-link")
        ui.label(
            "Uses Windows Task Scheduler, so it runs only while this PC is on; a missed day is "
            "caught up when you next sign in. It uses the stock list chosen on the Symbols page."
        ).classes("text-sm text-gray-500 mt-3")
        ui.separator().classes("my-4")
        ui.label("Yahoo data check").classes("font-semibold text-gray-900")
        ui.label(
            "Once a week the daily run checks that Yahoo still sends every field the scores use, "
            "for TCS, Maruti and HDFC Bank."
        ).classes("text-sm text-gray-500")
        check_box = ui.column().classes("gap-1 mt-2")
        check_button = ui.button("Check now", icon="fact_check").classes("nav-link mt-2")

    def show_check(result) -> None:
        check_box.clear()
        with check_box:
            ok = bool(result) and not result["problems"]
            with ui.row().classes("items-center gap-2"):
                if result:
                    ui.icon("check_circle" if ok else "warning", size="sm").classes("text-green-700" if ok else "text-amber-700")
                ui.label(data_check.summary(result)).classes("text-gray-800")
            for stock, problems in (result or {}).get("problems", {}).items():
                ui.label(f"{stock}: {'; '.join(problems)}").classes("text-sm text-amber-900")
            if result and result["problems"]:
                ui.label("Scores for affected stocks may be missing or wrong until the app is updated.").classes(
                    "text-sm text-gray-600")

    async def check_now() -> None:
        check_button.disable()
        result = await background.io_bound(data_check.run_check)
        if check_box.is_deleted:
            return  # you left the page; the result is saved
        show_check(result)
        check_button.enable()

    check_button.on_click(check_now)
    show_check(data_check.last_result())

    async def refresh() -> None:
        try:
            info = await background.io_bound(autorun.status)
        except Exception as e:
            info = e
        if state.is_deleted:
            return
        if isinstance(info, Exception):
            state.text = f"Could not read the schedule: {info}"
            return
        state.text = _schedule_text(info)
        last.text = _last_scheduled_text(info)
        on_button.set_visibility(not info["installed"])
        off_button.set_visibility(info["installed"])

    async def change(turn_on: bool) -> None:
        try:
            await background.io_bound(autorun.install if turn_on else autorun.remove)
        except Exception as e:
            if not state.is_deleted:
                ui.notify(str(e), color="negative", multi_line=True, timeout=0, close_button=True)
            return
        if state.is_deleted:
            return
        ui.notify("Daily run turned on" if turn_on else "Daily run turned off", color="positive")
        await refresh()

    on_button.on_click(lambda: change(True))
    off_button.on_click(lambda: change(False))
    ui.timer(0.1, refresh, once=True)


def run_history_card() -> None:
    """Every saved run, newest first."""
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
        ui.label("Run history").classes("text-xl font-semibold text-gray-900")
        ui.label("Each run's results are saved, so earlier ones are never lost.").classes("text-sm text-gray-600")
        try:
            rows = history.run_rows()
        except Exception as e:
            ui.label(f"Could not read the run history: {e}").classes("text-red-600")
            return
        if not rows:
            ui.label("No runs yet.").classes("text-gray-600")
            return

        def column(name: str, label: str, numeric: bool = False) -> dict:
            return {"name": name, "label": label, "field": name, "align": "right" if numeric else "left"}

        columns = [
            column("started", "Started"), column("kind", "Run"), column("source", "From"),
            column("status", "Result"), column("took", "Took", True), column("stocks", "Stocks", True),
            column("scored", "Scored", True), column("breakouts", "Breakouts", True),
            column("failed", "Not fetched", True),
        ]
        ui.table(columns=columns, rows=rows, row_key="id", pagination=10).classes("w-full").props(
            "flat bordered dense"
        ).style("font-variant-numeric: tabular-nums")


def _when(timestamp: str) -> str:
    return f"{pd.to_datetime(timestamp):%d %b, %H:%M}"


def _score(value: Optional[float]) -> str:
    return "none" if value is None else f"{value:g}"


def _stock_link(symbol: str, name: str = "", watched: Optional[set] = None) -> None:
    """A link that opens the stock's details on the Results page. Watched stocks get a star."""
    with ui.row().classes("items-center gap-1 no-wrap"):
        if watched and symbol in watched:
            ui.icon("star", size="xs").classes("text-amber-600").tooltip("On your watchlist")
        ui.link(symbol, f"/results?stock={quote(symbol)}").classes("font-semibold text-indigo-700").tooltip(name or symbol)


def _watched_symbols() -> set:
    try:
        return database.watched_symbols()
    except Exception:
        return set()


def _watched_first(items: list, watched: set) -> list:
    return sorted(items, key=lambda item: item.symbol not in watched)  # stable: keeps the order otherwise


def watchlist_card() -> None:
    """Watched stocks first: their latest price, score, breakout and your note."""
    try:
        saved = database.watchlist()
    except Exception as e:
        ui.label(f"Could not read the watchlist: {e}").classes("text-white mb-8")
        return
    results = None
    if PROCESS_DATA_FILE_PATH.exists():
        try:
            results, _ = load_results()
        except Exception:
            results = None
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full gap-3"):
        ui.label(f"Watchlist ({len(saved)})" if len(saved) else "Watchlist").classes("text-xl font-semibold text-gray-900")
        if saved.empty:
            ui.label("Open a stock on the Results page and click Watch to keep it here, with a note of why.").classes(
                "text-sm text-gray-600")
            return
        with ui.column().classes("w-full gap-0"):
            for row in watchlist_rows(saved, results):
                with ui.row().classes("items-start w-full gap-4 py-2 border-b border-gray-100 no-wrap"):
                    with ui.column().classes("w-48 gap-0"):
                        if row["listed"]:
                            _stock_link(row["symbol"], row["name"])
                        else:
                            ui.label(row["symbol"]).classes("font-semibold text-gray-700")
                        ui.label(row["name"] or "Not in the current list").classes("text-xs text-gray-500 truncate")
                    with ui.column().classes("w-40 gap-0"):
                        ui.label(row["price"] or "No price").classes("text-gray-900")
                        ui.label(f"F-Score {row['score']}" if row["score"] else "Not scored").classes("text-xs text-gray-500")
                    with ui.row().classes("w-28 items-center gap-1"):
                        if row["breakout"]:
                            ui.icon("trending_up", size="xs").classes("text-green-700")
                            ui.label("Breakout").classes("text-sm font-medium text-green-800")
                    ui.label(row["note"] or "No note").classes(
                        "text-sm " + ("text-gray-800" if row["note"] else "text-gray-400 italic"))


def what_changed_card() -> None:
    """New and ended breakouts, score changes and failures since the run before the latest."""
    try:
        found = changes.latest_changes()
    except Exception as e:
        ui.label(f"Could not compare runs: {e}").classes("text-white mb-8")
        return
    if found is None:
        return
    latest, previous = found.latest, found.previous
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full gap-4"):
        with ui.column().classes("gap-0"):
            ui.label("What changed").classes("text-xl font-semibold text-gray-900")
            if previous is None:
                ui.label(f"Only one saved run so far ({_when(latest['started_at'])}). "
                         "Run the analysis again to see what changes.").classes("text-sm text-gray-600")
            else:
                ui.label(f"{latest['kind']} run on {_when(latest['started_at'])}, compared with the "
                         f"{previous['kind']} run on {_when(previous['started_at'])}").classes("text-sm text-gray-600")
        if previous is not None and found.nothing_changed:
            with ui.row().classes("items-center gap-2"):
                ui.icon("check_circle", size="sm").classes("text-green-700")
                ui.label("Nothing changed: no new or ended breakouts, and every F-Score is the same.").classes("text-gray-800")

        watched = _watched_symbols()

        def stock_list(title: str, icon: str, color: str, stocks: list, links: bool = True) -> None:
            if not stocks:
                return
            stocks = _watched_first(stocks, watched)
            with ui.row().classes("items-center gap-3 w-full"):
                ui.icon(icon, size="sm").classes(color)
                ui.label(f"{title} ({len(stocks)})").classes("font-medium text-gray-900 w-44")
                with ui.row().classes("gap-3 flex-wrap"):
                    for stock in stocks:
                        if links:
                            _stock_link(stock.symbol, stock.name, watched)
                        else:  # no longer in the results, so there is nothing to open
                            ui.label(stock.symbol).classes("font-semibold text-gray-700").tooltip(stock.name or stock.symbol)

        stock_list("New breakouts", "trending_up", "text-green-700", found.new_breakouts)
        stock_list("Ended breakouts", "trending_flat", "text-gray-600", found.ended_breakouts)
        stock_list("Added stocks", "add_circle", "text-gray-600", found.added)
        stock_list("Removed stocks", "remove_circle", "text-gray-600", found.removed, links=False)

        if found.score_changes:
            ui.label(f"F-Score changes ({len(found.score_changes)})").classes("font-medium text-gray-900 mt-2")
            with ui.column().classes("w-full gap-0"):
                for change in _watched_first(found.score_changes, watched):
                    with ui.row().classes("items-start w-full gap-4 py-2 border-b border-gray-100 no-wrap"):
                        with ui.element("div").classes("w-36"):
                            _stock_link(change.symbol, change.name, watched)
                        up = None not in (change.before, change.after) and change.after > change.before
                        down = None not in (change.before, change.after) and change.after < change.before
                        icon = "arrow_upward" if up else "arrow_downward" if down else "swap_vert"
                        with ui.row().classes("items-center gap-1 w-44 no-wrap"):
                            ui.icon(icon, size="xs").classes("text-gray-700")
                            ui.label(f"{_score(change.before)} to {_score(change.after)}").classes("text-gray-900")
                        with ui.column().classes("gap-0"):
                            if change.crossed:
                                ui.label(f"Breakout scan: {change.crossed}").classes("text-sm font-medium text-gray-900")
                            for signal, was, now in change.flipped:
                                ui.label(f"{signal}: {was} to {now}").classes("text-sm text-gray-700")
                            if change.after is None or not change.flipped:
                                ui.label(change.status).classes("text-sm text-gray-600")

        if found.not_fetched:
            with ui.expansion(f"Could not fetch {len(found.not_fetched)} in the latest run", icon="warning").classes("w-full"):
                for symbol, reason in found.not_fetched.items():
                    ui.label(f"{symbol}: {reason}").classes("text-sm text-gray-700")


# ==================== PAGES ====================

def home():
    """Modern dashboard"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header section
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Dashboard").classes("text-3xl font-bold text-white")
                        if PROCESS_DATA_FILE_PATH.exists():
                            updated = datetime.fromtimestamp(PROCESS_DATA_FILE_PATH.stat().st_mtime)
                            ui.label(f"Results last updated {updated:%d %b %Y, %H:%M}").classes("text-white/70")
                        current = stock_lists.describe(get_current_csv_file())
                        ui.label(f"Stock list: {current.summary}" if current else "No stock list chosen yet").classes("text-white/70")

                    with ui.row().classes("gap-3"):
                        ui.button("Stock list", on_click=lambda: ui.navigate.to("/symbols"), icon="list").classes("modern-button")
                        run_button = ui.button("Run Analysis", on_click=lambda: _start_run(), icon="play_arrow").classes("modern-button")

                run_panel([run_button])
                watchlist_card()
                what_changed_card()

                # Metrics grid
                if PROCESS_DATA_FILE_PATH.exists():
                    try:
                        df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                        with ui.grid(columns=4).classes("gap-6 w-full mb-8"):
                            metric_card_modern("Total Stocks", str(len(df)), "In portfolio", "inventory_2", "primary")
                            if "Piotroski F1 Score" in df.columns:
                                df["Piotroski F1 Score"] = pd.to_numeric(df["Piotroski F1 Score"], errors="coerce")
                                high = len(df[df["Piotroski F1 Score"] >= F1_THRESHOLD])
                                metric_card_modern("High Quality", str(high), f"F-Score ≥ {F1_THRESHOLD}", "star", "success")
                            if "sector" in df.columns:
                                metric_card_modern("Sectors", str(df["sector"].nunique()), "Diversification", "business", "info")
                            if "market_capitalization" in df.columns:
                                df["market_capitalization"] = pd.to_numeric(df["market_capitalization"], errors="coerce")
                                total = df["market_capitalization"].sum() / 1e12
                                metric_card_modern("Total Cap", f"₹{total:.1f}T", "Combined value", "account_balance", "warning")
                    except Exception:
                        pass

                if PROCESS_DATA_FILE_PATH.exists():
                    try:
                        summary_charts(safe_read_excel(PROCESS_DATA_FILE_PATH))
                    except Exception as e:
                        ui.label(f"Could not draw the graphs: {e}").classes("text-white mb-8")

                # Quick actions
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Quick Actions").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.grid(columns=3).classes("gap-4 w-full"):
                        feature_card("View Results", "See detailed analysis results", "table_chart", lambda: ui.navigate.to("/results"))
                        feature_card("Manage Symbols", "Upload and manage stock symbols", "manage_accounts", lambda: ui.navigate.to("/symbols"))
                        feature_card("Pipeline Control", "Manage analysis pipeline", "settings", lambda: ui.navigate.to("/pipeline"))

                # Recent data preview
                if PROCESS_DATA_FILE_PATH.exists():
                    with ui.card().classes("glass-card rounded-2xl p-8"):
                        with ui.row().classes("items-center justify-between mb-6"):
                            ui.label("Recent Analysis").classes("text-xl font-semibold text-gray-900")
                            ui.button("View All", on_click=lambda: ui.navigate.to("/results")).classes("nav-link")

                        try:
                            df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                            if "Piotroski F1 Score" in df.columns:
                                top = df.dropna(subset=["Piotroski F1 Score"]).nlargest(5, "Piotroski F1 Score")[["symbol", "name", "Piotroski F1 Score", "sector"]]
                                for _, stock in top.iterrows():
                                    with ui.row().classes("items-center justify-between p-4 border-b border-gray-100 last:border-b-0 hover:bg-gray-50"):
                                        with ui.row().classes("items-center gap-4"):
                                            with ui.card().classes("w-10 h-10 rounded-full flex items-center justify-center").style("background: linear-gradient(135deg, #667eea 0%, #764ba2 100%)"):
                                                ui.label(stock["symbol"][:2]).classes("text-white font-bold text-sm")
                                            with ui.column():
                                                ui.label(stock["symbol"]).classes("font-semibold text-gray-900")
                                                if pd.notna(stock.get("name")):
                                                    ui.label(str(stock["name"])[:30]).classes("text-sm text-gray-500")
                                        score = stock["Piotroski F1 Score"]
                                        color = "text-green-600" if score >= F1_THRESHOLD else "text-yellow-600"
                                        ui.label(f"{score:.1f}").classes(f"text-lg font-bold {color}")
                        except Exception:
                            ui.label("No data available").classes("text-gray-500")
                else:
                    with ui.card().classes("glass-card rounded-2xl p-12 items-center w-full"):
                        ui.icon("cloud_upload", size="4rem").classes("text-gray-300 mb-4")
                        ui.label("No Analysis Data").classes("text-xl font-semibold text-gray-600 mb-2")
                        ui.label("Choose a Nifty index or upload your own symbols to get started").classes("text-gray-500 mb-6")
                        ui.button("Choose stocks", on_click=lambda: ui.navigate.to("/symbols"), icon="list").classes("modern-button")


def pipeline_page():
    """Modern pipeline management page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Pipeline Management").classes("text-3xl font-bold text-white")
                        ui.button("← Back to Dashboard", on_click=lambda: ui.navigate.to("/dashboard")).classes("nav-link mt-2")

                # Pipeline controls
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Pipeline Controls").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4 flex-wrap"):
                        buttons = [ui.button("Run Full Pipeline", on_click=lambda: _start_run(), icon="play_arrow").classes("modern-button")]
                        for i, label in enumerate(["Step 0: Data", "Step 1: F1 Scores", "Step 2: Breakouts", "Step 3: Swings"]):
                            button_classes = "modern-button" if i == 0 else "nav-link"
                            buttons.append(ui.button(label, on_click=lambda s=i: _start_run(s), icon="replay").classes(button_classes))

                run_panel(buttons)

                schedule_card()
                run_history_card()

                # Pipeline status
                with ui.card().classes("glass-card rounded-2xl p-8 w-full"):
                    ui.label("Pipeline Status").classes("text-xl font-semibold text-gray-900 mb-6")
                    log_path = LOG_FILE_PATH
                    if log_path.exists():
                        try:
                            with open(log_path, encoding="utf-8") as f:
                                lines = f.readlines()[-20:]
                            with ui.expansion("View Recent Logs", icon="history").classes("w-full"):
                                for line in lines:
                                    ui.label(line.strip()).classes("text-xs font-mono text-gray-600 mb-1 font-mono")
                        except Exception as e:
                            ui.label(f"Error reading log: {e}").classes("text-red-600")
                    else:
                        ui.label("No log file found. Run the pipeline to generate logs.").classes("text-gray-500")


def symbols_page():
    """Modern symbols management page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Symbol Management").classes("text-3xl font-bold text-white")
                        ui.label("Choose a Nifty index or upload your own list").classes("text-white/70")

                current_label = stock_list_card()

                # Upload section
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Or upload your own CSV").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4"):
                        ui.button("Upload CSV", icon="upload_file", on_click=lambda: _open_upload_popup(current_label)).classes("modern-button")
                        ui.button("Create Sample", icon="download", on_click=_create_sample).classes("nav-link")

                    with ui.card().classes("bg-gray-50 rounded-xl p-6 mt-6"):
                        ui.label("CSV Requirements:").classes("font-semibold text-gray-700 mb-3")
                        ui.label("• Must contain a SYMBOL column (case-insensitive)").classes("text-sm text-gray-600")
                        ui.label("• NSE symbols as listed, e.g. RELIANCE or M&M (.NS is added)").classes("text-sm text-gray-600")
                        ui.label("• RELIANCE.BO for BSE, AAPL.US for US stocks").classes("text-sm text-gray-600")

                # Current data
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
                    ui.label("Current Stock Data").classes("text-xl font-semibold text-gray-900 mb-6")
                    if PROCESS_DATA_FILE_PATH.exists():
                        try:
                            df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                            with ui.grid(columns=3).classes("gap-6 w-full mb-6"):
                                metric_card_modern("Total Stocks", str(len(df)), "", "inventory_2", "primary")
                                if "sector" in df.columns:
                                    metric_card_modern("Sectors", str(df["sector"].nunique()), "", "business", "info")
                                if "Piotroski F1 Score" in df.columns:
                                    average = df["Piotroski F1 Score"].mean()
                                    metric_card_modern("Avg F-Score", "N/A" if pd.isna(average) else f"{average:.1f}", "", "star", "success")

                            display_cols = [c for c in ["symbol", "name", "sector", "market_capitalization", "Piotroski F1 Score", F_SCORE_STATUS_COLUMN] if c in df.columns]
                            display_df = df[display_cols].head(10) if display_cols else df.head(10)
                            modern_table(display_df)
                            if len(df) > 10:
                                ui.label(f"Showing 10 of {len(df)} stocks").classes("text-sm text-gray-500 mt-4")
                        except Exception as e:
                            ui.label(f"Error reading data: {e}").classes("text-red-600")
                    else:
                        with ui.column().classes("text-center py-12"):
                            ui.icon("table_chart", size="3rem").classes("text-gray-300 mb-4")
                            ui.label("No Data Available").classes("text-xl font-semibold text-gray-600 mb-2")
                            ui.button("Go to Dashboard", on_click=lambda: ui.navigate.to("/dashboard"), icon="dashboard").classes("modern-button mt-4")

                # Actions
                with ui.card().classes("glass-card rounded-2xl p-8"):
                    ui.label("Actions").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4"):
                        ui.button("Download Data", on_click=_download_data).classes("nav-link")
                        ui.button("Clear All Data", on_click=_clear_data).classes("nav-link text-red-600")
                        ui.button("Refresh", on_click=lambda: ui.navigate.reload()).classes("nav-link")


# ==================== HELPER FUNCTIONS ====================

def _download_csv(df: pd.DataFrame):
    content = download_frame(df).to_csv(index=False).encode("utf-8-sig")  # so Excel reads names correctly
    ui.download(content, f"equity_analysis_{datetime.now():%Y%m%d_%H%M%S}.csv")


def _download_excel(df: pd.DataFrame):
    buffer = BytesIO()
    download_frame(df).to_excel(buffer, index=False)
    ui.download(buffer.getvalue(), f"equity_analysis_{datetime.now():%Y%m%d_%H%M%S}.xlsx")


def _list_options() -> dict[str, str]:
    options = {}
    for key, title in stock_lists.LISTS.items():
        info = stock_lists.saved(key)
        options[key] = f"{title} ({info.count} stocks, saved {info.downloaded_at:%d %b})" if info and info.downloaded_at else title
    return options


def _current_list_text() -> str:
    current = stock_lists.describe(get_current_csv_file())
    return f"Runs use: {current.summary}" if current else "No list chosen yet. Pick an index or upload a CSV."


def stock_list_card() -> ui.label:
    """Pick a Nifty index list. Returns the label that names the list runs use."""
    with ui.card().classes("glass-card rounded-2xl p-8 mb-8 w-full"):
        ui.label("Stock list").classes("text-xl font-semibold text-gray-900 mb-2")
        current_label = ui.label(_current_list_text()).classes("text-gray-700 mb-4")
        current = stock_lists.describe(get_current_csv_file())
        with ui.row().classes("items-center gap-3 flex-wrap"):
            choice = ui.select(_list_options(), value=current.key if current and current.key else "nifty50",
                               label="Nifty index").classes("w-80")
            use_button = ui.button("Use this list", icon="playlist_add_check").classes("modern-button")
            refresh_button = ui.button("Download again", icon="refresh").classes("nav-link")
        ui.label(
            "Lists come from NSE (niftyindices.com) and are downloaded again once a month old. "
            "The first run on Nifty 500 takes about 12 minutes; later runs about 4."
        ).classes("text-sm text-gray-500 mt-3")

    async def pick(refresh: bool) -> None:
        for button in (use_button, refresh_button):
            button.disable()
        try:
            info, warning = await background.io_bound(stock_lists.use, choice.value, refresh)
        except Exception as e:
            info, warning = None, e
        if choice.is_deleted:
            return  # you left the page; a chosen list is still saved
        for button in (use_button, refresh_button):
            button.enable()
        if info is None:
            ui.notify(str(warning), color="negative", multi_line=True, timeout=0, close_button=True)
            return
        if warning:
            ui.notify(warning, color="warning", multi_line=True, timeout=0, close_button=True)
        choice.set_options(_list_options(), value=info.key)
        current_label.text = _current_list_text()
        ui.notify(f"Runs now use {info.summary}", color="positive")

    use_button.on_click(lambda: pick(False))
    refresh_button.on_click(lambda: pick(True))
    return current_label


def _start_run(step: Optional[int] = None):
    csv = get_current_csv_file()
    if csv is None and step in (None, 0):
        ui.notify("No stock list chosen. Pick one on the Symbols page.", color="negative")
        return
    if not runner.start(step, csv):
        ui.notify("An analysis is already running.", color="warning")


def _open_upload_popup(current_label: Optional[ui.label] = None):
    with ui.dialog() as dialog, ui.card().classes("w-96 rounded-2xl"):
        ui.label("Upload CSV File").classes("text-xl font-bold mb-4")
        ui.upload(label="Choose CSV File", on_upload=lambda e: _handle_popup_upload(e, dialog, current_label), auto_upload=True, multiple=False).props('accept=".csv"')
        with ui.expansion("Example CSV Format", icon="info"):
            ui.code("SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO").classes("text-xs bg-gray-100 p-2 rounded")
        ui.button("Cancel", on_click=dialog.close).classes("nav-link")
    dialog.open()


async def _handle_popup_upload(event: UploadEventArguments, dialog, current_label: Optional[ui.label] = None):
    try:
        if event.file.size() == 0:
            ui.notify("File is empty", color="negative")
            return
        safe_name = sanitize_filename(event.file.name)
        if not safe_name.lower().endswith(".csv"):
            ui.notify("Only CSV files allowed", color="negative")
            return
        if event.file.size() > 50 * 1024 * 1024:
            ui.notify("File too large (max 50MB)", color="negative")
            return
        ensure_directory(FILE_DIR)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = FILE_DIR / f"symbols_{timestamp}_{Path(safe_name).stem}.csv"
        file_path.write_bytes(await event.file.read())
        validation = validate_csv_structure(file_path, required_columns=["SYMBOL"], min_rows=1)
        if not validation["is_valid"]:
            ui.notify(f"CSV validation failed: {', '.join(validation['errors'])}", color="negative")
            file_path.unlink(missing_ok=True)
            return
        df = safe_read_csv(file_path)
        df.columns = [str(c).strip().upper() for c in df.columns]
        df["SYMBOL"] = df["SYMBOL"].fillna("").astype(str).map(normalize_stock_symbol)
        df = df[df["SYMBOL"].str.len() > 0]
        valid = [s for s in df["SYMBOL"].tolist() if validate_stock_symbol(s)]
        skipped = sorted(set(df["SYMBOL"]) - set(valid))
        if not valid:
            ui.notify(f"No valid symbols found. Skipped: {', '.join(skipped[:10])}", color="negative", multi_line=True)
            file_path.unlink(missing_ok=True)
            return
        df = df[df["SYMBOL"].isin(valid)].drop_duplicates(subset=["SYMBOL"])
        safe_write_csv(df, file_path)
        set_uploaded_file_path(file_path)
        if current_label is not None:
            current_label.text = _current_list_text()
        if skipped:
            more = f" and {len(skipped) - 10} more" if len(skipped) > 10 else ""
            ui.notify(
                f"Uploaded {len(df)} symbols. Skipped {len(skipped)} that are not valid symbols "
                f"(letters, digits, & and -, plus an optional suffix such as .NS): {', '.join(skipped[:10])}{more}",
                color="warning", multi_line=True, timeout=0, close_button=True,
            )
        else:
            ui.notify(f"Uploaded {len(df)} symbols", color="positive")
        dialog.close()
    except Exception as e:
        ui.notify(f"Upload error: {e}", color="negative")


def _create_sample():
    sample = "SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO\nICICIBANK\nSBIN\nHDFCBANK\nITC\nHINDALCO"
    ui.download(sample.encode("utf-8"), "sample_symbols.csv")
    ui.notify("Sample CSV downloaded!", color="positive")


def _download_data():
    if not PROCESS_DATA_FILE_PATH.exists():
        ui.notify("No data available", color="negative")
        return
    try:
        df = safe_read_excel(PROCESS_DATA_FILE_PATH)
        _download_csv(df)
    except Exception as e:
        ui.notify(f"Download error: {e}", color="negative")


def _clear_data():
    def do_clear():
        if runner.get_state().running:
            ui.notify("Wait for the analysis to finish first.", color="warning")
            return
        if PROCESS_DATA_FILE_PATH.exists():
            PROCESS_DATA_FILE_PATH.unlink()
        ui.notify("All data cleared", color="positive")
        ui.navigate.reload()
    with ui.dialog() as dialog, ui.card().classes("w-96 rounded-2xl"):
        ui.label("Confirm Deletion").classes("text-xl font-bold mb-4 text-red-600")
        ui.label("Are you sure you want to clear all data? This cannot be undone.").classes("mb-4")
        with ui.row().classes("gap-3 justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).classes("nav-link")
            ui.button("Delete All", on_click=lambda: (do_clear(), dialog.close())).classes("modern-button bg-red-600")
    dialog.open()
