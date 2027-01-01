"""The words and rows the pages show, worked out from results, runs and the watchlist.

Pure functions apart from ``daily_run_since``: no NiceGUI here, so all of it is tested directly.
"""

import json
import re
from datetime import datetime
from typing import Any, Optional

import pandas as pd

from src import bank_health, distress, pledges
from src.changes import RunChanges
from src.config import (
    BANK_DETAILS_COLUMN,
    BANK_QUARTER_COLUMN,
    BANK_SCORE_COLUMN,
    F_SCORE_COLUMN,
    F_SCORE_NOT_APPLICABLE,
    F_SCORE_STATUS_COLUMN,
    PLEDGE_COLUMN,
    PLEDGE_KIND_COLUMN,
    PLEDGE_QUARTER_COLUMN,
    Z_SCORE_COLUMN,
)
from src.models import SIGNALS
from src.results import day_change, signal_rows
from src.runner import LogLine, RunState

STRONG, WEAK = 7, 4  # verdict bands on the 0-9 F-Score: 7-9 strong, 4-6 mixed, 0-3 weak
CHIPS = ("all", "pick", "breakouts", "strong", "value", "near_high", "watching", "thin")
MAX_SCORE = 9


def score_bar_percent(score: float) -> float:
    """How full a score bar is drawn: the score's share of 9, from 0 to 100."""
    return round(max(0.0, min(100.0, 100 * float(score) / MAX_SCORE)), 2)


CHIP_LABELS = {"all": "All", "pick": "Main pick", "breakouts": "Breakouts", "strong": "F-Score 7+", "value": "Value", "near_high": "Near high",
               "watching": "Watching", "thin": "Thin trading"}
MINUS = "\u2212"
_DAY_FIRST = re.compile(r"^\d{1,2}[-/.]\d{1,2}[-/.]\d{4}")


def _missing(value: Any) -> bool:
    return value is None or (not isinstance(value, str) and pd.isna(value))


def short_date(value: Any) -> str:
    """'22 Dec', or '' when there is no date."""
    if _missing(value):
        return ""
    when = pd.to_datetime(value, errors="coerce")
    return "" if pd.isna(when) else f"{when.day} {when:%b}"


def signed_pct(percent: Optional[float]) -> str:
    """'+2.4%', '−0.8%' or '0.0%' from a percentage; '' when unknown."""
    if _missing(percent):
        return ""
    text = f"{abs(percent):.1f}%"
    if text == "0.0%":
        return text
    return f"+{text}" if percent > 0 else f"{MINUS}{text}"


def _score(stock: pd.Series) -> Optional[float]:
    value = stock.get(F_SCORE_COLUMN)
    return None if _missing(value) else float(value)


def _status(stock: pd.Series) -> str:
    value = stock.get(F_SCORE_STATUS_COLUMN)
    return "" if _missing(value) else str(value)


def bank_rows(stock: pd.Series) -> list[tuple[str, str, str]]:
    """A bank's five health checks as (name, result, figures), or [] when there are none."""
    text = stock.get(BANK_DETAILS_COLUMN)
    try:
        return [(str(name), str(result), str(figures)) for name, result, figures in json.loads(text)]
    except (TypeError, ValueError):
        return []


def _bank_score(stock: pd.Series) -> Optional[int]:
    value = stock.get(BANK_SCORE_COLUMN)
    return None if _missing(value) else int(value)


def table_label(stock: pd.Series) -> Optional[str]:
    """What the F-Score column says for a stock without a score, or None when it has one."""
    if _score(stock) is not None:
        return None
    bank = _bank_score(stock)
    if bank is not None:
        return f"Bank health {bank}/{bank_health.MAX_SCORE}"
    return "Not scored (bank, insurer or lender)" if _status(stock) == F_SCORE_NOT_APPLICABLE else "Not scored"


