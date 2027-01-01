"""Sends a message to your phone as a notification through ntfy (https://ntfy.sh).

ntfy is free and needs no account: whoever knows the channel name can read it, so the name is
random and works like a password. It stays in data/ntfy.json, which git ignores, and is never
logged. ntfy's server sees the text and keeps it for 12 hours. Not set up means nothing is sent.
"""

import json
import secrets
import urllib.error
import urllib.request
from typing import Optional

from src.config import DATA_DIR, get_logger

logger = get_logger(__name__)

SETTINGS_FILE = DATA_DIR / "ntfy.json"
_URL = "https://ntfy.sh/"
_LETTERS = "abcdefghjkmnpqrstuvwxyz23456789"  # none that look alike, as the name is typed on a phone
_MAX_BYTES = 4096  # ntfy turns anything longer into a file


def make_settings_file() -> None:
    """Make a random channel; one that exists is left alone."""
    if not SETTINGS_FILE.exists():
        parts = ["".join(secrets.choice(_LETTERS) for _ in range(4)) for _ in range(4)]
        SETTINGS_FILE.write_text(json.dumps({"channel": "-".join(["equity", *parts])}, indent=2) + "\n", encoding="utf-8")


def _channel() -> Optional[str]:
    try:
        saved = json.loads(SETTINGS_FILE.read_text(encoding="utf-8-sig"))  # Notepad may add a BOM
        return str(saved.get("channel") or "").strip() or None
    except FileNotFoundError:
        return None
    except (OSError, ValueError, AttributeError):
        logger.warning("ntfy: data/ntfy.json is not readable, so nothing is sent")
        return None


def is_set_up() -> bool:
    return _channel() is not None


def _fit(text: str) -> str:
    data = text.encode("utf-8")
    if len(data) <= _MAX_BYTES:
        return text
    return data[:_MAX_BYTES - len("…".encode())].decode("utf-8", "ignore") + "…"


def send(text: str) -> bool:
    """Send one message. False when not set up or refused; never raises for either."""
    channel = _channel()
    if channel is None:
        return False
    body = json.dumps({"topic": channel, "title": "Equity project", "message": _fit(text)}).encode("utf-8")
    request = urllib.request.Request(_URL, data=body, headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(request, timeout=60):
            return True
    except urllib.error.HTTPError as e:
        logger.warning(f"ntfy: the message was refused with error {e.code}")
    except Exception as e:  # only the kind, so the channel name can never be logged
        logger.warning(f"ntfy: could not send the message ({type(e).__name__})")
    return False
