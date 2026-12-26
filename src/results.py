"""Loads, filters and shapes analysis results for the dashboard. No UI code."""

import json
import math
from typing import Any, Optional

import pandas as pd

from src import high52, settings, store
from src.config import (
    BANK_DETAILS_COLUMN,
    F_SCORE_COLUMN,
    F_SCORE_DETAILS_COLUMN,
    F_SCORE_SIGNAL_COLUMN_TEMPLATE,
    F_SCORE_STATUS_COLUMN,
    PLEDGE_COLUMN,
    WEIGHTED_SCORE_COLUMN,
    Z_SCORE_COLUMN,
)
from src.currency import currency_sign, listing_currency
from src.models import SIGNALS, with_standard_scores

NUMBER_COLUMNS = [
    "current_price", "previous_close", "market_capitalization", "pe_ratio", "dividend_yield", "beta", F_SCORE_COLUMN,
    WEIGHTED_SCORE_COLUMN, "price_to_book", "avg_traded_value", "high_52w", "below_52w_high",
    Z_SCORE_COLUMN, PLEDGE_COLUMN,
]
TEXT_COLUMNS = ["symbol", "name", "sector", "industry", F_SCORE_STATUS_COLUMN, "currency"]

# Chart colours: a colourblind-safe set, always used for the same line.
# Chart colours for the dark grey page (#2A2A2C); each line is at least 5:1 against it (see src/theme.py).
PRICE_COLOR, SMA20_COLOR, SMA50_COLOR, EMA20_COLOR = "#6AA8F0", "#F28C5B", "#3CC8A0", "#F2B640"
INK, MUTED, GRID, VOLUME_COLOR = "#DEDEE0", "#A3A3A8", "#3E3E42", "#5A5A60"
SURFACE = "#2A2A2C"


def load_results() -> tuple[pd.DataFrame, pd.DataFrame]:
    """Return (stocks, swing levels). Stocks gain ``support`` and ``resistance`` columns."""
    df = with_standard_scores(store.read_stocks())
    swings = store.read_swings().reindex(columns=store.SWING_COLUMNS)
    for col in NUMBER_COLUMNS:
        df[col] = pd.to_numeric(df[col], errors="coerce") if col in df.columns else float("nan")
    for col in [*TEXT_COLUMNS, "Classic Breakout", "Classic Breakout Date", "updated_at", F_SCORE_DETAILS_COLUMN]:
        if col not in df.columns:
            df[col] = None
    df["breakout"] = df["Classic Breakout"].eq(True)
    df["thin"] = df["thin"].eq(True) if "thin" in df.columns else False
    df["value"] = cheapest_fifth(df["price_to_book"])
    df["near_high"] = (df["below_52w_high"] <= high52.NEAR_WITHIN + 1e-9).fillna(False).astype(bool)
    # The scan keeps only lows below and highs above the last price, so the nearest are these.
    lows = swings[swings["Swing Type"] == "swing_low"].groupby("symbol")["Swing Price"].max()
    highs = swings[swings["Swing Type"] == "swing_high"].groupby("symbol")["Swing Price"].min()
    df["support"] = pd.to_numeric(df["symbol"].map(lows), errors="coerce")
    df["resistance"] = pd.to_numeric(df["symbol"].map(highs), errors="coerce")
    return df, swings


def cheapest_fifth(price_to_book: pd.Series) -> pd.Series:
    """True for value stocks: the cheapest fifth by price-to-book, rounded up, ties at the cutoff included.

    Only a positive P/B counts; a missing or negative one (negative book value) is never value.
    """
    pb = pd.to_numeric(price_to_book, errors="coerce")
    known = pb[pb > 0]
    if known.empty:
        return pd.Series(False, index=pb.index)
    cutoff = known.nsmallest(math.ceil(len(known) / 5)).max()
    return (pb > 0) & (pb <= cutoff)


