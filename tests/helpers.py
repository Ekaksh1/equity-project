"""Shared test helpers: keep a test's current results in a database beside its temporary files."""

from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import database, store


def db_for(path: Path) -> Path:
    """The test database for a temporary folder (or a file in it, such as the old p.xlsx)."""
    path = Path(path)
    return (path if path.is_dir() else path.parent) / "history.db"


def temp_store(path: Path):
    """Patch the app's database to the one for ``path``; use as a context manager or start()."""
    return patch.object(database, "DB_PATH", db_for(path))


def use_temp_store(test_case, path: Path) -> Path:
    patcher = temp_store(path)
    patcher.start()
    test_case.addCleanup(patcher.stop)
    return db_for(path)


def write_results(df: pd.DataFrame, path: Path) -> None:
    store.write_stocks(df, db_path=db_for(path))


def write_swing_sheet(df: pd.DataFrame, path: Path) -> None:
    store.write_swings(df, db_path=db_for(path))


def read_results(path: Path) -> pd.DataFrame:
    return store.read_stocks(db_path=db_for(path))


def read_swing_sheet(path: Path) -> pd.DataFrame:
    return store.read_swings(db_path=db_for(path))