def verdict(stock: pd.Series) -> str:
    """One sentence on a stock's finances and breakout."""
    score = _score(stock)
    bank = _bank_score(stock)
    if score is None and bank is not None:
        unknown = sum(result == "unknown" for _, result, _ in bank_rows(stock))
        quarter = stock.get(BANK_QUARTER_COLUMN)
        when = "" if _missing(quarter) else f" ({pd.Timestamp(quarter):%b %Y} results)"
        return (f"Bank health: {bank} of {bank_health.MAX_SCORE} checks pass"
                + (f", {unknown} not known" if unknown else "") + f"{when}. {_breakout_text(stock)}")
    if score is None:
        status = _status(stock)
        if status == F_SCORE_NOT_APPLICABLE:
            return "Bank, insurer or lender: F-Score not used."
        return f"Not scored: {status.rstrip('.')}." if status else "Not scored yet."
    rows = signal_rows(stock)
    passes = sum(result == "pass" for _, result, _ in rows)
    unknown = sum(result == "unknown" for _, result, _ in rows)
    band = "Strong" if score >= STRONG else "Weak" if score < WEAK else "Mixed"
    if rows:
        checks = f"{passes} of {len(SIGNALS)} checks pass" + (f", {unknown} not known" if unknown else "")
    else:  # an older or imported workbook: the score without the nine results behind it
        checks = f"F-Score {score:g} of 9; the checks were not saved"
    return f"{band} finances: {checks}. {_breakout_text(stock)}"


def _breakout_text(stock: pd.Series) -> str:
    flag = stock.get("breakout")
    if _missing(flag) or not bool(flag):
        return "No breakout."
    date = short_date(stock.get("Classic Breakout Date"))
    return f"Breakout on {date}." if date else "Breakout."


def grouped_checks(rows: list[tuple[str, str, str]]) -> dict[str, list[tuple[str, str]]]:
    """Checks split into failing, passing and not known, each (name, figures) in signal order."""
    groups: dict[str, list[tuple[str, str]]] = {"failing": [], "passing": [], "unknown": []}
    key = {"fail": "failing", "pass": "passing"}
    for name, result, figures in rows:
        groups[key.get(result, "unknown")].append((name, figures))
    return groups


def chip_filter(df: pd.DataFrame, chip: str, watched: set[str]) -> pd.DataFrame:
    """The rows one quick filter keeps. An unknown chip keeps everything.

    Thin stocks (trading below the volume floor) show only under their own chip, and under
    Watching, since a watched stock was chosen on purpose.
    """
    thin = df["thin"].eq(True) if "thin" in df.columns else pd.Series(False, index=df.index)
    if chip == "thin":
        return df[thin]
    if df.empty or chip not in CHIPS:
        return df
    if chip == "watching":
        return df[df["symbol"].isin(watched)]
    df = df[~thin]
    if chip == "all":
        return df
    if chip == "breakouts":
        return df[df["breakout"].eq(True)]
    if chip == "strong":
        return df[pd.to_numeric(df[F_SCORE_COLUMN], errors="coerce") >= STRONG]
    if chip == "pick":
        return df[main_pick(df)]
    if chip == "near_high":
        return df[df["near_high"].eq(True)] if "near_high" in df.columns else df.iloc[0:0]
    return df[df["value"].eq(True)] if "value" in df.columns else df.iloc[0:0]


WEAK_WARNING = "Weak F-Score: weak stocks lagged in Indian studies"


def is_weak(score: Any) -> bool:
    """An F-Score of 0-3."""
    return not _missing(score) and float(score) < WEAK


def _signed(value: float) -> str:
    return f"{value:.2f}".replace("-", MINUS)


def _z_score(stock: pd.Series) -> Optional[float]:
    """The stock's Altman Z-Score, or None when it is not known or not used for this kind of company."""
    value = stock.get(Z_SCORE_COLUMN)
    if _missing(value) or not distress.applies(stock.get("sector"), stock.get("name")):
        return None
    return float(value)


def distress_warning(stock: pd.Series) -> str:
    """'Weak balance sheet: low Altman Z-Score (0.53)', or empty when there is nothing to warn about."""
    score = _z_score(stock)
    if score is None or score >= distress.WEAK_BELOW:
        return ""
    return f"Weak balance sheet: low Altman Z-Score ({_signed(score)})"


