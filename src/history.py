"""Saves each analysis run, with a copy of its results, to the history database."""

import json
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Iterator, Optional

import pandas as pd

from src import database, settings, store
from src.config import (
    F_SCORE_COLUMN,
    F_SCORE_DETAILS_COLUMN,
    F_SCORE_MIN_KNOWN_SIGNALS,
    F_SCORE_SIGNAL_COLUMN_TEMPLATE,
    F_SCORE_STATUS_COLUMN,
    INFO_MAX_AGE_HOURS,
    WEIGHTED_SCORE_COLUMN,
    get_logger,
)
from src.models import SIGNALS
from src.results import load_results

logger = get_logger(__name__)


def current_settings() -> dict[str, Any]:
    return {
        **settings.as_record(),
        "F_SCORE_MIN_KNOWN_SIGNALS": F_SCORE_MIN_KNOWN_SIGNALS,
        "INFO_MAX_AGE_HOURS": INFO_MAX_AGE_HOURS,
    }


def snapshot() -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """The workbook's stocks and swing levels as rows for the history database."""
    if not store.has_results():
        return [], []
    # Imported here: views needs the runner, which needs this module.
    from src.views import main_pick, today_pick_mask

    df, swings = load_results()
    picks, today = main_pick(df), today_pick_mask(df)
    stocks = []
    for i, r in df.iterrows():
        if pd.isna(r["symbol"]):
            continue
        signals = {name: r.get(F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name)) for name in SIGNALS}
        signals = {name: value if isinstance(value, str) else "unknown" for name, value in signals.items()}
        details = r.get(F_SCORE_DETAILS_COLUMN)
        stocks.append({
            "symbol": str(r["symbol"]),
            "name": r["name"], "sector": r["sector"], "industry": r["industry"],
            "price": r["current_price"], "market_cap": r["market_capitalization"], "pe_ratio": r["pe_ratio"],
            "dividend_yield": r["dividend_yield"], "beta": r["beta"],
            "info_updated_at": pd.to_datetime(r["updated_at"], errors="coerce"),
            "f_score": r.get(WEIGHTED_SCORE_COLUMN), "standard_score": r[F_SCORE_COLUMN],
            "f_score_status": r[F_SCORE_STATUS_COLUMN],
            # Only stocks that were scored have signals; banks and failed downloads have none.
            "signals": json.dumps(signals) if {"pass", "fail"} & set(signals.values()) else None,
            "signal_details": details if isinstance(details, str) else None,
            "breakout": int(bool(r["breakout"])),
            "breakout_date": pd.to_datetime(r["Classic Breakout Date"], errors="coerce"),
            "support": r["support"], "resistance": r["resistance"],
            "main_pick": int(picks.loc[i]), "today_pick": int(today.loc[i]),
        })
    swing_rows = [
        {"symbol": s["symbol"], "date": str(s["Date"])[:10], "swing_type": s["Swing Type"], "price": s["Swing Price"]}
        for _, s in swings.dropna(subset=["symbol", "Date"]).iterrows()
    ]
    return stocks, swing_rows


@contextmanager
def recorded_run(kind: str, source: str, symbols_file: Optional[Path] = None) -> Iterator[dict[str, Any]]:
    """Save a run to history. Fill the yielded dict with ``summary`` and ``failures``.

    A problem with the history database is logged but never stops the analysis.
    """
    outcome: dict[str, Any] = {"summary": "", "failures": {}}
    run_id = None
    try:
        store.import_workbook_once()  # first: the daily run and command line never pass app start
        import_workbook_once()
        run_id = database.start_run(kind, source, str(symbols_file) if symbols_file else None, current_settings())
    except Exception as e:
        logger.error(f"Could not save this run to history: {e}")
    try:
        yield outcome
    except Exception as e:
        _finish(run_id, "failed", outcome, error=str(e) or type(e).__name__, with_results=False)
        raise
    _finish(run_id, "finished", outcome)
    if kind == "Full analysis":
        _trade_on_paper()


def _trade_on_paper() -> None:
    """Orders count from now, when the picks are known, not from when the run started."""
    from src import paper  # imported here for the same reason as track

    known_at = datetime.now().isoformat(timespec="seconds")
    for rules in paper.PORTFOLIOS:
        try:
            paper.update(known_at, rules)
        except Exception as e:
            logger.error(f"Could not update the paper portfolio ({rules.title.lower()}): {e}")


def _finish(run_id: Optional[int], status: str, outcome: dict[str, Any], error: str = "", with_results: bool = True) -> None:
    if run_id is None:
        return
    try:
        stocks, swings = snapshot() if with_results else ([], [])
        database.finish_run(
            run_id, status, summary=outcome["summary"], error=error, failures=outcome["failures"],
            stocks=stocks, swings=swings,
        )
    except Exception as e:
        logger.error(f"Could not save the results of run {run_id} to history: {e}")
        return
    if status == "finished":
        try:
            from src import track  # imported here: it needs the price code, history does not

            track.update()
        except Exception as e:
            logger.error(f"Could not update the track record: {e}")


def import_workbook_once() -> None:
    """Start the history with the current results, so the first run has a baseline.

    Runs after store.import_workbook_once(), which has moved the old workbook's results in.
    """
    if database.count_runs() or not store.has_results():
        return
    saved = store.imported_at() or datetime.now().isoformat(timespec="seconds")
    stocks, swings = snapshot()  # read first, so a bad workbook leaves no half-made run
    run_id = database.start_run("Imported", "workbook", settings=current_settings(), started_at=saved)
    database.finish_run(run_id, "finished", summary="Results from before run history started",
                        stocks=stocks, swings=swings, finished_at=saved)
    logger.info(f"Imported {len(stocks)} stocks into the run history")


def run_rows(limit: int = 20) -> list[dict[str, Any]]:
    """Recent runs, newest first, ready for a table."""
    rows = []
    for _, r in database.recent_runs(limit).iterrows():
        started = pd.to_datetime(r["started_at"])
        finished = pd.to_datetime(r["finished_at"])
        took = "" if pd.isna(finished) or r["kind"] == "Imported" else _duration((finished - started).total_seconds())
        failed = len(json.loads(r["failures"])) if isinstance(r["failures"], str) else 0
        error = r["error"] if isinstance(r["error"], str) else ""  # NULL reads as NaN beside text
        rows.append({
            "id": int(r["id"]),
            "started": f"{started:%d %b %Y, %H:%M}",
            "kind": r["kind"],
            "source": r["source"],
            "status": r["status"].capitalize() + (f": {error}" if error else ""),
            "took": took,
            "stocks": int(r["stocks"]),
            "scored": int(r["scored"]),
            "breakouts": int(r["breakouts"]),
            "failed": failed,
        })
    return rows


def _duration(seconds: float) -> str:
    minutes, seconds = divmod(round(seconds), 60)
    return f"{minutes} min {seconds} s" if minutes else f"{seconds} s"
