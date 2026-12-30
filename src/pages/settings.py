"""Settings: the stock list, the daily run, the Yahoo data check and run history; rarer tools under Advanced."""

from datetime import datetime
from typing import Any, Optional

import pandas as pd
from nicegui import run as background
from nicegui import ui
from nicegui.events import UploadEventArguments

from src import (
    autorun,
    backup,
    cloud,
    data_check,
    history,
    runner,
    settings,
    stock_lists,
    store,
    theme,
)
from src.config import (
    LOG_FILE_PATH,
    SETTING_PROBLEMS,
    get_current_csv_file,
    get_logger,
)
from src.pages.common import button, empty
from src.pipeline import STEP_NAMES

logger = get_logger(__name__)
RUN_HISTORY_ROWS = 10


def _when(timestamp: str) -> str:
    return f"{pd.to_datetime(timestamp):%d %b, %H:%M}"


def schedule_text(info: dict[str, Any]) -> str:
    if not info["installed"]:
        return f"Off. Turn it on to analyse your list {autorun.run_time_text()}, on NSE trading days only."
    text = f"On: {autorun.run_time_text()}. Holidays and days already analysed are skipped."
    when = autorun.next_run_text(info["next_run"])
    return f"{text} {when}" if when else text


def last_scheduled_text(info: dict[str, Any]) -> str:
    run = info["last_run"]
    if not run:
        return "No scheduled run yet."
    result = {"finished": "finished", "failed": "failed", "interrupted": "was cut off"}.get(run["status"], run["status"])
    text = f"Last scheduled run: {_when(run['started_at'])}, {result}"
    return f"{text}: {run['error']}" if run.get("error") else f"{text}."


def settings_page() -> None:
    with theme.page("settings"):
        ui.html("<h2 style='margin-top:18px'>Settings</h2>", sanitize=False)
        if _ignored():
            _setting("Ignored settings", _ignored_settings)
        current_label = _setting("Stock list", _stock_list)
        _setting("Daily run", _daily_run)
        _setting("Yahoo data check", _data_check)
        _setting("Run history", _run_history)
        _setting("Database backup", _backup)
        _setting("Cloud copy", _cloud_copy)
        with ui.expansion("Advanced").classes("w-full").style("margin-top: 8px"):
            _advanced(current_label)


def _setting(title: str, draw) -> Any:
    """One row: the setting's name on the left, its state and buttons on the right."""
    with ui.element("div").classes("ledger-section ledger-setting"):
        ui.html(f"<h3>{title}</h3>", sanitize=True)
        with ui.column().classes("gap-2").style("min-width: 0"):
            return draw()


def _ignored() -> list[str]:
    """Environment and saved values that are not being used, each once."""
    return list(dict.fromkeys([*SETTING_PROBLEMS, *settings.problems()]))


def _ignored_settings() -> None:
    for problem in _ignored():
        ui.label(problem)
    ui.label("Fix an environment variable where it is set, then restart the app; save a scan setting again "
             "under Advanced.").classes("ledger-note")


# ----- stock list -----

def _list_options() -> dict[str, str]:
    options = {}
    for key, title in stock_lists.LISTS.items():
        info = stock_lists.saved(key)
        options[key] = f"{title} ({info.count} stocks, saved {info.downloaded_at:%d %b})" if info and info.downloaded_at else title
    return options


def _current_list_text() -> str:
    current = stock_lists.describe(get_current_csv_file())
    return f"Runs use {current.summary}." if current else "No list chosen yet. Pick an index, or upload a CSV under Advanced."


def _stock_list() -> ui.label:
    current_label = ui.label(_current_list_text())
    current = stock_lists.describe(get_current_csv_file())
    with ui.row().classes("items-center gap-3 flex-wrap"):
        choice = ui.select(_list_options(), value=current.key if current and current.key else "nifty50").props(
            "dense dark outlined").classes("w-80")
        use_button = button("Use this list")
        refresh_button = ui.button("Download again", color=None).props("flat no-caps").classes("ledger-text-btn")
    ui.label("Lists come from NSE (niftyindices.com) and are downloaded again once a month old. "
             "The first run on the Nifty 500 takes about 12 minutes; later runs about 4.").classes("ledger-note")

    async def pick(refresh: bool) -> None:
        for b in (use_button, refresh_button):
            b.disable()
        try:
            info, warning = await background.io_bound(stock_lists.use, choice.value, refresh)
        except Exception as e:
            info, warning = None, e
        if choice.is_deleted:
            return  # you left the page; a chosen list is still saved
        for b in (use_button, refresh_button):
            b.enable()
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


