"""Runs the pipeline in a background thread so the dashboard stays responsive."""

import threading
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from src.config import get_logger
from src.pipeline import report_progress, run_full_pipeline, run_step

logger = get_logger(__name__)

STEP_TITLES = {0: "Company info", 1: "F-Scores", 2: "Breakouts", 3: "Swing levels"}


@dataclass(frozen=True)
class RunState:
    """Snapshot of the current or last run in this session."""

    running: bool = False
    title: str = ""
    activity: str = ""
    symbol: str = ""
    done: int = 0
    total: int = 0
    finished: Optional[datetime] = None
    summary: str = ""
    error: str = ""
    failures: dict[str, str] = field(default_factory=dict)


_lock = threading.Lock()
_state = RunState()


def get_state() -> RunState:
    return _state


def _update(**changes: Any) -> None:
    global _state
    with _lock:
        _state = replace(_state, **changes)


def start(step: Optional[int] = None, csv_path: Optional[Path] = None) -> bool:
    """Start the full pipeline, or one step. Returns False if a run is already going."""
    global _state
    with _lock:
        if _state.running:
            return False
        title = "Full analysis" if step is None else STEP_TITLES[step]
        _state = RunState(running=True, title=title, activity="Starting")
    threading.Thread(target=_work, args=(step, csv_path), name="pipeline-run", daemon=True).start()
    return True


def _work(step: Optional[int], csv_path: Optional[Path]) -> None:
    failures: dict[str, str] = {}
    outcome: dict[str, Any] = {}
    try:
        with report_progress(lambda activity, done, total, symbol: _update(
            activity=activity, done=done, total=total, symbol=symbol
        )):
            if step is None:
                result = run_full_pipeline(csv_path)
                failures = result["step0_failed"]
                outcome["summary"] = (
                    f"{result['step1_f1_scores']} stocks scored, {result['step2_breakouts']} breakouts, "
                    f"{result['step3_swings']} swing levels"
                )
            else:
                outcome["summary"] = f"{run_step(step, csv_path, failures=failures)} records"
    except Exception as e:
        logger.error(f"Run failed: {e}")
        outcome["error"] = str(e) or type(e).__name__
    finally:
        _update(running=False, finished=datetime.now(), failures=failures, symbol="", **outcome)


def wait(timeout: float = 30, poll: Callable[[float], None] = threading.Event().wait) -> RunState:
    """Block until the current run ends. Used by tests."""
    waited = 0.0
    while _state.running and waited < timeout:
        poll(0.02)
        waited += 0.02
    return _state
