"""Paper portfolios: pretend money that trades by fixed rules.

Four run side by side, each with its own money and tables. OPENING buys the best main picks.
UPTREND buys only main picks that are rising, and sells one that falls 20% below what it paid.
MODEL has the same limit but buys the favourites of src.trend_model, main picks or not.
BOTH has it too, and buys only the favourites that are main picks as well.
From 30 December 2026 all but OPENING skip stocks the app warns about; see _is_risky.

Each new trading session's full analysis orders up to BUYS_A_DAY picks not already
held, best first. An order is filled at the first open after it was made, and sold at the
open once held HOLD_SESSIONS sessions, so nothing uses a price you could not have had.
Costs come off every trade. Dividends are left out, for the Nifty 50 too.

The tables live in the history database but are made here, on first use, so they do not
change its schema version. Clearing the results leaves them alone.
"""

import math
from dataclasses import dataclass
from datetime import date
from typing import Any, Optional

import pandas as pd

from src import database, store, track, trend_model, views
from src.config import F_SCORE_COLUMN, get_logger
from src.models import YahooRateLimited
from src.results import load_results

logger = get_logger(__name__)

START_CASH = 1_000_000.0
SHOWN_START = 1_000.0  # amounts are shown as if this was the start; the trading itself uses START_CASH
SLOTS = 20
BUYS_A_DAY = 2
HOLD_SESSIONS = 60
STOPPED_AFTER = 20  # sessions with no price before a holding is closed, e.g. when it is delisted
CANCEL_AFTER = 5  # sessions an order waits for a price, e.g. when trading is suspended
SLIPPAGE = 0.001  # assumed: you rarely get exactly the opening price
TAX = 0.001  # securities transaction tax, each way
FEES = 0.000035  # exchange and regulator charges with GST
STAMP_DUTY = 0.00015  # buys only
BUY_COST = TAX + FEES + STAMP_DUTY + SLIPPAGE
SELL_COST = TAX + FEES + SLIPPAGE
SALE_CHARGE = 16.0  # the depository's flat charge for each sale

GAP = 0.30  # an overnight fall this big may be a split Yahoo has not listed yet
GAP_WAIT = 5  # sessions to wait for that split before believing the fall


@dataclass(frozen=True)
class Rules:
    tables: str  # what its table names start with
    title: str
    short: str  # its name in the daily message
    uptrend_only: bool = False
    stop: Optional[float] = None  # sell once this far below the entry price
    model: bool = False  # buy the trend model's favourites instead of main picks
    skip_risky: bool = False  # buy nothing the app warns about
    picks_only: bool = False  # with model: only the favourites that are main picks too


OPENING = Rules("paper", "Buys at the next open", "Paper")
UPTREND = Rules("paper_uptrend", "Waits for an uptrend", "Uptrend", uptrend_only=True, stop=0.20, skip_risky=True)
MODEL = Rules("paper_model", "Follows the trend model", "Model", stop=0.20, model=True, skip_risky=True)
BOTH = Rules("paper_both", "Buys when both agree", "Both-agree", stop=0.20, model=True, picks_only=True, skip_risky=True)
PORTFOLIOS = (OPENING, UPTREND, MODEL, BOTH)

_TABLES = """
CREATE TABLE IF NOT EXISTS {t}_account (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    started_on TEXT NOT NULL,    -- the session whose picks were ordered first
    start_cash REAL NOT NULL,
    cash REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS {t}_trades (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    symbol TEXT NOT NULL,
    name TEXT,
    status TEXT NOT NULL,        -- ordered, held, sold or cancelled
    ordered_at TEXT NOT NULL,    -- when the run that picked it finished
    session TEXT NOT NULL,       -- the last session that run knew
    budget REAL NOT NULL,        -- rupees set aside for it
    shares REAL,
    entry_date TEXT, entry_price REAL,
    paid REAL,                   -- with costs
    exit_date TEXT, exit_price REAL,
    received REAL,               -- after costs
    splits TEXT,                 -- days of the splits already in shares, e.g. "2027-01-04 2027-02-01"
    last_price REAL,
    last_day TEXT,               -- the session of last_price
    stopped INTEGER NOT NULL DEFAULT 0,  -- sold because it had stopped trading
    sell_next INTEGER NOT NULL DEFAULT 0{cut}
);
CREATE TABLE IF NOT EXISTS {t}_days (
    day TEXT PRIMARY KEY,
    value REAL NOT NULL,
    cash REAL NOT NULL,
    nifty REAL                   -- its close, or the last one before
);
"""


