"""Daily copies of the database, so a broken or deleted history.db can be put back."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional, Union

from src import database
from src.config import get_logger

logger = get_logger(__name__)

KEEP = 7  # the newest, however close together
KEEP_WEEKS = 8  # and the newest of each of the last weeks that have one
PREFIX = "history_"
STAMP = "%Y%m%d_%H%M%S"

PathLike = Optional[Union[str, Path]]


def _db(db_path: PathLike) -> Path:
    return Path(db_path) if db_path else Path(database.DB_PATH)


def _folder(folder: PathLike) -> Path:
    return Path(folder) if folder else Path(database.DB_PATH).parent / "backups"


def _when(path: Path) -> Optional[datetime]:
    try:
        return datetime.strptime(path.stem[len(PREFIX):], STAMP)
    except ValueError:
        return None


def backups(folder: PathLike = None) -> list[Path]:
    """The backups in ``folder``, newest first. Other files there are ignored."""
    found = [p for p in _folder(folder).glob(f"{PREFIX}*.db") if _when(p)]
    return sorted(found, key=_when, reverse=True)


def latest(folder: PathLike = None) -> Optional[datetime]:
    found = backups(folder)
    return _when(found[0]) if found else None


def _to_keep(found: list[Path]) -> set[Path]:
    weeks: dict[tuple[int, int], Path] = {}
    for path in found:  # newest first
        weeks.setdefault(_when(path).isocalendar()[:2], path)
    return set(found[:KEEP]) | set(list(weeks.values())[:KEEP_WEEKS])


def make_backup(db_path: PathLike = None, folder: PathLike = None, now: Optional[datetime] = None) -> Path:
    """Copy the database with SQLite's backup API (safe while the app has it open); then remove old copies."""
    source_path, target_dir = _db(db_path), _folder(folder)
    if not source_path.exists():
        raise FileNotFoundError("No database yet; it is made by the first run.")
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / f"{PREFIX}{(now or datetime.now()).strftime(STAMP)}.db"
    partial = target.with_suffix(".tmp")
    source = sqlite3.connect(source_path, timeout=10)
    try:
        dest = sqlite3.connect(partial)
        try:
            source.backup(dest)
        finally:
            dest.close()
    finally:
        source.close()
    partial.replace(target)
    found = backups(target_dir)
    for old in set(found) - _to_keep(found):
        old.unlink(missing_ok=True)
    logger.info(f"Backed up the database to {target.name}")
    return target


def backup_if_due(db_path: PathLike = None, folder: PathLike = None, now: Optional[datetime] = None,
                  new_results: bool = False) -> Optional[Path]:
    """Back up if there is a database and no backup today, or a run has just added results."""
    if not _db(db_path).exists():
        return None
    now = now or datetime.now()
    last = latest(folder)
    if last and last.date() == now.date() and not new_results:
        return None
    return make_backup(db_path, folder, now)


def summary(folder: PathLike = None) -> str:
    found = backups(folder)
    if not found:
        return "No backup yet. The daily run makes one each day."
    return f"Last backup {_when(found[0]):%d %b %Y, %H:%M}. {len(found)} kept."
