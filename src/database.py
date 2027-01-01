"""SQLite history of every analysis run: when it ran, how it went, and each stock's results.

The current results live in the same file (see src/store.py). After each run they are copied
into the history here, so earlier results are never lost and runs can be compared.
"""

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime
from pathlib import Path
from typing import Any, Iterator, Optional, Union

import pandas as pd

from src.config import DATA_DIR

DB_PATH: Path = DATA_DIR / "history.db"
SCHEMA_VERSION = 7  # 2 added signals, 3 the watchlist, 4 the 0-9 standard_score, 5 main_pick, 6 pledges, 7 today_pick
BREAKOUT, MAIN_PICK, TODAY_PICK = "Classic Breakout", "Main pick", "Picks today"  # kinds of signal
SAME_PICK_DAYS = 28  # a main pick that drops out and returns sooner than this is not a new one

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    kind TEXT NOT NULL,          -- "Full analysis", a step name, or "Imported"
    source TEXT NOT NULL,        -- "dashboard", "command line" or "workbook"
    status TEXT NOT NULL,        -- running, finished, failed or interrupted
    symbols_file TEXT,
    settings TEXT,               -- JSON
    failures TEXT,               -- JSON {symbol: reason}
    summary TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS run_stocks (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    name TEXT,
    sector TEXT,
    industry TEXT,
    price REAL,
    market_cap REAL,
    pe_ratio REAL,
    dividend_yield REAL,
    beta REAL,
    info_updated_at TEXT,
    f_score REAL,                -- the weighted score, 0-100
    standard_score REAL,         -- checks passed, 0-9: the score the pages show
    f_score_status TEXT,
    signals TEXT,                -- JSON {signal: pass, fail or unknown}
    signal_details TEXT,         -- JSON {signal: figures}
    breakout INTEGER NOT NULL DEFAULT 0,
    breakout_date TEXT,
    support REAL,
    resistance REAL,
    main_pick INTEGER,           -- 1 or 0; NULL in runs from before it was saved
    today_pick INTEGER,          -- 1 or 0 for Picks today; NULL in runs from before it was saved
    PRIMARY KEY (run_id, symbol)
);
CREATE TABLE IF NOT EXISTS watchlist (  -- yours: never cleared with the results
    symbol TEXT PRIMARY KEY,
    note TEXT NOT NULL DEFAULT '',
    added_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS pledges (  -- slow to rebuild: never cleared with the results
    symbol TEXT NOT NULL,
    quarter TEXT NOT NULL,       -- the shareholding date, e.g. 2026-09-30
    promoter_shares REAL NOT NULL,
    pledged_shares REAL NOT NULL,
    kind TEXT NOT NULL,          -- "pledged", or "encumbered" in older filings (pledged or tied up otherwise)
    read_at TEXT NOT NULL,
    PRIMARY KEY (symbol, quarter)
);
CREATE TABLE IF NOT EXISTS pledge_checks (  -- when NSE last answered about a stock
    symbol TEXT PRIMARY KEY,
    checked_at TEXT NOT NULL     -- a date, e.g. 2026-12-25
);
-- The two bank tables only add to the file, so they did not need a new schema version.
CREATE TABLE IF NOT EXISTS bank_results (  -- slow to rebuild: never cleared with the results
    symbol TEXT NOT NULL,
    quarter TEXT NOT NULL,       -- e.g. 2026-09-30
    gross_bad REAL,              -- all fractions; NULL when the filing did not clearly give it
    net_bad REAL,
    covered REAL,
    cet1 REAL,
    profit_on_assets REAL,       -- a year; only quarters filed with a balance sheet
    read_at TEXT NOT NULL,
    PRIMARY KEY (symbol, quarter)
);
CREATE TABLE IF NOT EXISTS bank_checks (  -- when NSE last answered about a bank
    symbol TEXT PRIMARY KEY,
    checked_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS signals (
    symbol TEXT NOT NULL,
    signal_date TEXT NOT NULL,   -- breakout: its price bar; main pick: the day of the run
    kind TEXT NOT NULL,          -- "Classic Breakout" or "Main pick"
    first_seen_at TEXT NOT NULL, -- start of the first run that found it (local time)
    first_run_id INTEGER,
    name TEXT,
    f_score REAL,
    entry_date TEXT,             -- first session you could have bought at its open
    entry_price REAL,
    ret_5 REAL, ret_20 REAL, ret_60 REAL,          -- stock return after 5, 20, 60 sessions
    nifty_5 REAL, nifty_20 REAL, nifty_60 REAL,    -- Nifty 50 over the same days
    measured_at TEXT,
    PRIMARY KEY (symbol, signal_date, kind)
);
CREATE TABLE IF NOT EXISTS run_swings (
    run_id INTEGER NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    symbol TEXT NOT NULL,
    date TEXT NOT NULL,
    swing_type TEXT NOT NULL,
    price REAL,
    PRIMARY KEY (run_id, symbol, date, swing_type)
);
CREATE INDEX IF NOT EXISTS run_stocks_symbol ON run_stocks (symbol);
"""


@contextmanager
def get_connection(db_path: Optional[Union[str, Path]] = None) -> Iterator[sqlite3.Connection]:
    """Open a connection, commit on success, roll back on error, always close.

    (A bare ``with sqlite3.connect(...)`` commits but never closes the connection.)
    """
    path = Path(db_path) if db_path else DB_PATH
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA journal_mode = WAL")  # pages can read while a run writes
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


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _add_standard_scores(conn: sqlite3.Connection) -> None:
    """Add run_stocks.standard_score to an older database and fill it from each row's saved checks."""
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(run_stocks)")}
    if "standard_score" in columns:
        return
    conn.execute("ALTER TABLE run_stocks ADD COLUMN standard_score REAL")
    rows = conn.execute("SELECT run_id, symbol, signals FROM run_stocks WHERE f_score IS NOT NULL AND signals IS NOT NULL")
    filled = []
    for row in rows.fetchall():
        try:
            checks = json.loads(row["signals"])
        except (TypeError, ValueError):
            continue
        filled.append((sum(value == "pass" for value in checks.values()), row["run_id"], row["symbol"]))
    conn.executemany("UPDATE run_stocks SET standard_score = ? WHERE run_id = ? AND symbol = ?", filled)


def _add_pick_columns(conn: sqlite3.Connection) -> None:
    """Add run_stocks.main_pick and today_pick to an older database; its old runs stay NULL."""
    have = {row["name"] for row in conn.execute("PRAGMA table_info(run_stocks)")}
    for column in ("main_pick", "today_pick"):
        if column not in have:
            conn.execute(f"ALTER TABLE run_stocks ADD COLUMN {column} INTEGER")


def init_schema(db_path: Optional[Union[str, Path]] = None) -> None:
    with get_connection(db_path) as conn:
        conn.executescript(SCHEMA)
        _add_standard_scores(conn)
        _add_pick_columns(conn)
        row = conn.execute("SELECT value FROM meta WHERE key = 'schema_version'").fetchone()
        if row is None:
            conn.execute("INSERT INTO meta VALUES ('schema_version', ?)", (str(SCHEMA_VERSION),))
        elif int(row["value"]) > SCHEMA_VERSION:
            raise RuntimeError(f"{Path(db_path or DB_PATH).name} was made by a newer version of this app")
        elif int(row["value"]) < SCHEMA_VERSION:
            conn.execute("UPDATE meta SET value = ? WHERE key = 'schema_version'", (str(SCHEMA_VERSION),))


def start_run(
    kind: str, source: str, symbols_file: Optional[str] = None, settings: Optional[dict] = None,
    started_at: Optional[str] = None, db_path: Optional[Union[str, Path]] = None,
) -> int:
    """Add a run marked as running and return its id.

    Call this only while holding the run lock: any other run still marked as running
    must have been cut off (closed window, crash), so it is marked as interrupted.
    """
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute("UPDATE runs SET status = 'interrupted' WHERE status = 'running'")
        cursor = conn.execute(
            "INSERT INTO runs (started_at, kind, source, status, symbols_file, settings) VALUES (?,?,?,?,?,?)",
            (started_at or _now(), kind, source, "running", symbols_file, json.dumps(settings or {})),
        )
        return int(cursor.lastrowid)


def finish_run(
    run_id: int, status: str, summary: str = "", error: str = "", failures: Optional[dict[str, str]] = None,
    stocks: Optional[list[dict[str, Any]]] = None, swings: Optional[list[dict[str, Any]]] = None,
    finished_at: Optional[str] = None, db_path: Optional[Union[str, Path]] = None,
) -> None:
    """Mark a run as finished or failed and save its results, all in one transaction."""
    with get_connection(db_path) as conn:
        for row in stocks or []:
            values = {k: _clean(v) for k, v in row.items()}
            columns = ", ".join(values)
            conn.execute(
                f"INSERT OR REPLACE INTO run_stocks (run_id, {columns}) VALUES (?, {', '.join('?' * len(values))})",
                (run_id, *values.values()),
            )
        conn.executemany(
            "INSERT OR IGNORE INTO run_swings (run_id, symbol, date, swing_type, price) VALUES (?,?,?,?,?)",
            [(run_id, _clean(s["symbol"]), _clean(s["date"]), _clean(s["swing_type"]), _clean(s["price"]))
             for s in swings or []],
        )
        conn.execute(
            "UPDATE runs SET status = ?, finished_at = ?, summary = ?, error = ?, failures = ? WHERE id = ?",
            (status, finished_at or _now(), summary, error, json.dumps(failures or {}), run_id),
        )


def count_runs(db_path: Optional[Union[str, Path]] = None) -> int:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return int(conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0])


def recent_runs(limit: int = 20, db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    """Newest runs first, with counts of their stocks, scores and breakouts."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT r.*, COUNT(s.symbol) AS stocks, COUNT(s.f_score) AS scored,
                   COALESCE(SUM(s.breakout), 0) AS breakouts
            FROM runs r LEFT JOIN run_stocks s ON s.run_id = r.id
            GROUP BY r.id ORDER BY r.id DESC LIMIT ?
            """,
            conn, params=(limit,),
        )


def run_stocks(run_id: int, db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query("SELECT * FROM run_stocks WHERE run_id = ? ORDER BY symbol", conn, params=(run_id,))


def stock_history(symbol: str, db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    """One row per finished run that included the stock, oldest first."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(
            """
            SELECT r.started_at, r.kind, s.*
            FROM run_stocks s JOIN runs r ON r.id = s.run_id
            WHERE s.symbol = ? AND r.status = 'finished' ORDER BY r.id
            """,
            conn, params=(symbol,),
        )


def finished_runs(limit: int = 2, db_path: Optional[Union[str, Path]] = None) -> list[dict[str, Any]]:
    """The latest finished runs, newest first."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM runs WHERE status = 'finished' ORDER BY id DESC LIMIT ?", (limit,))
        return [dict(row) for row in rows]


SIGNAL_RETURN_COLUMNS = ("entry_date", "entry_price", "ret_5", "ret_20", "ret_60", "nifty_5", "nifty_20", "nifty_60")


def record_signals(kind: str = BREAKOUT, db_path: Optional[Union[str, Path]] = None) -> int:
    """Add breakouts from finished runs that are not signals yet, dated by the first run that saw them."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        before = conn.total_changes
        conn.execute(
            """
            INSERT OR IGNORE INTO signals (symbol, signal_date, kind, first_seen_at, first_run_id, name, f_score)
            SELECT s.symbol, substr(s.breakout_date, 1, 10), ?, r.started_at, r.id, s.name, s.f_score
            FROM run_stocks s JOIN runs r ON r.id = s.run_id
            WHERE s.breakout = 1 AND s.breakout_date IS NOT NULL AND r.status = 'finished'
            ORDER BY r.started_at, r.id
            """,
            (kind,),
        )
        return conn.total_changes - before


def record_main_picks(db_path: Optional[Union[str, Path]] = None) -> int:
    """Add stocks that became a main pick in a finished run, dated by that run. Returns how many."""
    return _record_picks("main_pick", MAIN_PICK, db_path)


def record_today_picks(db_path: Optional[Union[str, Path]] = None) -> int:
    """Add stocks that first passed Picks today in a finished run, dated by that run. Returns how many."""
    return _record_picks("today_pick", TODAY_PICK, db_path)


def _record_picks(column: str, kind: str, db_path: Optional[Union[str, Path]]) -> int:
    """Record stocks whose ``column`` turned 1 as signals of ``kind``.

    A stock is new if the last run that covered it did not pick it, and no pick of that kind is
    recorded within SAME_PICK_DAYS, so one hovering around a cutoff is not counted again and again.
    """
    init_schema(db_path)
    with get_connection(db_path) as conn:
        recorded: dict[str, list[date]] = {}
        for row in conn.execute("SELECT symbol, signal_date FROM signals WHERE kind = ?", (kind,)):
            recorded.setdefault(row["symbol"], []).append(date.fromisoformat(row["signal_date"]))
        became = conn.execute(
            """
            SELECT * FROM (
                SELECT s.symbol, s.name, s.f_score, s.{column} AS picked, r.id, r.started_at,
                       LAG(s.{column}) OVER (PARTITION BY s.symbol ORDER BY r.started_at, r.id) AS before
                FROM run_stocks s JOIN runs r ON r.id = s.run_id
                WHERE s.{column} IS NOT NULL AND r.status = 'finished'
            ) WHERE picked = 1 AND COALESCE(before, 0) = 0 ORDER BY started_at, id
            """.format(column=column)
        ).fetchall()
        added = 0
        for row in became:
            day = date.fromisoformat(row["started_at"][:10])
            days = recorded.setdefault(row["symbol"], [])
            if any(abs((day - other).days) < SAME_PICK_DAYS for other in days):
                continue
            conn.execute(
                "INSERT INTO signals (symbol, signal_date, kind, first_seen_at, first_run_id, name, f_score) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (row["symbol"], day.isoformat(), kind, row["started_at"], row["id"], row["name"], row["f_score"]),
            )
            days.append(day)
            added += 1
        return added


def signals(db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query("SELECT * FROM signals ORDER BY signal_date DESC, symbol", conn)


def save_signal_returns(symbol: str, signal_date: str, kind: str, values: dict[str, Any],
                        db_path: Optional[Union[str, Path]] = None) -> None:
    columns = [c for c in SIGNAL_RETURN_COLUMNS if c in values]
    with get_connection(db_path) as conn:
        conn.execute(
            f"UPDATE signals SET {', '.join(f'{c} = ?' for c in columns)}, measured_at = ? "
            "WHERE symbol = ? AND signal_date = ? AND kind = ?",
            [values[c] for c in columns] + [_now(), symbol, signal_date, kind],
        )


def watchlist(db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    """Watched stocks, most recently starred first."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        return pd.read_sql_query("SELECT * FROM watchlist ORDER BY added_at DESC, symbol", conn)


def watched_symbols(db_path: Optional[Union[str, Path]] = None) -> set[str]:
    return set(watchlist(db_path)["symbol"])


def watch(symbol: str, note: str = "", db_path: Optional[Union[str, Path]] = None) -> None:
    """Star a stock, or change its note if already starred."""
    init_schema(db_path)
    now = _now()
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT INTO watchlist (symbol, note, added_at, updated_at) VALUES (?, ?, ?, ?) "
            "ON CONFLICT(symbol) DO UPDATE SET note = excluded.note, updated_at = excluded.updated_at",
            (symbol, (note or "").strip(), now, now),
        )


def unwatch(symbol: str, db_path: Optional[Union[str, Path]] = None) -> None:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute("DELETE FROM watchlist WHERE symbol = ?", (symbol,))


PLEDGE_COLUMNS = ["symbol", "quarter", "promoter_shares", "pledged_shares", "kind"]


def save_pledge(symbol: str, filing: Any, db_path: Optional[Union[str, Path]] = None) -> None:
    """Store one quarter's promoter pledge (a ``pledges.Filing``), replacing that quarter if read before."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            "INSERT OR REPLACE INTO pledges (symbol, quarter, promoter_shares, pledged_shares, kind, read_at) "
            "VALUES (?, ?, ?, ?, ?, ?)",
            (symbol, filing.quarter.isoformat(), float(filing.promoter_shares), float(filing.pledged_shares),
             filing.kind, _now()),
        )


def latest_pledges(db_path: Optional[Union[str, Path]] = None) -> pd.DataFrame:
    """Each stock's newest stored quarter."""
    init_schema(db_path)
    columns = ", ".join(PLEDGE_COLUMNS)
    with get_connection(db_path) as conn:
        return pd.read_sql_query(
            f"SELECT {columns} FROM pledges p WHERE quarter = "
            "(SELECT MAX(quarter) FROM pledges q WHERE q.symbol = p.symbol) ORDER BY symbol", conn)


def mark_pledge_checked(symbol: str, day: date, db_path: Optional[Union[str, Path]] = None) -> None:
    """Note that NSE answered about the stock on this day, whether or not it had a new filing."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute("INSERT OR REPLACE INTO pledge_checks (symbol, checked_at) VALUES (?, ?)", (symbol, day.isoformat()))


def pledge_read_times(db_path: Optional[Union[str, Path]] = None) -> dict[str, datetime]:
    """When each stock's newest stored quarter was read."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(
            "SELECT symbol, read_at FROM pledges p WHERE quarter = "
            "(SELECT MAX(quarter) FROM pledges q WHERE q.symbol = p.symbol)").fetchall()
    found = {}
    for row in rows:
        try:
            found[row["symbol"]] = datetime.fromisoformat(row["read_at"])
        except (TypeError, ValueError):
            continue
    return found