def _connection(db_path: Any = None):
    return database.get_connection(db_path)


def _rows(rules: Rules, query: str, *args: Any) -> list[dict[str, Any]]:
    cut = ",\n    cut INTEGER NOT NULL DEFAULT 0  -- sold because it fell to the limit" if rules.stop else ""
    with _connection() as conn:
        conn.executescript(_TABLES.format(t=rules.tables, cut=cut))
        return [dict(row) for row in conn.execute(query.format(t=rules.tables), args).fetchall()]


def account(rules: Rules = OPENING) -> Optional[dict[str, Any]]:
    """The start and the cash left; None until the first full analysis."""
    rows = _rows(rules, "SELECT * FROM {t}_account")
    return rows[0] if rows else None


def trades(status: str, rules: Rules = OPENING) -> list[dict[str, Any]]:
    """Trades that are ordered, held, sold or cancelled, oldest first."""
    return _rows(rules, "SELECT * FROM {t}_trades WHERE status = ? ORDER BY id", status)


def days(rules: Rules = OPENING) -> list[dict[str, Any]]:
    return _rows(rules, "SELECT * FROM {t}_days ORDER BY day")


def net_return(trade: dict[str, Any]) -> float:
    """After costs for a sold trade; so far, before selling costs, for a held one."""
    worth = trade["received"] if trade["status"] == "sold" else trade["shares"] * trade["last_price"]
    return worth / trade["paid"] - 1


def worst_fall(values: list[float]) -> float:
    """The largest drop from a high to a later low, as a negative fraction."""
    high, worst = -math.inf, 0.0
    for value in values:
        high = max(high, value)
        worst = min(worst, value / high - 1)
    return worst


# ---------------------------------------------------------------- trading

def _prices(symbol: str) -> pd.DataFrame:
    """Prices by session; empty when there are none to be had now."""
    try:
        hist = track._stock_prices(symbol)
        if hist.empty:
            return hist
        hist = track._days(hist)
        return hist[(hist["Open"] > 0) & (hist["Close"] > 0)]  # blank or zero: no price that day
    except YahooRateLimited:
        raise
    except Exception as e:
        logger.warning(f"Paper portfolio: no prices for {symbol}: {e}")
        return pd.DataFrame()


def in_uptrend(prices: pd.DataFrame) -> bool:
    """The 20-day average is above the 50-day one, and the price is above its 50 and 200-day averages."""
    closes = prices["Close"]
    if len(closes) < 200:
        return False
    fast, middle, slow = (closes.iloc[-n:].mean() for n in (20, 50, 200))
    return bool(fast > middle and closes.iloc[-1] > max(middle, slow))


def _iso(day: Any) -> str:
    return pd.Timestamp(day).date().isoformat()


def _splits_since(entry_date: str, prices: pd.DataFrame) -> dict[str, float]:
    """Splits after the purchase, by day. One on the day itself is in the entry price."""
    if "Stock Splits" not in prices.columns:
        return {}
    later = prices.loc[prices.index > pd.Timestamp(entry_date), "Stock Splits"]
    return {_iso(day): float(ratio) for day, ratio in later[later > 0].items()}


def _split(trade: dict[str, Any], prices: pd.DataFrame) -> None:
    """Yahoo restates old prices after a split or bonus issue, so restate the holding too.

    Applied splits are remembered by day, because Yahoo may list one some days late.
    """
    done = trade["splits"].split()
    for day, ratio in _splits_since(trade["entry_date"], prices).items():
        if day not in done:
            done.append(day)
            trade["shares"] *= ratio
            trade["entry_price"] /= ratio
            trade["last_price"] /= ratio
    trade["splits"] = " ".join(done)


def _sell_if_due(trade: dict[str, Any], prices: pd.DataFrame) -> float:
    """Sell at the open after HOLD_SESSIONS sessions. Returns the money received."""
    held = prices[prices.index >= pd.Timestamp(trade["entry_date"])]
    trade["sell_next"] = int(len(held) == HOLD_SESSIONS)
    if len(held) <= HOLD_SESSIONS:
        return 0.0
    price = float(held["Open"].iloc[HOLD_SESSIONS])
    received = max(trade["shares"] * price * (1 - SELL_COST) - SALE_CHARGE, 0.0)
    trade.update(status="sold", exit_date=_iso(held.index[HOLD_SESSIONS]), exit_price=price, received=received, last_price=price)
    return received