def z_score_text(stock: pd.Series) -> str:
    """The Z-Score for the figures list; empty when it is not known."""
    if not distress.applies(stock.get("sector"), stock.get("name")):
        return "Not used for this kind of company"
    score = _z_score(stock)
    if score is None:
        return ""
    return _signed(score) + (f", weak below {distress.WEAK_BELOW}" if score < distress.WEAK_BELOW else "")


def _pledge(stock: pd.Series) -> Optional[tuple[Optional[float], str, str]]:
    """(share, "pledged" or "pledged or otherwise tied up", "Sep 2026"), or None when not known.

    The share is None for a filing with no promoter holding.
    """
    value, quarter = stock.get(PLEDGE_COLUMN), stock.get(PLEDGE_QUARTER_COLUMN)
    if _missing(quarter):
        return None
    try:
        when = pd.Timestamp(quarter).strftime("%b %Y")
    except (TypeError, ValueError):
        return None
    words = "pledged or otherwise tied up" if stock.get(PLEDGE_KIND_COLUMN) == "encumbered" else "pledged"
    return (None if _missing(value) else float(value)), words, when


def _percent(share: float) -> str:
    return f"{share * 100:.1f}%" if share < 0.1 else f"{share * 100:.0f}%"


def pledge_warning(stock: pd.Series) -> str:
    """'Promoters have pledged 32% of their shares (Sep 2026)' at HIGH_AT or more; empty otherwise."""
    found = _pledge(stock)
    if found is None or found[0] is None or found[0] < pledges.HIGH_AT:
        return ""
    share, words, when = found
    return f"Promoters have {words} {_percent(share)} of their shares ({when})"


def pledge_text(stock: pd.Series) -> str:
    """The pledged share for the figures list; empty when it is not known."""
    found = _pledge(stock)
    if found is None:
        return ""
    share, words, when = found
    if share is None:
        return f"No promoter holding ({when})"
    return f"{_percent(share)} of promoter shares {words} ({when})"


def _flag(df: pd.DataFrame, column: str) -> pd.Series:
    return df[column].eq(True) if column in df.columns else pd.Series(False, index=df.index)


def main_pick(df: pd.DataFrame) -> pd.Series:
    """The main pick: F-Score 7+, and cheap by P/B or near the 52-week high; never a thin stock."""
    if df.empty or F_SCORE_COLUMN not in df.columns:
        return pd.Series(False, index=df.index)
    strong = pd.to_numeric(df[F_SCORE_COLUMN], errors="coerce") >= STRONG
    return strong & (_flag(df, "value") | _flag(df, "near_high")) & ~_flag(df, "thin")


def _why(value: bool, near: bool) -> str:
    return " and ".join((["cheap by P/B"] if value else []) + (["near 52-week high"] if near else []))


def pick_reason(stock: pd.Series) -> str:
    """'F-Score 8, cheap by P/B' for a main pick; empty for any other stock."""
    if not bool(main_pick(stock.to_frame().T).iloc[0]):
        return ""
    return f"F-Score {float(stock[F_SCORE_COLUMN]):g}, " + _why(stock.get("value") == True,  # noqa: E712
                                                               stock.get("near_high") == True)  # noqa: E712


def near_high_rows(df: pd.DataFrame, limit: int = 10) -> list[dict[str, Any]]:
    """Stocks within 10% of their 52-week high, closest first; thin stocks left out."""
    if df.empty or "near_high" not in df.columns:
        return []
    near = df[df["near_high"].eq(True) & ~df.get("thin", pd.Series(False, index=df.index)).eq(True)]
    near = near.sort_values("below_52w_high", kind="stable")
    return [{"symbol": r["symbol"], **_row_basics(r), "below": round(float(r["below_52w_high"]) * 100, 1)}
            for _, r in near.head(limit).iterrows()]


PICK_SCORE, PICKS_SHOWN = 8, 5  # Picks today: F-Score 8+ and near the 52-week high, top 5 shown