def pledge_checks(db_path: Optional[Union[str, Path]] = None) -> dict[str, date]:
    return _checked_days("pledge_checks", db_path)


def bank_checks(db_path: Optional[Union[str, Path]] = None) -> dict[str, date]:
    return _checked_days("bank_checks", db_path)


def _checked_days(table: str, db_path: Optional[Union[str, Path]]) -> dict[str, date]:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute(f"SELECT symbol, checked_at FROM {table}").fetchall()
    found = {}
    for row in rows:
        try:
            found[row["symbol"]] = date.fromisoformat(row["checked_at"])
        except (TypeError, ValueError):
            continue
    return found


def stored_quarters(symbol: str, db_path: Optional[Union[str, Path]] = None) -> set[date]:
    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT quarter FROM pledges WHERE symbol = ?", (symbol,)).fetchall()
    return {date.fromisoformat(row["quarter"]) for row in rows}


BANK_FIGURES = ["gross_bad", "net_bad", "covered", "cet1", "profit_on_assets"]


def save_bank_results(symbol: str, results: Any, db_path: Optional[Union[str, Path]] = None) -> None:
    """Store one quarter's figures (a ``bank_health.BankResults``), replacing that quarter if read before."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute(
            f"INSERT OR REPLACE INTO bank_results (symbol, quarter, {', '.join(BANK_FIGURES)}, read_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (symbol, results.quarter.isoformat(), *(getattr(results, name) for name in BANK_FIGURES), _now()))


def bank_results(db_path: Optional[Union[str, Path]] = None) -> dict[str, list[Any]]:
    """Each bank's stored quarters, newest first."""
    from src.bank_health import BankResults

    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT * FROM bank_results ORDER BY symbol, quarter DESC").fetchall()
    found: dict[str, list[Any]] = {}
    for row in rows:
        found.setdefault(row["symbol"], []).append(
            BankResults(date.fromisoformat(row["quarter"]), *(row[name] for name in BANK_FIGURES)))
    return found


def bank_read_times(db_path: Optional[Union[str, Path]] = None) -> dict[tuple[str, date], datetime]:
    """When each stored bank quarter was read."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        rows = conn.execute("SELECT symbol, quarter, read_at FROM bank_results").fetchall()
    return {(r["symbol"], date.fromisoformat(r["quarter"])): datetime.fromisoformat(r["read_at"]) for r in rows}


def mark_bank_checked(symbol: str, day: date, db_path: Optional[Union[str, Path]] = None) -> None:
    """Note that NSE answered about the bank on this day, whether or not it had new results."""
    init_schema(db_path)
    with get_connection(db_path) as conn:
        conn.execute("INSERT OR REPLACE INTO bank_checks (symbol, checked_at) VALUES (?, ?)", (symbol, day.isoformat()))