def _sell_if_fallen(trade: dict[str, Any], prices: pd.DataFrame, after: str, stop: Optional[float]) -> float:
    """Sell at the limit, or at the open if that is lower, on the first session past ``after`` to reach it."""
    if stop is None:
        return 0.0
    held = prices[prices.index >= pd.Timestamp(trade["entry_date"])].iloc[:HOLD_SESSIONS]
    limit = trade["entry_price"] * (1 - stop)
    gaps = (held["Open"] / held["Close"].shift(1) - 1 <= -GAP) & ~(held["Stock Splits"] > 0)
    doubtful = gaps.astype(float).rolling(GAP_WAIT, min_periods=1).max() > 0
    fallen = held[(held.index > pd.Timestamp(after)) & (held["Low"] > 0) & (held["Low"] <= limit) & ~doubtful]
    if fallen.empty:
        return 0.0
    price = min(float(fallen["Open"].iloc[0]), limit)
    received = max(trade["shares"] * price * (1 - SELL_COST) - SALE_CHARGE, 0.0)
    trade.update(status="sold", exit_date=_iso(fallen.index[0]), exit_price=price, received=received, last_price=price,
                 cut=1, sell_next=0)
    return received


def _sell_if_stopped(trade: dict[str, Any], sessions: pd.DatetimeIndex, today: str) -> float:
    """Close at the last known price after STOPPED_AFTER sessions with none. Returns the money received."""
    if (sessions > pd.Timestamp(trade["last_day"])).sum() < STOPPED_AFTER:
        return 0.0
    price = trade["last_price"]
    received = max(trade["shares"] * price * (1 - SELL_COST) - SALE_CHARGE, 0.0)
    trade.update(status="sold", exit_date=today, exit_price=price, received=received, stopped=1, sell_next=0)
    logger.warning(f"Paper portfolio: closed {trade['symbol']}, no price since {trade['last_day']}")
    return received


def _fill(order: dict[str, Any], prices: pd.DataFrame, cash: float, today: pd.Timestamp) -> float:
    """Buy at the first open after the order. Returns the money spent."""
    start = track.first_tradable_day(order["session"], order["ordered_at"])
    after = prices[prices.index >= start] if not prices.empty else prices
    if after.empty:
        if len(pd.bdate_range(start, today)) > CANCEL_AFTER:
            order["status"] = "cancelled"
            logger.warning(f"Paper portfolio: cancelled {order['symbol']}, no price since {start:%d %b}")
        return 0.0
    price = float(after["Open"].iloc[0])
    shares = math.floor(min(order["budget"], cash) / (price * (1 + BUY_COST)))
    if shares < 1:
        order["status"] = "cancelled"
        return 0.0
    paid = shares * price * (1 + BUY_COST)
    entry_date = _iso(after.index[0])
    order.update(status="held", shares=float(shares), entry_date=entry_date, entry_price=price, paid=paid,
                 splits=" ".join(_splits_since(entry_date, prices)),  # already in the price Yahoo gives now
                 last_price=float(prices["Close"].iloc[-1]), last_day=_iso(prices.index[-1]))
    return paid


def _candidates(stocks: pd.DataFrame, taken: set[str]) -> pd.DataFrame:
    """Main picks on the NSE not already held or ordered, best first."""
    if stocks.empty:
        return stocks
    chosen = stocks[views.main_pick(stocks)].copy()
    chosen = chosen[chosen["symbol"].str.endswith(".NS") & ~chosen["symbol"].isin(taken)]
    if "avg_traded_value" not in chosen.columns:
        chosen["avg_traded_value"] = 0.0
    return chosen.sort_values([F_SCORE_COLUMN, "avg_traded_value", "symbol"], ascending=[False, False, True])


def _favourites(stocks: pd.DataFrame, nifty: pd.DataFrame) -> pd.DataFrame:
    """The trend model's favourites, best first. A problem means no new orders, not a missed day."""
    try:
        liked = trend_model.favourites([s for s in stocks["symbol"] if s.endswith(".NS")], nifty)
    except Exception as e:
        logger.warning(f"Paper portfolio: no picks from the trend model today: {e}")
        liked = []
    return stocks[stocks["symbol"].isin(liked)].set_index("symbol").reindex(liked).reset_index()


def _is_risky(stock: pd.Series) -> bool:
    """A weak balance sheet, high promoter pledge or F-Score of 0-3, as the Stocks page warns. Not known is not risky."""
    return bool(views.distress_warning(stock) or views.pledge_warning(stock) or views.is_weak(stock.get(F_SCORE_COLUMN)))


def _without_risky(stocks: pd.DataFrame) -> pd.DataFrame:
    return stocks[[not _is_risky(stock) for _, stock in stocks.iterrows()]] if not stocks.empty else stocks


