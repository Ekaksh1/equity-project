"""Compares the latest saved run with the one before it: what the dashboard calls "What changed"."""

import json
import math
from dataclasses import dataclass, field
from typing import Any, Optional

import pandas as pd

from src import database, settings


@dataclass
class Stock:
    symbol: str
    name: str


@dataclass
class ScoreChange:
    symbol: str
    name: str
    before: Optional[float]
    after: Optional[float]
    status: str  # the latest F-Score status, which explains a missing score
    flipped: list[tuple[str, str, str]] = field(default_factory=list)  # (signal, before, after)

    @property
    def crossed(self) -> str:
        """Whether the score crossed the breakout scan's cutoff."""
        was, now = _above(self.before), _above(self.after)
        if was == now or now is None:
            return ""
        cutoff = settings.current().f_score_cutoff
        return f"now {cutoff} or more" if now else f"now below {cutoff}"


@dataclass
class RunChanges:
    latest: dict[str, Any]
    previous: Optional[dict[str, Any]] = None
    new_breakouts: list[Stock] = field(default_factory=list)
    ended_breakouts: list[Stock] = field(default_factory=list)
    score_changes: list[ScoreChange] = field(default_factory=list)
    added: list[Stock] = field(default_factory=list)
    removed: list[Stock] = field(default_factory=list)
    not_fetched: dict[str, str] = field(default_factory=dict)

    @property
    def nothing_changed(self) -> bool:
        return not (self.new_breakouts or self.ended_breakouts or self.score_changes or self.added or self.removed)


def _above(score: Optional[float]) -> Optional[bool]:
    return None if score is None else score >= settings.current().f_score_cutoff


def _number(value: Any) -> Optional[float]:
    return None if value is None or pd.isna(value) else float(value)


def _signals(raw: Any) -> dict[str, str]:
    return json.loads(raw) if isinstance(raw, str) else {}


def _stock(row: pd.Series) -> Stock:
    name = row.get("name")
    return Stock(str(row["symbol"]), str(name) if isinstance(name, str) else "")


def compare(latest: pd.DataFrame, previous: pd.DataFrame) -> dict[str, list]:
    """Compare two runs' stocks (rows from the run_stocks table)."""
    new = latest.set_index("symbol", drop=False)
    old = previous.set_index("symbol", drop=False)
    both = [s for s in new.index if s in old.index]
    out: dict[str, list] = {
        "added": [_stock(new.loc[s]) for s in new.index if s not in old.index],
        "removed": [_stock(old.loc[s]) for s in old.index if s not in new.index],
        "new_breakouts": [], "ended_breakouts": [], "score_changes": [],
    }
    for symbol in both:
        now, was = new.loc[symbol], old.loc[symbol]
        if now["breakout"] and not was["breakout"]:
            out["new_breakouts"].append(_stock(now))
        elif was["breakout"] and not now["breakout"]:
            out["ended_breakouts"].append(_stock(now))
        before, after = _number(was["standard_score"]), _number(now["standard_score"])
        if before == after or (before is not None and after is not None and math.isclose(before, after)):
            continue
        old_signals, new_signals = _signals(was["signals"]), _signals(now["signals"])
        flipped = [
            (name, old_signals[name], value) for name, value in new_signals.items()
            if name in old_signals and old_signals[name] != value
        ]
        status = now["f_score_status"] if isinstance(now["f_score_status"], str) else ""
        out["score_changes"].append(ScoreChange(symbol, _stock(now).name, before, after, status, flipped))
    # Biggest moves first; scores that appeared or disappeared after those.
    out["score_changes"].sort(key=lambda c: -abs(c.after - c.before) if None not in (c.before, c.after) else 0)
    return out


def latest_changes(db_path=None) -> Optional[RunChanges]:
    """What changed in the latest finished run, or None if nothing has been saved yet."""
    runs = database.finished_runs(2, db_path)
    if not runs:
        return None
    latest = runs[0]
    changes = RunChanges(latest=latest, not_fetched=json.loads(latest["failures"] or "{}"))
    if len(runs) == 2:
        changes.previous = runs[1]
        parts = compare(database.run_stocks(latest["id"], db_path), database.run_stocks(runs[1]["id"], db_path))
        for key, value in parts.items():
            setattr(changes, key, value)
    return changes
