"""Messages to your phone: the daily summary, and anything that went wrong.

They go through ntfy if it is set up, otherwise through WhatsApp. Neither set up means nothing is sent.
"""

from datetime import date, datetime
from typing import Optional

from src import database, ntfy, paper, whatsapp
from src.config import get_logger

logger = get_logger(__name__)

_MAX_NAMES = 20  # breakouts listed by name


def send(text: str) -> bool:
    return ntfy.send(text) if ntfy.is_set_up() else whatsapp.send(text)


def _once(kind: str, day: str, text: str) -> None:
    """Send unless this kind already went out for the day; a failed send can be tried again."""
    with database.get_connection() as conn:  # the table is named after the first way there was to send
        conn.execute("CREATE TABLE IF NOT EXISTS whatsapp_sent (kind TEXT PRIMARY KEY, day TEXT NOT NULL)")
        row = conn.execute("SELECT day FROM whatsapp_sent WHERE kind = ?", (kind,)).fetchone()
    if row and row["day"] >= day:
        return
    if send(text):
        with database.get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO whatsapp_sent VALUES (?, ?)", (kind, day))
        logger.info(f"Phone message: sent the {kind} message for {day}")


def _count(number: int, thing: str) -> str:
    return f"{number} {thing}{'' if number == 1 else 's'}"


def _run_details() -> str:
    """The latest full analysis in two lines; empty if there is none or it cannot be read."""
    try:
        run = next((r for r in database.finished_runs(limit=50) if r["kind"] == "Full analysis"), None)
        if run is None:
            return ""
        stocks = database.run_stocks(run["id"])
        names = [s.removesuffix(".NS") for s in stocks.loc[stocks["breakout"] == 1, "symbol"]]
        more = f" and {len(names) - _MAX_NAMES} more" if len(names) > _MAX_NAMES else ""
        breakouts = f"{_count(len(names), 'breakout')}: {', '.join(names[:_MAX_NAMES])}{more}" if names else "No breakouts"
        return (f"Run of {datetime.fromisoformat(run['started_at']):%d %b}: {stocks['standard_score'].notna().sum()} of "
                f"{_count(len(stocks), 'stock')} scored, {_count(int((stocks['main_pick'] == 1).sum()), 'main pick')}\n{breakouts}\n\n")
    except Exception as e:
        logger.warning(f"Phone message: left out the run details ({type(e).__name__})")
        return ""


def send_daily() -> None:
    """Send the latest run and the paper portfolio's latest day, once."""
    try:
        history, text = paper.days(), paper.message()
        if history and text:
            _once("daily", history[-1]["day"], _run_details() + text)
    except Exception as e:
        logger.warning(f"Phone message: could not send the daily message ({type(e).__name__})")


def send_problem(text: str, today: Optional[str] = None) -> None:
    """Say that something went wrong, at most once a day."""
    try:
        _once("problem", today or date.today().isoformat(), f"Equity project: {text}")
    except Exception as e:
        logger.warning(f"Phone message: could not send the problem message ({type(e).__name__})")