# ----- daily run -----

def _daily_run() -> None:
    state = ui.label("Checking...")
    last = ui.label("").classes("soft")
    with ui.row().classes("gap-2"):
        on_button = button("Turn on")
        off_button = button("Turn off")
    on_button.set_visibility(False)
    off_button.set_visibility(False)
    ui.label("Uses Windows Task Scheduler, so it runs only while this PC is on; a missed day is caught up "
             "when you next sign in. It uses the stock list above.").classes("ledger-note")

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
        state.text = schedule_text(info)
        last.text = last_scheduled_text(info)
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


# ----- data check -----

def _data_check() -> None:
    ui.label("Once a week the daily run checks that Yahoo still sends every figure the scores use, "
             "for TCS, Maruti and HDFC Bank.").classes("soft")
    box = ui.column().classes("gap-1")
    check_button = button("Check now")

    def show(result: Optional[dict[str, Any]]) -> None:
        box.clear()
        with box:
            ok = bool(result) and not result["problems"]
            mark = "" if not result else ("✓ " if ok else "✗ ")
            ui.label(f"{mark}{data_check.summary(result)}").classes("up" if ok else "down" if result else "")
            for stock, problems in (result or {}).get("problems", {}).items():
                ui.label(f"{stock}: {'; '.join(problems)}").classes("down")
            if result and result["problems"]:
                ui.label("Scores for affected stocks may be missing or wrong until the app is updated.").classes("soft")

    async def check_now() -> None:
        check_button.disable()
        result = await background.io_bound(data_check.run_check)
        if box.is_deleted:
            return  # you left the page; the result is saved
        show(result)
        check_button.enable()

    check_button.on_click(check_now)
    show(data_check.last_result())


def _backup() -> None:
    ui.label("The daily run copies the database (results, paper portfolios, watchlist) "
             "to data/backups each day. It keeps the newest 7, and one a week for 8 weeks.").classes("soft")
    state = ui.label(backup.summary())
    backup_button = button("Back up now")

    async def back_up_now() -> None:
        backup_button.disable()
        try:
            await background.io_bound(backup.make_backup)
        except Exception as e:
            ui.notify(f"Backup failed: {e}", color="negative")
        if state.is_deleted:
            return
        state.set_text(backup.summary())
        backup_button.enable()

    backup_button.on_click(back_up_now)


def _cloud_copy() -> None:
    ui.label("After each daily run the database is copied to your own Supabase project, in case this PC is lost.").classes("soft")
    state = ui.label(cloud.summary())
    if not cloud.is_set_up():
        return
    copy_button = button("Copy now")

    async def copy_now() -> None:
        copy_button.disable()
        try:
            await background.io_bound(cloud.copy_now)
        except cloud.CloudError as e:
            logger.warning(str(e))  # the text below says it too
        if state.is_deleted:
            return
        state.set_text(cloud.summary())
        copy_button.enable()

    copy_button.on_click(copy_now)


# ----- run history -----

def _run_history() -> None:
    try:
        rows = history.run_rows(limit=RUN_HISTORY_ROWS)
    except Exception as e:
        empty(f"Could not read the run history: {e}")
        return
    if not rows:
        empty("No runs yet.")
        return

    def column(name: str, label: str, numeric: bool = False) -> dict:
        return {"name": name, "label": label, "field": name, "align": "right" if numeric else "left"}

    columns = [column("started", "Started"), column("kind", "Run"), column("source", "From"), column("status", "Result"),
               column("took", "Took", True), column("stocks", "Stocks", True), column("scored", "Scored", True),
               column("breakouts", "Breakouts", True), column("failed", "Not fetched", True)]
    ui.table(columns=columns, rows=rows, row_key="id", pagination=RUN_HISTORY_ROWS).classes("w-full").props(
        "flat dense dark wrap-cells")
    ui.label("Each run's results are saved, so earlier ones are never lost.").classes("ledger-note")


# ----- advanced -----