def _save(conn: Any, rules: Rules, trade: dict[str, Any]) -> None:
    columns = [c for c in trade if c != "id"]
    if "id" in trade:
        conn.execute(f"UPDATE {rules.tables}_trades SET {', '.join(f'{c} = ?' for c in columns)} WHERE id = ?",
                     [*(trade[c] for c in columns), trade["id"]])
    else:
        conn.execute(f"INSERT INTO {rules.tables}_trades ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
                     [trade[c] for c in columns])


def _any_pick(stocks: pd.DataFrame) -> bool:
    return not stocks.empty and bool(views.main_pick(stocks).any())


def has_picks() -> bool:
    """Whether the current results hold a main pick, so the portfolio should have started."""
    return _any_pick(_load_stocks())


def update(known_at: str, rules: Rules = OPENING) -> bool:
    """Fill, sell, value and order after a full analysis. Returns whether a new session was added.

    Everything is worked out first and saved in one go, so a problem part-way changes nothing.
    """
    known = account(rules)
    stocks = _load_stocks()
    if known is None and (stocks.empty or not (rules.model or _any_pick(stocks))):
        return False
    nifty = track._benchmark_prices()
    nifty = nifty if nifty.empty else track._days(nifty).dropna(subset=["Close"])
    liked = _favourites(stocks, nifty) if rules.model and not stocks.empty else pd.DataFrame()
    if rules.picks_only and not liked.empty:
        liked = liked[views.main_pick(liked)]
    if rules.skip_risky:
        liked = _without_risky(liked)
    if known is None and rules.model and liked.empty:
        return False

    held, ordered = trades("held", rules), trades("ordered", rules)
    prices = {t["symbol"]: _prices(t["symbol"]) for t in held + ordered}
    stopped = [t for t in trades("sold", rules) if t["stopped"]]  # old results may still pick them
    taken = {t["symbol"] for t in held + ordered + stopped}
    if rules.model:
        ranked = liked[~liked["symbol"].isin(taken)] if not liked.empty else liked
    else:
        ranked = _candidates(stocks, taken)
        if rules.skip_risky:
            ranked = _without_risky(ranked)
    # The best picks too, so one symbol or an index day Yahoo skipped does not hide a session.
    for symbol in list(ranked["symbol"].head(BUYS_A_DAY)) if not ranked.empty else []:
        prices[symbol] = _prices(symbol)
    ends = [p.index[-1] for p in [nifty, *prices.values()] if not p.empty]
    if not ends:
        raise RuntimeError("no prices for the paper portfolio")
    today = max(ends)
    session = _iso(today)
    past = days(rules)
    if past and session <= past[-1]["day"]:
        return False  # this session is done

    cash = known["cash"] if known else START_CASH
    fallen = 0.0  # from sales during the session, too late to pay for that morning's purchases
    for trade in held:
        table = prices[trade["symbol"]]
        if not table.empty:  # else it keeps its last known price
            _split(trade, table)
            seen = trade["last_day"]
            trade.update(last_price=float(table["Close"].iloc[-1]), last_day=_iso(table.index[-1]))
            fallen += _sell_if_fallen(trade, table, seen, rules.stop)
            if trade["status"] == "held":
                cash += _sell_if_due(trade, table)
        if trade["status"] == "held" and not nifty.empty:
            cash += _sell_if_stopped(trade, nifty.index, session)
    for order in ordered:
        cash -= _fill(order, prices[order["symbol"]], cash, today)
        if order["status"] == "held":
            fallen += _sell_if_fallen(order, prices[order["symbol"]], order["session"], rules.stop)
    cash += fallen

    holding = [t for t in held + ordered if t["status"] == "held"]
    waiting = [t for t in ordered if t["status"] == "ordered"]
    value = cash + sum(t["shares"] * t["last_price"] for t in holding)
    free = SLOTS - len([t for t in holding if not t["sell_next"]]) - len(waiting)
    budget = value / SLOTS
    new: list[dict[str, Any]] = []
    for row in ranked.to_dict("records"):
        if len(new) >= min(BUYS_A_DAY, free):
            break
        table = prices[row["symbol"]] if row["symbol"] in prices else _prices(row["symbol"])
        if table.empty or float(table["Close"].iloc[-1]) * (1 + BUY_COST) > budget:
            continue  # no price, or one share costs more than a slot
        if rules.uptrend_only and not in_uptrend(table):
            continue  # looked at again each day while it stays a main pick
        new.append({"symbol": row["symbol"], "name": row.get("name") or None, "status": "ordered",
                    "ordered_at": known_at, "session": session, "budget": budget})

    closes = nifty["Close"] if not nifty.empty else pd.Series(dtype=float)
    with _connection() as conn:
        if known is None:
            conn.execute(f"INSERT INTO {rules.tables}_account VALUES (1, ?, ?, ?)", (session, START_CASH, cash))
        conn.execute(f"UPDATE {rules.tables}_account SET cash = ?", (cash,))
        for trade in held + ordered + new:
            _save(conn, rules, trade)
        conn.execute(f"INSERT INTO {rules.tables}_days VALUES (?, ?, ?, ?)",
                     (session, value, cash, float(closes.iloc[-1]) if len(closes) else None))
    logger.info(f"Paper portfolio ({rules.title.lower()}): {rupees(value)} on {session}, {len(holding)} held, {len(new)} ordered")
    return True