def filter_results(
    df: pd.DataFrame, query: str = "", sector: Optional[str] = None, breakouts_only: bool = False, min_score: float = 0,
    watched: Optional[set[str]] = None, max_pb: Optional[float] = None,
) -> pd.DataFrame:
    """Apply the results page filters. A minimum score above 0 hides stocks without a score, and a
    maximum P/B hides stocks without one. Pass ``watched`` to keep only those symbols."""
    keep = pd.Series(True, index=df.index)
    if watched is not None:
        keep &= df["symbol"].isin(watched)
    query = (query or "").strip().lower()
    if query:
        text = df["symbol"].fillna("").astype(str) + " " + df["name"].fillna("").astype(str)
        keep &= text.str.lower().str.contains(query, regex=False)
    if sector:
        keep &= df["sector"] == sector
    if breakouts_only:
        keep &= df["breakout"]
    if min_score:
        keep &= df[F_SCORE_COLUMN] >= min_score
    if max_pb:
        keep &= pd.to_numeric(df["price_to_book"], errors="coerce") <= max_pb
    return df[keep]


def watchlist_rows(watchlist: pd.DataFrame, results: Optional[pd.DataFrame]) -> list[dict[str, Any]]:
    """Each watched stock with its latest result; ``listed`` is False when it is not in the results."""
    latest = results.set_index("symbol") if results is not None and not results.empty else pd.DataFrame()
    rows = []
    for item in watchlist.to_dict("records"):
        symbol = item["symbol"]
        listed = symbol in latest.index
        r = latest.loc[symbol] if listed else {}
        score = r.get(F_SCORE_COLUMN) if listed else None
        price = r.get("current_price") if listed else None
        rows.append({
            "symbol": symbol,
            "name": (r.get("name") if listed and pd.notna(r.get("name")) else "") or "",
            "note": item.get("note") or "",
            "listed": listed,
            "price": None if price is None or pd.isna(price) else f"{currency_for(symbol, r.get('currency'))}{price:,.2f}",
            "score": None if score is None or pd.isna(score) else f"{score:g}",
            "breakout": bool(listed and r.get("breakout")),
        })
    return rows


def currency_for(symbol: str, currency: Any = None) -> str:
    """The sign shown before a stock's money: from its saved currency, else its symbol."""
    return currency_sign(symbol, currency)


def format_market_cap(value: Any, symbol: str, currency: Any = None) -> str:
    """Rupee amounts in crore, as on Indian sites; others in billions."""
    if pd.isna(value):
        return "N/A"
    if listing_currency(symbol, currency) == "INR":
        return f"₹{value / 1e7:,.0f} cr"
    return f"{currency_for(symbol, currency)}{value / 1e9:,.1f}B"


def day_change(price: Any, previous_close: Any) -> Optional[float]:
    """Change since the previous close as a fraction (0.024 is +2.4%), or None when unknown."""
    if price is None or previous_close is None or pd.isna(price) or pd.isna(previous_close) or previous_close <= 0:
        return None
    return float(price) / float(previous_close) - 1


def table_rows(df: pd.DataFrame, watched: Optional[set[str]] = None) -> list[dict[str, Any]]:
    """Rows for the table. Numbers stay numbers so sorting works; missing values are None."""
    def number(value: Any, digits: int = 2) -> Optional[float]:
        return None if pd.isna(value) else round(float(value), digits)

    rows = []
    for _, r in df.iterrows():
        date = pd.to_datetime(r["Classic Breakout Date"], errors="coerce")
        change = day_change(r["current_price"], r.get("previous_close"))
        rows.append({
            "watched": 1 if watched and r["symbol"] in watched else 0,
            "symbol": r["symbol"],
            "name": r["name"] if pd.notna(r["name"]) else "",
            "sector": r["sector"] if pd.notna(r["sector"]) else "",
            "price": number(r["current_price"]),
            "day": None if change is None else round(change * 100, 2),
            "score": number(r[F_SCORE_COLUMN], 1),
            "status": r[F_SCORE_STATUS_COLUMN] if pd.notna(r[F_SCORE_STATUS_COLUMN]) else "Not scored yet",
            "breakout": ("Yes" if pd.isna(date) else f"{date:%Y-%m-%d}") if r["breakout"] else None,
            "breakout_date": None if not r["breakout"] or pd.isna(date) else f"{date:%Y-%m-%d}",
            "pe": number(r["pe_ratio"], 1),
            "pb": number(r.get("price_to_book"), 2),
            "from_high": None if pd.isna(r.get("below_52w_high")) else round(float(r["below_52w_high"]) * 100, 1),
            "currency": listing_currency(r["symbol"], r.get("currency")),
            "support": number(r["support"]),
            "resistance": number(r["resistance"]),
            "mcap": None if pd.isna(r["market_capitalization"]) else round(r["market_capitalization"] / 1e7),
        })
    return rows


