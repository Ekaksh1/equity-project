"""Sends the paper portfolio's daily summary to your own WhatsApp through CallMeBot.

CallMeBot is a free, unofficial service for messages to yourself. It sees the phone number
and the text. Both the number and the key stay in data/whatsapp.json, which git ignores,
and neither is ever logged. Not set up means nothing is sent.
"""

import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import date
from typing import Optional

from src import database, paper
from src.config import DATA_DIR, get_logger

logger = get_logger(__name__)

SETTINGS_FILE = DATA_DIR / "whatsapp.json"
_URL = "https://api.callmebot.com/whatsapp.php"


def make_settings_file() -> None:
    """Write a blank settings file to fill in; one that exists is left alone."""
    if not SETTINGS_FILE.exists():
        SETTINGS_FILE.write_text(json.dumps({"phone": "", "apikey": ""}, indent=2) + "\n", encoding="utf-8")


def _settings() -> Optional[tuple[str, str]]:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
        phone, key = re.sub(r"[\s-]", "", str(saved.get("phone") or "")), str(saved.get("apikey") or "").strip()
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        logger.warning("WhatsApp: data/whatsapp.json is not readable, so nothing is sent")
        return None
    return (phone, key) if phone and key else None


def is_set_up() -> bool:
    return _settings() is not None


def send(text: str) -> bool:
    """Send one message. False when not set up or refused; never raises for either."""
    settings = _settings()
    if settings is None:
        return False
    query = urllib.parse.urlencode({"phone": settings[0], "text": text, "apikey": settings[1]})
    try:
        with urllib.request.urlopen(f"{_URL}?{query}", timeout=60) as response:
            status, body = response.status, response.read().decode("utf-8", "replace").lower()
    except urllib.error.HTTPError as e:
        logger.warning(f"WhatsApp: CallMeBot answered with error {e.code}")
        return False
    except Exception as e:  # only the kind: the details can hold the address with the key in it
        logger.warning(f"WhatsApp: could not reach CallMeBot ({type(e).__name__})")
        return False
    if status != 200 or "invalid" in body or "error" in body:
        logger.warning(f"WhatsApp: CallMeBot did not accept the message (status {status}); check the number and key")
        return False
    return True


def _once(kind: str, day: str, text: str) -> None:
    """Send unless this kind already went out for the day; a failed send can be tried again."""
    with database.get_connection() as conn:
        conn.execute("CREATE TABLE IF NOT EXISTS whatsapp_sent (kind TEXT PRIMARY KEY, day TEXT NOT NULL)")
        row = conn.execute("SELECT day FROM whatsapp_sent WHERE kind = ?", (kind,)).fetchone()
    if row and row["day"] >= day:
        return
    if send(text):
        with database.get_connection() as conn:
            conn.execute("INSERT OR REPLACE INTO whatsapp_sent VALUES (?, ?)", (kind, day))
        logger.info(f"WhatsApp: sent the {kind} message for {day}")


def send_daily() -> None:
    """Send the paper portfolio's latest day, once."""
    try:
        history, text = paper.days(), paper.message()
        if history and text:
            _once("daily", history[-1]["day"], text)
    except Exception as e:
        logger.warning(f"WhatsApp: could not send the daily message ({type(e).__name__})")


def send_problem(text: str, today: Optional[str] = None) -> None:
    """Say that something went wrong, at most once a day."""
    try:
        _once("problem", today or date.today().isoformat(), f"Equity project: {text}")
    except Exception as e:
        logger.warning(f"WhatsApp: could not send the problem message ({type(e).__name__})")