def today_pick_mask(df: pd.DataFrame) -> pd.Series:
    """True for every stock that passes Picks today (F-Score 8+, near the high, not thin)."""
    if df.empty or not {"near_high", F_SCORE_COLUMN} <= set(df.columns):
        return pd.Series(False, index=df.index)
    score = pd.to_numeric(df[F_SCORE_COLUMN], errors="coerce")
    return (score >= PICK_SCORE) & _flag(df, "near_high") & ~_flag(df, "thin")


def today_picks(df: pd.DataFrame, watched: set[str], limit: int = PICKS_SHOWN) -> dict[str, Any]:
    """Stocks with F-Score 8+ near their 52-week high; watched first, then closest. ``total`` counts all."""
    if df.empty or not {"near_high", "below_52w_high", F_SCORE_COLUMN} <= set(df.columns):
        return {"rows": [], "total": 0}
    passing = df[today_pick_mask(df)]
    passing = passing.assign(_watched=~passing["symbol"].isin(watched))
    passing = passing.sort_values(["_watched", "below_52w_high"], kind="stable")
    rows = [{"symbol": r["symbol"], **_row_basics(r), "below": round(float(r["below_52w_high"]) * 100, 1)}
            for _, r in passing.head(limit).iterrows()]
    return {"rows": rows, "total": len(passing)}


def chip_counts(df: pd.DataFrame, watched: set[str]) -> dict[str, int]:
    return {chip: len(chip_filter(df, chip, watched)) for chip in CHIPS}


def count_text(visible: pd.DataFrame, df: pd.DataFrame, chip: str) -> str:
    """'40 of 50 stocks, 1 breakout. 3 thin stocks hidden'."""
    breakouts = int(visible["breakout"].sum()) if not visible.empty and "breakout" in visible else 0
    text = f"{len(visible)} of {len(df)} stocks, {breakouts} breakout{'s' * (breakouts != 1)}"
    hidden = int(df["thin"].eq(True).sum()) if "thin" in df.columns and chip not in ("thin", "watching") else 0
    if hidden:
        text += f". {hidden} thin stock{'s' * (hidden != 1)} hidden"
    return text


def traded_value_text(value: Any, thin: Any) -> str:
    """'₹12.5 crore a day', with a note when it is below the volume floor."""
    if _missing(value):
        return ""
    return f"₹{float(value) / 1e7:,.1f} crore a day" + (", below the volume floor" if thin is True or thin == 1 else "")


def _row_basics(r: Any) -> dict[str, Any]:
    score, price = r.get(F_SCORE_COLUMN), r.get("current_price")
    change = day_change(price, r.get("previous_close"))
    return {
        "name": "" if _missing(r.get("name")) else str(r.get("name")),
        "score": None if _missing(score) else float(score),
        "price": None if _missing(price) else float(price),
        "day": None if change is None else round(change * 100, 2),
        "currency": None if _missing(r.get("currency")) else str(r.get("currency")),
    }


def breakouts_today(df: pd.DataFrame, changes: Optional[RunChanges]) -> list[dict[str, Any]]:
    """Every stock with a current breakout, highest F-Score first; ``new`` when the last run did not have it."""
    if df.empty or "breakout" not in df.columns:
        return []
    new = {s.symbol for s in changes.new_breakouts} if changes else set()
    rows = []
    for _, r in df[df["breakout"].eq(True)].iterrows():
        rows.append({"symbol": r["symbol"], **_row_basics(r), "date": short_date(r.get("Classic Breakout Date")),
                     "new": r["symbol"] in new})
    return sorted(rows, key=lambda row: -(row["score"] if row["score"] is not None else -1))