def signal_rows(stock: pd.Series) -> list[tuple[str, str, str]]:
    """Return (signal, result, figures) for each signal, or [] if the stock was not scored."""
    results = {name: stock.get(F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name)) for name in SIGNALS}
    if all(pd.isna(value) for value in results.values()):
        return []
    raw = stock.get(F_SCORE_DETAILS_COLUMN)
    details = json.loads(raw) if isinstance(raw, str) else {}
    return [(name, value if isinstance(value, str) else "unknown", details.get(name, "")) for name, value in results.items()]


def download_frame(df: pd.DataFrame) -> pd.DataFrame:
    """The columns worth having in a download."""
    return df.drop(columns=[F_SCORE_DETAILS_COLUMN, BANK_DETAILS_COLUMN, "breakout"], errors="ignore")


def chart_options(hist: pd.DataFrame, swings: pd.DataFrame, support: float, resistance: float) -> dict[str, Any]:
    """ECharts options: price with its averages above, volume in its own panel below."""
    dates = [f"{d:%Y-%m-%d}" for d in hist.index]

    def values(series: pd.Series, digits: int = 2) -> list[Optional[float]]:
        return [None if pd.isna(v) else round(float(v), digits) for v in series]

    def line(name: str, series: pd.Series, color: str) -> dict[str, Any]:
        return {
            "name": name, "type": "line", "data": values(series), "showSymbol": False,
            "itemStyle": {"color": color}, "lineStyle": {"width": 2, "color": color},
        }

    close = hist["Close"]
    price = line("Price", close, PRICE_COLOR)
    levels = [(n, v) for n, v in (("Support", support), ("Resistance", resistance)) if pd.notna(v)]
    price["markLine"] = {
        "symbol": "none", "silent": True, "animation": False,
        "lineStyle": {"type": [6, 4], "width": 1.5, "color": MUTED},
        "data": [{
            "yAxis": round(float(v), 2),
            "label": {"formatter": f"{n} {v:,.2f}", "position": "insideStartTop" if n == "Resistance" else "insideStartBottom", "color": MUTED},
        } for n, v in levels],
    }

    known = set(dates)
    scan = settings.current()
    fast, slow = f"SMA {scan.fast_window}", f"SMA {scan.slow_window}"
    series = [
        price,
        line(fast, close.rolling(scan.fast_window).mean(), SMA20_COLOR),
        line(slow, close.rolling(scan.slow_window).mean(), SMA50_COLOR),
        line("EMA 20", close.ewm(span=20).mean(), EMA20_COLOR),
    ]
    down, up = "path://M0,0L10,0L5,9Z", "path://M0,9L10,9L5,0Z"
    for name, kind, shape in (("Swing high", "swing_high", down), ("Swing low", "swing_low", up)):
        rows = swings[swings["Swing Type"] == kind]
        points = [[str(d)[:10], round(float(p), 2)] for d, p in zip(rows["Date"], rows["Swing Price"])]
        series.append({
            "name": name, "type": "scatter", "symbol": shape, "symbolSize": 10,
            "itemStyle": {"color": INK, "borderColor": SURFACE, "borderWidth": 1},
            "data": [p for p in points if p[0] in known],
        })
    series.append({
        "name": "Volume", "type": "bar", "xAxisIndex": 1, "yAxisIndex": 1, "data": values(hist["Volume"], 0),
        "itemStyle": {"color": VOLUME_COLOR}, "barMaxWidth": 24,
    })
    axis = {"type": "category", "data": dates, "axisLine": {"lineStyle": {"color": GRID}}, "axisTick": {"show": False}}
    value_axis = {"type": "value", "axisLabel": {"color": MUTED}, "splitLine": {"lineStyle": {"color": GRID}}}
    return {
        "animation": False,
        "textStyle": {"color": INK},
        # EMA 20 runs close to SMA 20, so it starts hidden; click its legend entry to show it.
        "legend": {
            "top": 0, "left": 0, "textStyle": {"color": INK}, "selected": {"EMA 20": False},
            "data": ["Price", fast, slow, "EMA 20", "Swing high", "Swing low"],
        },
        "tooltip": {"trigger": "axis", "axisPointer": {"type": "cross", "label": {"show": False}}},
        "axisPointer": {"link": [{"xAxisIndex": "all"}]},
        "grid": [
            {"left": 64, "right": 16, "top": 40, "height": 250},
            {"left": 64, "right": 16, "top": 325, "height": 60},
        ],
        "xAxis": [
            {**axis, "gridIndex": 0, "axisLabel": {"show": False}},
            {**axis, "gridIndex": 1, "axisLabel": {"color": MUTED}},
        ],
        "yAxis": [
            {**value_axis, "gridIndex": 0, "scale": True},
            {**value_axis, "gridIndex": 1, "name": "Volume", "nameTextStyle": {"color": MUTED}, "splitNumber": 2,
             "axisLabel": {"color": MUTED, ":formatter": "v => v >= 1e6 ? v / 1e6 + 'M' : v >= 1e3 ? v / 1e3 + 'K' : v"}},
        ],
        "series": series,
    }