def _load_stocks() -> pd.DataFrame:
    """The current results with the value and near-high marks the main pick needs."""
    return load_results()[0] if store.has_results() else pd.DataFrame()


# ---------------------------------------------------------------- words

def rupees(value: float) -> str:
    """₹12,34,567: whole rupees with Indian grouping."""
    digits = f"{abs(round(value)):d}"
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return ("-" if round(value) < 0 else "") + "₹" + ",".join([*groups, tail])


def shown(value: float, start_cash: float) -> str:
    """An amount as it would be had the portfolio started with SHOWN_START, in rupees and paise."""
    return f"₹{value * SHOWN_START / start_cash:,.2f}"


def percent(fraction: float) -> str:
    text = f"{fraction * 100:+.1f}%"
    return "0.0%" if text in ("+0.0%", "-0.0%") else text


def nifty_return(history: list[dict[str, Any]]) -> Optional[float]:
    """The Nifty 50 from the portfolio's first day to its latest."""
    known = [d["nifty"] for d in history if d["nifty"]]
    return known[-1] / known[0] - 1 if known else None


def _short(trade: dict[str, Any]) -> str:
    return trade["symbol"].removesuffix(".NS")


def ending(trade: dict[str, Any]) -> str:
    """Why a sold trade closed early, if it did."""
    return ", stopped trading" if trade["stopped"] else ", fell to the limit" if trade.get("cut") else ""


def _moves(rules: Rules, history: list[dict[str, Any]]) -> str:
    today, since = history[-1]["day"], history[-2]["day"] if len(history) > 1 else ""
    sold = trades("sold", rules)
    bought = [_short(t) for t in trades("held", rules) + sold if since < t["entry_date"] <= today]
    sales = [f"{_short(t)} ({percent(net_return(t))}{ending(t)})" for t in sold if since < t["exit_date"] <= today]
    return f"Bought: {', '.join(bought) or 'none'}. Sold: {', '.join(sales) or 'none'}"


def _buying(rules: Rules) -> str:
    return f"Buying next session: {', '.join(_short(t) for t in trades('ordered', rules)) or 'none'}"


def _extra_lines(rules: Rules, day: str) -> list[str]:
    """One of the later portfolios in two lines; none before it starts."""
    history, start = days(rules), account(rules)
    if not history or start is None:
        return []
    if history[-1]["day"] < day:
        return [f"{rules.short} portfolio: not updated today"]
    value = history[-1]["value"]
    return [f"{rules.short} portfolio: {shown(value, start['start_cash'])} ({percent(value / start['start_cash'] - 1)}). {_moves(rules, history)}",
            f"{_buying(rules)}. Holding {len(trades('held', rules))} of {SLOTS}"]


def message() -> Optional[str]:
    """The latest day in a few lines; None before the portfolio starts."""
    history, start = days(), account()
    if not history or start is None:
        return None
    today = history[-1]
    held = trades("held")
    nifty = nifty_return(history)
    lines = [
        f"Paper portfolio, {date.fromisoformat(today['day']):%d %b}: {shown(today['value'], start['start_cash'])} "
        f"({percent(today['value'] / start['start_cash'] - 1)})",
        f"Nifty 50 since start: {percent(nifty) if nifty is not None else 'not known'}",
        _moves(OPENING, history),
        _buying(OPENING),
    ]
    selling = [_short(t) for t in held if t["sell_next"]]
    if selling:
        lines.append(f"Selling next session: {', '.join(selling)}")
    lines.append(f"Holding {len(held)} of {SLOTS}")
    for rules in PORTFOLIOS[1:]:
        lines += _extra_lines(rules, today["day"])
    return "\n".join(lines)