def watch_rows(watchlist: pd.DataFrame, df: Optional[pd.DataFrame]) -> list[dict[str, Any]]:
    """Each watched stock with its latest figures; ``missing`` when it is not in the results."""
    latest = df.set_index("symbol") if df is not None and not df.empty else pd.DataFrame()
    rows = []
    for item in watchlist.to_dict("records"):
        symbol = item["symbol"]
        note = "" if _missing(item.get("note")) else str(item.get("note"))
        if symbol in latest.index:
            stock = latest.loc[symbol]
            basics = _row_basics(stock)
            score_text = f"F-Score {basics['score']:g}" if basics["score"] is not None else (table_label(stock) or "")
            rows.append({"symbol": symbol, **basics, "score_text": score_text, "note": note, "missing": False,
                         "weak": is_weak(basics["score"]), "distress": distress_warning(stock),
                         "pledge": pledge_warning(stock)})
        else:
            rows.append({"symbol": symbol, "name": "", "score": None, "price": None, "day": None, "currency": None,
                         "score_text": "", "note": note, "missing": True, "weak": False, "distress": "",
                         "pledge": ""})
    return rows


def _when(value: Any, now: datetime) -> Optional[datetime]:
    if _missing(value):
        return None
    text = str(value).strip()
    if _DAY_FIRST.match(text):  # Task Scheduler's local format, such as 23-12-2026 16:15:00
        when = pd.to_datetime(text, errors="coerce", dayfirst=True)
    else:  # the run history's ISO times
        when = pd.to_datetime(text, errors="coerce")
    return None if pd.isna(when) else when.to_pydatetime()


def _day_words(when: datetime, now: datetime) -> str:
    days = (when.date() - now.date()).days
    day = {0: "today", -1: "yesterday", 1: "tomorrow"}.get(days, f"on {when.day} {when:%b}")
    return f"{day} at {when:%H:%M}"


def run_line(state: RunState, last_run: Optional[dict[str, Any]], list_name: str, schedule_on: bool,
             next_run: Optional[str], daily_since: Optional[str], now: datetime) -> tuple[str, bool]:
    """The status line above Today, and whether Run now can be pressed.

    A run started from the page comes first, then a daily run going in its own process,
    then the last run and the next daily run.
    """
    if state.running:
        if state.total:
            return f"{state.activity or state.title} {state.done} of {state.total}", False
        return f"Running: {state.title}", False
    since = _when(daily_since, now)
    if since:
        return f"Daily run in progress since {since:%H:%M}", False
    parts = []
    started = _when((last_run or {}).get("started_at"), now)
    if started:
        stocks = (last_run or {}).get("stocks")
        detail = ", ".join(p for p in (list_name, f"{int(stocks)} stocks" if not _missing(stocks) and stocks else "") if p)
        parts.append(f"Last run {_day_words(started, now)}" + (f", {detail}." if detail else "."))
        status = last_run.get("status")
        if status in ("interrupted", "running"):  # running here means nothing is: it was cut off
            parts.append("Cut off.")
        elif status == "failed":
            parts.append("Failed.")
    else:
        parts.append("No runs yet.")
    if not schedule_on:
        parts.append("Daily run is off.")
    else:
        upcoming = _when(next_run, now) if next_run and next_run.strip().upper() not in ("N/A", "NAN") else None
        if upcoming:
            parts.append(f"Next run {_day_words(upcoming, now)}.")
    return " ".join(parts), True


STEP_COUNT_WORDS = {  # step number: (one, many)
    0: ("stock fetched", "stocks fetched"),
    1: ("stock scored", "stocks scored"),
    2: ("breakout", "breakouts"),
    3: ("swing level", "swing levels"),
}


def _duration(seconds: Optional[float]) -> str:
    if seconds is None:
        return ""
    if seconds < 1:
        return "under 1 s"
    whole = int(round(seconds))
    return f"{whole} s" if whole < 60 else f"{whole // 60} min {whole % 60} s"


def step_rows(state: RunState) -> list[tuple[str, str, str, str, str]]:
    """For each step of the run: status, name, status word, time taken, and a detail."""
    rows = []
    for s in state.steps:
        if s.status == "done" and s.count is not None:
            one, many = STEP_COUNT_WORDS.get(s.number, ("record", "records"))
            detail = f"{s.count} {one if s.count == 1 else many}"
        elif s.status == "failed":
            detail = s.error
        elif s.status == "running" and state.total:
            detail = f"{state.activity} {state.done} of {state.total}"
        else:
            detail = ""
        rows.append((s.status, s.name, s.status.capitalize(), _duration(s.seconds), detail))
    return rows