# ==================== Dashboard summaries ====================

MAX_SECTORS = 8


def score_distribution(df: pd.DataFrame) -> tuple[list[str], list[int]]:
    """Count scored stocks at each F-Score, 0 to 9."""
    scores = pd.to_numeric(df[F_SCORE_COLUMN], errors="coerce").dropna().round().astype(int)
    counts = scores.value_counts().reindex(range(10), fill_value=0)
    return [str(n) for n in range(10)], [int(n) for n in counts]


def sector_counts(df: pd.DataFrame) -> tuple[list[str], list[int]]:
    """Stocks per sector, largest first. Past the top sectors the rest fold into "Other"."""
    counts = df["sector"].fillna("Unknown").value_counts()
    if len(counts) > MAX_SECTORS:
        top = counts.iloc[: MAX_SECTORS - 1]
        counts = pd.concat([top, pd.Series({"Other": counts.iloc[MAX_SECTORS - 1:].sum()})])
    return [str(name) for name in counts.index], [int(n) for n in counts]


def signal_pass_counts(df: pd.DataFrame) -> list[tuple[str, int, int]]:
    """(signal, stocks passing, stocks with a known result) for each of the nine signals."""
    rows = []
    for name in SIGNALS:
        column = F_SCORE_SIGNAL_COLUMN_TEMPLATE.format(signal=name)
        values = df[column] if column in df.columns else pd.Series(dtype=object)
        rows.append((name, int((values == "pass").sum()), int(values.isin(["pass", "fail"]).sum())))
    return rows


def bar_options(
    categories: list[str], values: list[float], labels: list[str], tooltips: list[str],
    horizontal: bool = False, clickable: bool = False, max_value: Optional[float] = None,
) -> dict[str, Any]:
    """ECharts options for one series of bars, each labelled at its tip."""
    data = [
        {"value": value, "label": {"formatter": label}, "tooltipText": tip}
        for value, label, tip in zip(values, labels, tooltips)
    ]
    category_axis = {
        "type": "category", "data": categories, "axisTick": {"show": False},
        "axisLine": {"lineStyle": {"color": GRID}}, "axisLabel": {"color": MUTED, "interval": 0},
    }
    value_axis = {"type": "value", "minInterval": 1, "axisLabel": {"color": MUTED}, "splitLine": {"lineStyle": {"color": GRID}}}
    if horizontal:
        category_axis = {**category_axis, "inverse": True, "axisLabel": {"color": INK, "width": 180, "fontSize": 12, "overflow": "truncate", "interval": 0}}
        value_axis = {**value_axis, "show": False}
    if max_value is not None:
        value_axis["max"] = max_value
    return {
        "animation": False,
        "grid": {"left": 24 if horizontal else 8, "right": 56 if horizontal else 8, "top": 24, "bottom": 8, "containLabel": True},
        "tooltip": {"trigger": "item", "confine": True, ":formatter": "p => p.data.tooltipText"},
        "xAxis": value_axis if horizontal else category_axis,
        "yAxis": category_axis if horizontal else value_axis,
        "series": [{
            "type": "bar", "data": data, "barMaxWidth": 24, "cursor": "pointer" if clickable else "default",
            "itemStyle": {"color": PRICE_COLOR, "borderRadius": [0, 4, 4, 0] if horizontal else [4, 4, 0, 0]},
            "emphasis": {"itemStyle": {"color": "#9CC6F5"}},
            "label": {"show": True, "position": "right" if horizontal else "top", "color": INK},
        }],
    }