SCAN_FIELDS = (  # name, label, shown as (rupees are shown in crore), step
    ("f_score_cutoff", "F-Score cutoff (0-9)", 1, 1),
    ("mcap_cutoff", "Market-cap cutoff (₹ crore)", 1e7, 500),
    ("fast_window", "Fast moving average (days)", 1, 1),
    ("slow_window", "Slow moving average (days)", 1, 1),
    ("swing_window", "Swing window (days)", 1, 1),
    ("volume_floor", "Volume floor (₹ crore a day)", 1e7, 1),
)
SOURCE_TEXT = {"default": "Default", "saved": "Saved", "environment": "Set by an environment variable",
               "command line": "Set on the command line"}


def _scan_settings() -> None:
    with ui.column().classes("ledger-section"):
        ui.html("<h3>Scan settings</h3>", sanitize=False)
        ui.label("The breakout scan looks at stocks with this F-Score or more; smaller companies are not scored. "
                 "Changes are used from the next run, including the daily one.").classes("soft")
        boxes: dict[str, ui.number] = {}
        with ui.row().classes("gap-4 flex-wrap items-start"):
            for name, label, _scale, step in SCAN_FIELDS:
                boxes[name] = ui.number(label, step=step, format="%g").props("dense dark").classes("w-52")
        message = ui.label().classes("soft")

        def show() -> None:
            now, where = settings.current(), settings.sources()
            for name, _, scale, _ in SCAN_FIELDS:
                box = boxes[name]
                box.value = getattr(now, name) / scale
                box.props["hint"] = SOURCE_TEXT[where[name]]
                box.set_enabled(where[name] in ("default", "saved"))
                box.update()

        def save() -> None:
            values = {name: boxes[name].value * scale for name, _, scale, _ in SCAN_FIELDS
                      if boxes[name].enabled and boxes[name].value is not None}
            try:
                settings.save(values)
            except settings.SettingsError as e:
                message.set_text(str(e))
                message.style(f"color: {theme.COLOURS['down']}")
                return
            message.set_text("")
            show()
            ui.notify("Scan settings saved. They are used from the next run.", color="positive")

        def reset() -> None:
            settings.reset()
            message.set_text("")
            show()
            ui.notify("Scan settings are back to the defaults.", color="positive")

        show()
        with ui.row().classes("gap-2"):
            button("Save", save)
            ui.button("Reset to defaults", on_click=reset, color=None).props("flat no-caps").classes("ledger-text-btn")

def _advanced(current_label: ui.label) -> None:
    with ui.column().classes("ledger-section"):
        ui.html("<h3>Run one step on its own</h3>", sanitize=False)
        ui.label("Run now on the Today page does all four in order. These are for redoing one.").classes("soft")
        status = ui.label().classes("soft")
        with ui.row().classes("gap-2 flex-wrap"):
            steps = [button(name, lambda i=i: _start_step(i)) for i, name in STEP_NAMES.items()]

        def refresh() -> None:
            if status.is_deleted:
                return
            state = runner.get_state()
            for b in steps:
                b.set_enabled(not state.running)
            if state.running:
                status.set_text(f"{state.title}: {state.activity} {state.done} of {state.total}" if state.total else f"{state.title}...")
            elif state.finished:
                status.set_text(f"{state.title} {'failed: ' + state.error if state.error else 'finished'} at {state.finished:%H:%M}")
            else:
                status.set_text("")

        refresh()
        ui.timer(1.0, refresh)

    _scan_settings()

    with ui.column().classes("ledger-section"):
        ui.html("<h3>Your own stock list</h3>", sanitize=False)
        ui.label("A CSV with a SYMBOL column: NSE symbols as listed, such as RELIANCE or M&M (.NS is added); "
                 "RELIANCE.BO for BSE, AAPL.US for US stocks.").classes("soft")
        with ui.row().classes("gap-2"):
            button("Upload CSV", lambda: _open_upload(current_label))
            ui.button("Download a sample CSV", on_click=_create_sample, color=None).props("flat no-caps").classes("ledger-text-btn")

    with ui.column().classes("ledger-section"):
        ui.html("<h3>All results</h3>", sanitize=False)
        ui.label("Download every column of the latest results, or clear them. Run history and the watchlist stay.").classes("soft")
        with ui.row().classes("gap-2"):
            button("Download all results (Excel)", lambda: _download_data("xlsx"))
            button("Download all results (CSV)", lambda: _download_data("csv"))
            ui.button("Clear all results", on_click=_clear_data, color=None).props("flat no-caps").classes(
                "ledger-text-btn").style(f"color: {theme.COLOURS['down']}")

    with ui.column().classes("ledger-section"):
        with ui.expansion("Recent log lines").classes("w-full"):
            if not LOG_FILE_PATH.exists():
                empty("No log file yet.")
            else:
                try:
                    with open(LOG_FILE_PATH, encoding="utf-8", errors="replace") as f:
                        lines = f.readlines()[-20:]
                    for line in lines:
                        ui.label(line.rstrip()).classes("soft").style("font-size: 12px; overflow-wrap: anywhere")
                except Exception as e:
                    empty(f"Could not read the log: {e}")


