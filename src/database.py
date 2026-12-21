"""SQLite storage for processed equity data and swing points.

Not yet wired into the pipeline, which still uses the Excel workbook.
"""

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional, Union

import pandas as pd

from src.config import (
    BREAKOUT_DATE_COLUMN_TEMPLATE,
    BREAKOUT_TYPE_COLUMN_TEMPLATE,
    DATA_DIR,
    PIOTROSKI_F1_SCORE_COLUMN,
    PIOTROSKI_F1_SCORE_DATE_COLUMN,
)

DB_PATH: Path = DATA_DIR / "equity.db"

CLASSIC_BREAKOUT_COLUMN = BREAKOUT_TYPE_COLUMN_TEMPLATE.format(breakout_type="Classic Breakout")
CLASSIC_BREAKOUT_DATE_COLUMN = BREAKOUT_DATE_COLUMN_TEMPLATE.format(breakout_type="Classic Breakout")


@contextmanager
def get_connection(db_path: Optional[Union[str, Path]] = None) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close.

    (A bare ``with sqlite3.connect(...)`` commits but never closes the connection.)
    """
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def _clean(value: Any) -> Any:
    """Convert pandas/numpy values into types sqlite3 can store."""
    if value is None:
        return None
    try:
        if pd.isna(value):
            return None
    except (TypeError, ValueError):
        pass
    if hasattr(value, "isoformat"):  # datetime, date, pd.Timestamp
        return value.isoformat()
    if hasattr(value, "item"):
        return value.item()
    return value


def _clean_bool(value: Any) -> Optional[int]:
    value = _clean(value)
    return None if value is None else int(bool(value))


def init_schema(db_path: Optional[Union[str, Path]] = None) -> None:
    with get_connection(db_path) as conn:
        conn.execute("""
        CREATE TABLE IF NOT EXISTS processed_data (
            symbol TEXT PRIMARY KEY,
            name TEXT,
            sector TEXT,
            industry TEXT,
            market_capitalization REAL,
            current_price REAL,
            volume INTEGER,
            pe_ratio REAL,
            dividend_yield REAL,
            beta REAL,
            piotroski_f1_score REAL,
            piotroski_f1_score_date TEXT,
            classic_breakout INTEGER,
            classic_breakout_date TEXT,
            updated_at TEXT
        )
        """)
        conn.execute("""
        CREATE TABLE IF NOT EXISTS swings (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            symbol TEXT,
            date TEXT,
            swing_type TEXT,
            swing_price REAL,
            window INTEGER
        )
        """)


def read_processed(db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    with get_connection(db_path) as conn:
        return pd.read_sql_query("SELECT * FROM processed_data", conn)


def upsert_processed(df: pd.DataFrame, db_path: Optional[Union[str, Path]] = None) -> None:
    """Insert or update rows from a pipeline DataFrame (Excel column names)."""
    with get_connection(db_path) as conn:
        for _, row in df.iterrows():
            conn.execute("""
            INSERT INTO processed_data (symbol,name,sector,industry,market_capitalization,current_price,volume,pe_ratio,dividend_yield,beta,piotroski_f1_score,piotroski_f1_score_date,classic_breakout,classic_breakout_date,updated_at)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(symbol) DO UPDATE SET
                name=excluded.name, sector=excluded.sector, industry=excluded.industry,
                market_capitalization=excluded.market_capitalization, current_price=excluded.current_price,
                volume=excluded.volume, pe_ratio=excluded.pe_ratio, dividend_yield=excluded.dividend_yield,
                beta=excluded.beta, piotroski_f1_score=excluded.piotroski_f1_score,
                piotroski_f1_score_date=excluded.piotroski_f1_score_date,
                classic_breakout=excluded.classic_breakout, classic_breakout_date=excluded.classic_breakout_date,
                updated_at=excluded.updated_at
            """, (
                _clean(row.get("symbol")), _clean(row.get("name")), _clean(row.get("sector")),
                _clean(row.get("industry")), _clean(row.get("market_capitalization")),
                _clean(row.get("current_price")), _clean(row.get("volume")),
                _clean(row.get("pe_ratio")), _clean(row.get("dividend_yield")), _clean(row.get("beta")),
                _clean(row.get(PIOTROSKI_F1_SCORE_COLUMN)),
                _clean(row.get(PIOTROSKI_F1_SCORE_DATE_COLUMN)),
                _clean_bool(row.get(CLASSIC_BREAKOUT_COLUMN)),
                _clean(row.get(CLASSIC_BREAKOUT_DATE_COLUMN)),
                _clean(row.get("updated_at")),
            ))


def append_swings(df: pd.DataFrame, window: int, db_path: Optional[Union[str, Path]] = None) -> None:
    with get_connection(db_path) as conn:
        for _, row in df.iterrows():
            conn.execute(
                "INSERT INTO swings (symbol,date,swing_type,swing_price,window) VALUES (?,?,?,?,?)",
                (_clean(row.get("symbol")), _clean(row.get("Date")), _clean(row.get("Swing Type")),
                 _clean(row.get("Swing Price")), window),
            )
