"""Scan settings the owner can change: the cutoffs, the volume floor, and the moving-average and swing windows.

Saved in data/settings.json and read fresh by every run. For each setting the value used is,
first to last: one given on the command line for this run, an environment variable (only
F1_MCAP_THRESHOLD has one), the saved value, then the default.
"""

import json
import math
import os
from dataclasses import asdict, dataclass, fields, replace
from typing import Any, Optional

from src.config import DATA_DIR, F1_THRESHOLD, env_number, get_logger

logger = get_logger(__name__)

SETTINGS_FILE = DATA_DIR / "settings.json"


@dataclass(frozen=True)
class ScanSettings:
    f_score_cutoff: int = int(F1_THRESHOLD)  # the breakout scan looks at this F-Score or more
    mcap_cutoff: float = 10e9  # rupees (₹1,000 crore); stocks at or below it are not scored
    fast_window: int = 20  # days in the fast moving average
    slow_window: int = 50  # days in the slow moving average
    swing_window: int = 5  # days on each side of a swing high or low
    volume_floor: float = 10e7  # rupees a day (₹10 crore); stocks trading less are "thin" (0 turns it off)


@dataclass(frozen=True)
class Limit:
    label: str
    low: float
    high: float = math.inf
    whole: bool = True
    env: Optional[str] = None


LIMITS: dict[str, Limit] = {
    "f_score_cutoff": Limit("F-Score cutoff", 0, 9),
    "mcap_cutoff": Limit("Market-cap cutoff", 0, whole=False, env="F1_MCAP_THRESHOLD"),
    "fast_window": Limit("Fast moving average", 5, 100),
    "slow_window": Limit("Slow moving average", 10, 250),
    "swing_window": Limit("Swing window", 2, 20),
    "volume_floor": Limit("Volume floor", 0, whole=False),
}
NAMES = tuple(f.name for f in fields(ScanSettings))

_run_values: dict[str, Any] = {}  # from the command line, for this process only


class SettingsError(ValueError):
    """Values that cannot be used; the message lists each problem."""


def _check_one(name: str, value: Any) -> Any:
    """The value as an int or float, or raise SettingsError saying what is wrong."""
    if name not in LIMITS:
        raise SettingsError(f"Unknown setting: {name}")
    limit = LIMITS[name]
    if isinstance(value, bool):
        raise SettingsError(f"{limit.label} must be a number")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise SettingsError(f"{limit.label} must be a number") from None
    if not math.isfinite(number):
        raise SettingsError(f"{limit.label} must be a number")
    if limit.whole and not number.is_integer():
        raise SettingsError(f"{limit.label} must be a whole number")
    if number < limit.low or number > limit.high:
        if math.isinf(limit.high):
            raise SettingsError(f"{limit.label} must be {limit.low:g} or more")
        raise SettingsError(f"{limit.label} must be from {limit.low:g} to {limit.high:g}")
    return int(number) if limit.whole else number


def _check_all(values: dict[str, Any]) -> dict[str, Any]:
    clean, errors = {}, []
    for name, value in values.items():
        try:
            clean[name] = _check_one(name, value)
        except SettingsError as e:
            errors.append(str(e))
    if errors:
        raise SettingsError("; ".join(errors))
    return clean


def _check_together(combined: ScanSettings) -> None:
    if combined.fast_window >= combined.slow_window:
        raise SettingsError("The fast moving average must be shorter than the slow one "
                            f"({combined.fast_window} days is not shorter than {combined.slow_window})")


def _saved(problems: Optional[list[str]] = None) -> dict[str, Any]:
    """Saved values that can be used; others are left out and described in ``problems``."""
    problems = [] if problems is None else problems
    if not SETTINGS_FILE.exists():
        return {}
    try:
        raw = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            raise ValueError("not a set of names and values")
    except (OSError, ValueError) as e:
        problems.append(f"{SETTINGS_FILE.name} could not be read ({e}); using the defaults")
        return {}
    good = {}
    for name, value in raw.items():
        try:
            good[name] = _check_one(name, value)
        except SettingsError as e:
            problems.append(f"Saved setting ignored: {e}")
    return good


def _environment(problems: Optional[list[str]] = None) -> dict[str, Any]:
    problems = [] if problems is None else problems
    found = {}
    for name, limit in LIMITS.items():
        if limit.env and (os.getenv(limit.env) or "").strip():
            before = len(problems)
            value = env_number(limit.env, getattr(ScanSettings(), name), low=limit.low, high=limit.high,
                               problems=problems)
            if len(problems) == before:
                found[name] = value
    return found


def _layers(problems: Optional[list[str]] = None) -> list[tuple[str, dict[str, Any]]]:
    return [("saved", _saved(problems)), ("environment", _environment(problems)), ("command line", dict(_run_values))]


def current() -> ScanSettings:
    """The settings a run uses now. Windows that do not fit together fall back to the defaults."""
    combined = _combined()
    try:
        _check_together(combined)
    except SettingsError as e:
        logger.warning(f"{e}; using the default windows")
        combined = replace(combined, fast_window=ScanSettings.fast_window, slow_window=ScanSettings.slow_window)
    return combined


def _combined() -> ScanSettings:
    values = asdict(ScanSettings())
    for _, layer in _layers():
        values.update(layer)
    return ScanSettings(**values)


def sources() -> dict[str, str]:
    """Where each value comes from: default, saved, environment or command line."""
    out = dict.fromkeys(NAMES, "default")
    for source, layer in _layers():
        out.update(dict.fromkeys(layer, source))
    return out


def problems() -> list[str]:
    """Saved or environment values that are being ignored, and why."""
    found: list[str] = []
    _layers(found)
    return found


def save(values: dict[str, Any]) -> ScanSettings:
    """Check ``values`` and save them over the earlier saved values; nothing is saved on an error."""
    clean = _check_all(values)
    merged = {**_saved(), **clean}
    _check_together(ScanSettings(**{**asdict(ScanSettings()), **merged}))
    defaults = asdict(ScanSettings())
    merged = {name: value for name, value in merged.items() if value != defaults[name]}  # defaults need no saving
    SETTINGS_FILE.parent.mkdir(parents=True, exist_ok=True)
    SETTINGS_FILE.write_text(json.dumps(merged, indent=2), encoding="utf-8")
    logger.info(f"Saved scan settings: {merged}")
    return current()


def reset() -> None:
    """Go back to the defaults by deleting the saved values."""
    SETTINGS_FILE.unlink(missing_ok=True)


def use_for_this_run(values: dict[str, Any]) -> ScanSettings:
    """Use ``values`` until clear_run_values() or the process ends, without saving them."""
    clean = _check_all(values)
    before = dict(_run_values)
    _run_values.update(clean)
    try:
        _check_together(_combined())
    except SettingsError:
        _run_values.clear()
        _run_values.update(before)
        raise
    return current()


def clear_run_values() -> None:
    _run_values.clear()


def as_record() -> dict[str, Any]:
    """The values in use, for the run history."""
    return asdict(current())