def _start_step(step: int) -> None:
    if get_current_csv_file() is None and step == 0:
        ui.notify("No stock list chosen. Pick one above.", color="negative")
        return
    if not runner.start(step, get_current_csv_file()):
        ui.notify("An analysis is already running.", color="warning")


def _open_upload(current_label: Optional[ui.label] = None) -> None:
    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.html("<h3>Upload a CSV</h3>", sanitize=False)
        ui.upload(label="Choose a CSV file", on_upload=lambda e: _handle_upload(e, dialog, current_label),
                  auto_upload=True, multiple=False).props('accept=".csv" dark flat bordered')
        with ui.expansion("Example"):
            ui.code("SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO")
        ui.button("Cancel", on_click=dialog.close, color=None).props("flat no-caps").classes("ledger-text-btn")
    dialog.open()


async def _handle_upload(event: UploadEventArguments, dialog, current_label: Optional[ui.label] = None) -> None:
    try:
        upload = stock_lists.save_upload(event.file.name, await event.file.read())
    except stock_lists.UploadError as e:
        ui.notify(str(e), color="negative", multi_line=True)
        return
    except Exception as e:
        ui.notify(f"Upload error: {e}", color="negative")
        return
    if current_label is not None and not current_label.is_deleted:
        current_label.text = _current_list_text()
    skipped = upload.skipped
    if skipped:
        more = f" and {len(skipped) - 10} more" if len(skipped) > 10 else ""
        ui.notify(
            f"Uploaded {upload.count} symbols. Skipped {len(skipped)} that are not valid symbols "
            f"(letters, digits, & and -, plus an optional suffix such as .NS): {', '.join(skipped[:10])}{more}",
            color="warning", multi_line=True, timeout=0, close_button=True,
        )
    else:
        ui.notify(f"Uploaded {upload.count} symbols", color="positive")
    dialog.close()


def _create_sample() -> None:
    sample = "SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO\nICICIBANK\nSBIN\nHDFCBANK\nITC\nHINDALCO"
    ui.download(sample.encode("utf-8"), "sample_symbols.csv")
    ui.notify("Sample CSV downloaded", color="positive")


CLEAR_TEXT = ("This clears the latest results. Run history and the watchlist stay. "
              "It cannot be undone, but the next run makes them again.")


def all_results_file(kind: str) -> tuple[bytes, str]:
    """The latest results as a download: Excel has every column and the swing levels, CSV the stocks."""
    if not store.has_results():
        raise ValueError("No results yet")
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    if kind == "xlsx":
        return store.export_workbook(), f"equity_results_{stamp}.xlsx"
    from src.models import with_standard_scores
    from src.results import download_frame
    csv = download_frame(with_standard_scores(store.read_stocks())).to_csv(index=False)
    return csv.encode("utf-8-sig"), f"equity_results_{stamp}.csv"


def clear_results() -> None:
    if runner.get_state().running:
        raise RuntimeError("Wait for the analysis to finish first.")
    store.clear()


def _download_data(kind: str) -> None:
    try:
        data, name = all_results_file(kind)
    except ValueError as e:
        ui.notify(str(e), color="negative")
        return
    except Exception as e:
        ui.notify(f"Download error: {e}", color="negative")
        return
    ui.download(data, name)


def _clear_data() -> None:
    def do_clear() -> None:
        try:
            clear_results()
        except RuntimeError as e:
            ui.notify(str(e), color="warning")
            return
        ui.notify("All results cleared", color="positive")
        ui.navigate.reload()

    with ui.dialog() as dialog, ui.card().classes("w-96"):
        ui.html("<h3>Clear all results?</h3>", sanitize=False)
        ui.label(CLEAR_TEXT)
        with ui.row().classes("gap-2 justify-end w-full").style("margin-top: 12px"):
            ui.button("Cancel", on_click=dialog.close, color=None).props("flat no-caps").classes("ledger-text-btn")
            button("Clear all results", lambda: (do_clear(), dialog.close()), primary=True)
    dialog.open()
