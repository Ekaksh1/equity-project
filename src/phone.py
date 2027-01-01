"""Messages to your phone: the paper portfolio's daily summary, and anything that went wrong.

They go through ntfy if it is set up, otherwise through WhatsApp. Neither set up means nothing is sent.
"""

from datetime import date
from typing import Optional

from src import database, ntfy, paper, whatsapp
from src.config import get_logger

logger = get_logger(__name__)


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


def send_daily() -> None:
    """Send the paper portfolio's latest day, once."""
    try:
        history, text = paper.days(), paper.message()
        if history and text:
            _once("daily", history[-1]["day"], text)
    except Exception as e:
        logger.warning(f"Phone message: could not send the daily message ({type(e).__name__})")


def send_problem(text: str, today: Optional[str] = None) -> None:
    """Say that something went wrong, at most once a day."""
    try:
        _once("problem", today or date.today().isoformat(), f"Equity project: {text}")
    except Exception as e:
        logger.warning(f"Phone message: could not send the problem message ({type(e).__name__})")