STEPS_SHOWN_FOR_MINUTES = 30


def show_steps(state: RunState, now: datetime) -> bool:
    """Whether Today shows the step list: during a run, and for a while after one."""
    if not state.steps:
        return False
    if state.running:
        return True
    return state.finished is not None and (now - state.finished).total_seconds() <= STEPS_SHOWN_FOR_MINUTES * 60


def log_line_text(line: LogLine) -> str:
    return f"{line.time}  {line.message}"


def daily_run_since() -> Optional[str]:
    """When the run going in another process (such as the daily run) started, or None."""
    from src import database, pipeline, runner

    if runner.get_state().running or not pipeline.run_lock_held():
        return None
    runs = database.recent_runs(limit=5)
    going = runs[runs["status"] == "running"] if not runs.empty else runs
    return None if going.empty else str(going.iloc[0]["started_at"])


def today_state(list_chosen: bool, has_results: bool, finished_runs: int) -> str:
    """Which Today layout to show: no_list, no_results, one_run or ready."""
    if not list_chosen:
        return "no_list"
    if not has_results:
        return "no_results"
    return "one_run" if finished_runs < 2 else "ready"


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def thin_symbols(df: pd.DataFrame) -> set[str]:
    """Stocks trading below the volume floor in these results."""
    if "thin" not in df.columns or df.empty:
        return set()
    return set(df.loc[df["thin"].eq(True), "symbol"].astype(str))


def ordered_score_changes(changes: RunChanges, watched: set[str], hidden: Optional[set[str]] = None) -> list:
    """Score changes with watched stocks first, then the biggest moves; lost or new scores count as big.

    Stocks in ``hidden`` (thin ones) are left out unless watched.
    """
    def size(change) -> float:
        if change.before is None or change.after is None:
            return float("inf")
        return abs(change.after - change.before)

    skip = (hidden or set()) - watched
    kept = [c for c in changes.score_changes if c.symbol not in skip]
    return sorted(kept, key=lambda c: (c.symbol not in watched, -size(c)))


def _score_sentence(change) -> str:
    name = change.name or change.symbol
    if change.after is None:
        return f"{name} lost its F-Score"
    if change.before is None:
        return f"{name} now has an F-Score of {change.after:g}"
    verb = "rose" if change.after > change.before else "fell"
    return f"{name} {verb} from {change.before:g} to {change.after:g}"


def change_summary(changes: RunChanges, watched: set[str]) -> str:
    """One or two sentences on what changed since the run before the latest."""
    if changes.previous is None:
        return "This is the first saved run. Run again on the next trading day to see what changed."
    if changes.nothing_changed:
        date = short_date(changes.previous.get("started_at"))
        since = f" since the run on {date}" if date else ""
        return f"Nothing changed{since}: no new or ended breakouts, and every F-Score is the same."
    parts = []
    if changes.new_breakouts:
        parts.append(_plural(len(changes.new_breakouts), "new breakout", "new breakouts") + ".")
    if changes.ended_breakouts:
        parts.append(_plural(len(changes.ended_breakouts), "breakout", "breakouts") + " ended.")
    if changes.score_changes:
        first, *rest = ordered_score_changes(changes, watched)
        more = f", and {len(rest)} more F-Score{'' if len(rest) == 1 else 's'} changed" if rest else ""
        parts.append(_score_sentence(first) + more + ".")
    if changes.added:
        parts.append(_plural(len(changes.added), "stock", "stocks") + " added.")
    if changes.removed:
        parts.append(_plural(len(changes.removed), "stock", "stocks") + " removed.")
    return " ".join(parts)


def later_sections(changes: Optional[RunChanges]) -> list[str]:
    """Which lower parts of "Since the last run" have something to show, in page order.
    Stocks that could not be fetched are listed even after the first run."""
    if changes is None:
        return []
    parts = []
    if changes.previous is not None:
        parts += [name for name in ("score_changes", "added", "removed") if getattr(changes, name)]
    if changes.not_fetched:
        parts.append("not_fetched")
    return parts
