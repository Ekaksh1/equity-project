"""Runs the pipeline in a background thread so the dashboard stays responsive."""

import logging
import threading
import time
from collections import deque
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Optional

from src.config import get_logger
from src.pipeline import STEP_NAMES, report_progress, report_steps, run_full_pipeline, run_step

logger = get_logger(__name__)

STEP_TITLES = STEP_NAMES
THREAD_NAME = "pipeline-run"
LOG_LINES = 50  # kept per run; the page shows the last few


@dataclass(frozen=True)
class StepState:
    """One step of a run: waiting, running, done, failed or not run (after an earlier failure)."""

    number: int
    name: str
    status: str = "waiting"
    count: Optional[int] = None
    error: str = ""
    seconds: Optional[float] = None


@dataclass(frozen=True)
class LogLine:
    time: str  # HH:MM:SS
    level: str  # INFO, WARNING, ERROR...
    message: str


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
    steps: tuple[StepState, ...] = ()
    log: tuple[LogLine, ...] = ()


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
        numbers = list(STEP_TITLES) if step is None else [step]
        _state = RunState(running=True, title=title, activity="Starting",
                          steps=tuple(StepState(n, STEP_TITLES[n]) for n in numbers))
    threading.Thread(target=_work, args=(step, csv_path), name=THREAD_NAME, daemon=True).start()
    return True


def _on_step(number: int, status: str, value: Any, started: dict[int, float]) -> None:
    """Record a step event from the pipeline in the run's step list."""
    global _state
    now = time.monotonic()
    if status == "running":
        started[number] = now
    seconds = None if status == "running" else now - started.get(number, now)
    with _lock:
        steps = []
        for s in _state.steps:
            if s.number == number:
                s = replace(s, status=status, seconds=seconds,
                            count=value if status == "done" else None,
                            error=value if status == "failed" else "")
            elif status == "failed" and s.status == "waiting":
                s = replace(s, status="not run")
            steps.append(s)
        _state = replace(_state, steps=tuple(steps))


class _RunLog(logging.Handler):
    """Keeps the log lines written by the run's own thread."""

    def __init__(self) -> None:
        super().__init__(logging.INFO)
        self.lines: deque[LogLine] = deque(maxlen=LOG_LINES)

    def emit(self, record: logging.LogRecord) -> None:
        if record.threadName != THREAD_NAME:
            return
        try:
            line = LogLine(time.strftime("%H:%M:%S", time.localtime(record.created)), record.levelname,
                           record.getMessage())
        except Exception:  # a bad log call must never stop the run
            return
        self.lines.append(line)
        _update(log=tuple(self.lines))


def _work(step: Optional[int], csv_path: Optional[Path]) -> None:
    failures: dict[str, str] = {}
    outcome: dict[str, Any] = {}
    started: dict[int, float] = {}
    run_log = _RunLog()
    logging.getLogger().addHandler(run_log)
    try:
        with report_progress(lambda activity, done, total, symbol: _update(
            activity=activity, done=done, total=total, symbol=symbol
        )), report_steps(lambda number, status, value: _on_step(number, status, value, started)):
            if step is None:
                result = run_full_pipeline(csv_path, source="dashboard")
                failures = result["step0_failed"]
                outcome["summary"] = (
                    f"{result['step1_f1_scores']} stocks scored, {result['step2_breakouts']} breakouts, "
                    f"{result['step3_swings']} swing levels, {result['step4_pledges']} pledges read, "
                    f"{result['step5_bank_results']} bank results read"
                )
            else:
                outcome["summary"] = f"{run_step(step, csv_path, failures=failures, source='dashboard')} records"
    except Exception as e:
        logger.error(f"Run failed: {e}")
        outcome["error"] = str(e) or type(e).__name__
    finally:
        logging.getLogger().removeHandler(run_log)
        if "error" in outcome:  # steps that never started did not run
            outcome["steps"] = tuple(replace(s, status="not run") if s.status in ("waiting", "running") else s
                                     for s in _state.steps)
        _update(running=False, finished=datetime.now(), failures=failures, symbol="", **outcome)


def wait(timeout: float = 30, poll: Callable[[float], None] = threading.Event().wait) -> RunState:
    """Block until the current run ends. Used by tests."""
    waited = 0.0
    while _state.running and waited < timeout:
        poll(0.02)
        waited += 0.02
    return _state
