"""Stocks: every stock in one table with quick filters; a stock opens in a side panel."""

from datetime import datetime
from io import BytesIO
from typing import Any, Callable, Optional
from urllib.parse import quote

import pandas as pd
from nicegui import run as background
from nicegui import ui

from src import database, settings, store, theme, views
from src.config import F_SCORE_COLUMN, get_logger
from src.models import EquityTicker
from src.pages.common import button, day_label, empty, money, watched_symbols
from src.results import (
    bar_options,
    chart_options,
    download_frame,
    filter_results,
    format_market_cap,
    load_results,
    score_distribution,
    sector_counts,
    signal_pass_counts,
    signal_rows,
    table_rows,
)

logger = get_logger(__name__)
PASSING_SHOWN = 2

COLUMNS = [
    {"name": "name", "label": "Stock", "field": "name", "align": "left", "sortable": True},
    {"name": "score", "label": "F-Score", "field": "score", "align": "left", "sortable": True},
    {"name": "price", "label": "Price", "field": "price", "align": "right", "sortable": True},
    {"name": "day", "label": "Day", "field": "day", "align": "right", "sortable": True},
    {"name": "pb", "label": "P/B", "field": "pb", "align": "right", "sortable": True},
    {"name": "from_high", "label": "From high", "field": "from_high", "align": "right", "sortable": True},
    {"name": "breakout", "label": "Breakout", "field": "breakout_date", "align": "left", "sortable": True},
    {"name": "watched", "label": "★", "field": "watched", "align": "center", "sortable": True},
]

ROW_TEMPLATE = r"""
<q-tr :props="props" :class="props.row.selected ? 'sel' : ''" style="cursor: pointer"
      @click="() => $parent.$emit('pick', props.row.symbol)">
  <q-td key="name" :props="props" style="min-width: 150px; max-width: 230px">
    <div>{{ props.row.name || props.row.symbol }}</div>
    <div class="soft" style="font-size: 12px">{{ props.row.symbol }}</div>
  </q-td>
  <q-td key="score" :props="props" style="min-width: 120px; max-width: 170px">
    <template v-if="props.row.score !== null">
      <span style="white-space: nowrap"><span class="score-bar" aria-hidden="true"><i :style="{width: Math.min(100, Math.max(0, props.row.score / 9 * 100)) + '%'}"></i><b></b></span>{{ props.row.score }}</span>
    </template>
    <span v-else class="ledger-note">{{ props.row.score_label }}</span>
  </q-td>
  <q-td key="price" :props="props" style="white-space: nowrap">{{ props.row.price_text }}</q-td>
  <q-td key="day" :props="props" :class="props.row.day > 0 ? 'up' : props.row.day < 0 ? 'down' : ''">{{ props.row.day_text }}</q-td>
  <q-td key="pb" :props="props">{{ props.row.pb_text }}</q-td>
  <q-td key="from_high" :props="props">{{ props.row.from_high_text }}</q-td>
  <q-td key="breakout" :props="props">{{ props.row.breakout_text }}</q-td>
  <q-td key="watched" :props="props"><span v-if="props.row.watched" aria-label="Watched">★</span></q-td>
</q-tr>
"""


def stock_rows(df: pd.DataFrame, watched: set[str], selected: Optional[str] = None) -> list[dict[str, Any]]:
    """Table rows with the text each cell shows; numbers stay numbers for sorting."""
    rows = table_rows(df, watched)
    for row, (_, stock) in zip(rows, df.iterrows()):
        row["score_label"] = views.table_label(stock) or ""
        row["price_text"] = money(row["price"], row["symbol"], row["currency"])
        row["pb_text"] = "" if row["pb"] is None else f"{row['pb']:.2f}"
        row["from_high_text"] = "" if row["from_high"] is None else f"\u2212{row['from_high']:.1f}%"
        row["day_text"] = views.signed_pct(row["day"])
        row["breakout_text"] = views.short_date(row["breakout_date"]) or ("Breakout" if row["breakout"] else "")
        row["selected"] = row["symbol"] == selected
    return rows


def _download(df: pd.DataFrame, kind: str) -> None:
    stamp = f"{datetime.now():%Y%m%d_%H%M%S}"
    if kind == "csv":
        ui.download(download_frame(df).to_csv(index=False).encode("utf-8-sig"), f"equity_analysis_{stamp}.csv")
    else:
        buffer = BytesIO()
        download_frame(df).to_excel(buffer, index=False)
        ui.download(buffer.getvalue(), f"equity_analysis_{stamp}.xlsx")


def stocks_page(sector: Optional[str] = None, stock: Optional[str] = None) -> None:
    """Both come from the address: /stocks?sector=Technology, or /stocks?stock=TCS.NS to open a stock."""
    with theme.page("stocks"):
        if not store.has_results():
            _no_results("No results yet. Pick a stock list and run the analysis on the Today page.")
            return
        try:
            df, swings = load_results()
        except Exception as e:
            _no_results(f"Could not read the results: {e}")
            return
        if df.empty:
            _no_results("The results are empty. Run the analysis on the Today page.")
            return
        _StocksView(df, swings, sector, stock)


def _no_results(message: str) -> None:
    with ui.column().classes("ledger-section"):
        ui.html("<h2>Stocks</h2>", sanitize=False)
        empty(message)


class _StocksView:
    def __init__(self, df: pd.DataFrame, swings: pd.DataFrame, start_sector: Optional[str], start_stock: Optional[str]):
        self.df, self.swings = df, swings
        self.watched = watched_symbols()
        self.chip = "all"
        self.selected: Optional[str] = None
        sectors = sorted(df["sector"].dropna().unique())

        with ui.element("div").classes("ledger-cols stocks-cols"):
            with ui.column().classes("ledger-body"):
                self.chips = ui.row().classes("items-center gap-2 flex-wrap")
                with ui.row().classes("items-center gap-4 w-full flex-wrap"):
                    self.query = ui.input(placeholder="Search name or symbol").props("dense clearable dark").classes("w-56")
                    self.sector = ui.select({None: "All sectors", **{s: s for s in sectors}},
                                            value=start_sector if start_sector in sectors else None).props("dense dark").classes("w-48")
                    ui.element("span").style("margin-left: auto")
                    with ui.row().classes("gap-1"):
                        ui.button("CSV", on_click=lambda: _download(self.shown(), "csv"), color=None).props("flat no-caps").classes("ledger-text-btn")
                        ui.button("Excel", on_click=lambda: _download(self.shown(), "xlsx"), color=None).props("flat no-caps").classes("ledger-text-btn")
                with ui.expansion("More filters").classes("w-full"):
                    with ui.row().classes("items-center gap-6 flex-wrap"):
                        with ui.column().classes("gap-0 w-56"):
                            self.score_label = ui.label("Any F-Score").classes("soft")
                            self.min_score = ui.slider(min=0, max=9, step=1, value=0).props('aria-label="Minimum F-Score"')
                        self.max_pb = ui.number("Max P/B", min=0, step=0.5, format="%.1f").props(
                            "dense dark clearable").classes("w-28").tooltip("Hides stocks with no P/B")
                        self.breakouts = ui.switch("Breakouts only")
                        self.watched_only = ui.switch("Watched only")
                        ui.button("Clear filters", on_click=self.clear, color=None).props("flat no-caps").classes("ledger-text-btn")
                self.count = ui.label().classes("soft")
                self.table = ui.table(columns=COLUMNS, rows=[], row_key="symbol",
                                      pagination={"rowsPerPage": 25, "sortBy": "score", "descending": True})
                self.table.props('flat dense dark wrap-cells no-data-label="No stocks match these filters"').classes("w-full")
                self.table.add_slot("body", ROW_TEMPLATE)
                self.table.on("pick", lambda e: self.open(e.args))
                with ui.expansion("Charts").classes("w-full"):
                    self._charts()
            self.panel = ui.column().classes("ledger-side")

        for control in (self.query, self.sector, self.min_score, self.max_pb, self.breakouts, self.watched_only):
            control.on_value_change(self.refresh)
        self.refresh()
        if start_stock and start_stock in set(df["symbol"]):
            self.open(start_stock)
        else:
            self._panel_hint()

    # ----- filters and table -----

    def shown(self) -> pd.DataFrame:
        visible = views.chip_filter(self.df, self.chip, self.watched)
        return filter_results(visible, self.query.value, self.sector.value, self.breakouts.value, self.min_score.value,
                              self.watched if self.watched_only.value else None, self.max_pb.value)

    def set_chip(self, chip: str) -> None:
        self.chip = chip
        self.refresh()

    def clear(self) -> None:
        self.query.value, self.sector.value, self.min_score.value, self.max_pb.value = "", None, 0, None
        self.breakouts.value = self.watched_only.value = False
        self.set_chip("all")

    def refresh(self) -> None:
        if self.table.is_deleted:
            return
        counts = views.chip_counts(self.df, self.watched)
        self.chips.clear()
        with self.chips:
            for chip in views.CHIPS:
                ui.button(f"{views.CHIP_LABELS[chip]} {counts[chip]}", on_click=lambda c=chip: self.set_chip(c), color=None).props(
                    "flat no-caps dense").classes("chip" + (" chip-on" if chip == self.chip else ""))
        visible = self.shown()
        self.table.rows = stock_rows(visible, self.watched, self.selected)
        self.count.set_text(views.count_text(visible, self.df, self.chip))
        self.score_label.set_text(f"F-Score {self.min_score.value:g} or more" if self.min_score.value else "Any F-Score")

    # ----- charts -----

    def _charts(self) -> None:
        df = self.df
        scored = int(df[F_SCORE_COLUMN].notna().sum())
        with ui.element("div").classes("w-full").style(
                "display: grid; grid-template-columns: repeat(auto-fit, minmax(260px, 1fr)); gap: 18px"):
            bands, counts = score_distribution(df)
            self._chart("F-Score spread", f"{scored} of {len(df)} stocks scored, out of 9. The breakout scan looks at "
                                          f"{settings.current().f_score_cutoff} or more.",
                        bar_options(bands, counts, [str(n) if n else "" for n in counts],
                                    [f"F-Score {b}: {n} stock{'s' * (n != 1)}" for b, n in zip(bands, counts)]),
                        10 * 34 + 40)
            sectors, counts = sector_counts(df)
            self._chart("Stocks by sector", "Click a sector to show only its stocks.",
                        bar_options(sectors, counts, [str(n) for n in counts],
                                    [f"{s}: {n} stock{'s' * (n != 1)}" for s, n in zip(sectors, counts)],
                                    horizontal=True, clickable=True),
                        max(160, 34 * len(sectors) + 40), on_click=self._pick_sector)
            signals = signal_pass_counts(df)
            shares = [round(100 * passed / known) if known else 0 for _, passed, known in signals]
            self._chart("How often each check passes", "Share of scored stocks passing, out of those with figures.",
                        bar_options([n for n, _, _ in signals], shares,
                                    [f"{p} of {k}" if k else "no data" for _, p, k in signals],
                                    [f"{n}: {p} of {k} passed ({s}%)" if k else f"{n}: no data"
                                     for (n, p, k), s in zip(signals, shares)], horizontal=True, max_value=100),
                        9 * 34 + 40)

    @staticmethod
    def _chart(title: str, note: str, options: dict, height: int, on_click: Optional[Callable] = None) -> None:
        with ui.column().classes("gap-1 w-full"):
            ui.html(f"<h3>{title}</h3>", sanitize=True)
            ui.label(note).classes("soft")
            ui.echart(theme.chart(options), on_point_click=on_click).classes("w-full").style(f"height: {height}px")

    def _pick_sector(self, e) -> None:
        if e.name not in ("Other", "Unknown") and e.name in self.sector.options:
            self.sector.value = e.name

    # ----- side panel -----

    def _panel_hint(self) -> None:
        self.panel.clear()
        with self.panel:
            ui.html("<h2>Pick a stock</h2>", sanitize=False)
            empty("Click a row to see its verdict, price chart, checks and your note here.")

    def open(self, symbol: str) -> None:
        if self.panel.is_deleted or symbol not in set(self.df["symbol"]):
            return
        self.selected = symbol
        self.refresh()
        # on a narrow window the panel sits under the table, so bring it into view
        ui.run_javascript(f"if (window.innerWidth < 1000) document.getElementById('c{self.panel.id}')"
                          "?.scrollIntoView({behavior: 'smooth', block: 'start'})")
        stock = self.df[self.df["symbol"] == symbol].iloc[0]
        self.panel.clear()
        with self.panel:
            name = stock["name"] if pd.notna(stock["name"]) else symbol
            ui.label(name).classes("serif").style("font-size: 21px")
            with ui.row().classes("items-baseline gap-3"):
                price = None if pd.isna(stock["current_price"]) else float(stock["current_price"])
                ui.label(money(price, symbol, stock.get("currency")) or "No price")
                row = next((r for r in self.table.rows if r["symbol"] == symbol), {})
                day_label(row.get("day"))
                ui.label(symbol).classes("soft")
            ui.label(views.verdict(stock)).classes("ledger-verdict")
            reason = views.pick_reason(stock)
            if reason:
                ui.label(f"Main pick: {reason}").style(f"color: {theme.COLOURS['accent']}; font-weight: 600")
            if views.is_weak(stock.get(F_SCORE_COLUMN)):
                ui.label(views.WEAK_WARNING).classes("down")
            distress = views.distress_warning(stock)
            if distress:
                ui.label(distress).classes("down")
            pledge = views.pledge_warning(stock)
            if pledge:
                ui.label(pledge).classes("down")
            chart = ui.column().classes("w-full items-center")
            with chart:
                ui.spinner(size="md")
            _figures(stock, symbol)
            _checks(stock)
            _watch_controls(symbol, self._watch_changed)
        ui.navigate.history.replace(f"/stocks?stock={quote(symbol)}")
        self._load_chart(chart, stock, symbol)

    def _load_chart(self, chart: ui.column, stock: pd.Series, symbol: str) -> None:
        async def load() -> None:
            hist = await background.io_bound(EquityTicker(symbol, fetch=False).get_historical_data, 1)
            if chart.is_deleted:
                return  # another stock was opened, or the page was left
            chart.clear()
            with chart:
                if hist is None or hist.empty:
                    ui.label("Could not load the price history.").classes("soft")
                else:
                    options = chart_options(hist, self.swings[self.swings["symbol"] == symbol], stock["support"], stock["resistance"])
                    ui.echart(theme.chart(options)).classes("w-full").style("height: 300px")
        ui.timer(0, load, once=True)

    def _watch_changed(self) -> None:
        self.watched = watched_symbols()
        self.refresh()


def _high_text(stock: pd.Series, price) -> str:
    """'₹2,600.00, 4.9% below it (near)' or empty when there is not a year of prices."""
    high, below = stock.get("high_52w"), stock.get("below_52w_high")
    if pd.isna(high) or pd.isna(below):
        return ""
    return f"{price(high)}, {below:.1%} below it" + (" (near)" if bool(stock.get("near_high")) else "")


def _figures(stock: pd.Series, symbol: str) -> None:
    def plain(value, suffix: str = "") -> str:
        return "" if pd.isna(value) else f"{value:,.2f}{suffix}"

    def price(value) -> str:
        return "" if pd.isna(value) else money(float(value), symbol, stock.get("currency"))

    pb = stock.get("price_to_book")
    pb_text = "" if pd.isna(pb) else f"{pb:,.2f}" + (", in the cheapest fifth" if pd.notna(stock.get("value")) and bool(stock.get("value")) else "")

    items = [
        ("Sector", "" if pd.isna(stock.get("sector")) else str(stock.get("sector"))),
        ("Industry", "" if pd.isna(stock.get("industry")) else str(stock.get("industry"))),
        ("Market cap", format_market_cap(stock.get("market_capitalization"), symbol, stock.get("currency"))),
        ("P/E", plain(stock.get("pe_ratio"))),
        ("P/B", pb_text),
        ("52-week high", _high_text(stock, price)),
        ("Dividend yield", plain(stock.get("dividend_yield"), "%")),
        ("Traded value", views.traded_value_text(stock.get("avg_traded_value"), stock.get("thin"))),
        ("Altman Z-Score", views.z_score_text(stock)),
        ("Promoter pledge", views.pledge_text(stock)),
        ("Beta", plain(stock.get("beta"))),
        ("Support", price(stock.get("support"))),
        ("Resistance", price(stock.get("resistance"))),
    ]
    with ui.element("div").classes("w-full").style(
            "display: grid; grid-template-columns: 1fr 1fr; gap: 6px 16px; margin: 8px 0"):
        for label, value in items:
            with ui.column().classes("gap-0").style("min-width: 0"):
                ui.label(label).classes("soft").style("font-size: 12px")
                ui.label(value if value and value != "N/A" else "Not known")


def _checks(stock: pd.Series) -> None:
    bank = views.bank_rows(stock)
    rows = signal_rows(stock) or bank
    if not rows:
        return
    groups = views.grouped_checks(rows)

    def check(mark: str, kind: str, name: str, figures: str) -> None:
        with ui.row().classes("items-start gap-2 no-wrap w-full"):
            ui.label(mark).classes(kind).style("width: 14px").props('aria-hidden="true"')
            word = {"up": "Pass", "down": "Fail"}.get(kind, "Not known")
            ui.label(f"{name}: {figures}" if figures else name).props(f'aria-label="{word}: {name}. {figures}"')

    if groups["failing"]:
        ui.html("<h3 style='margin-top:10px'>Failing</h3>", sanitize=False)
        for name, figures in groups["failing"]:
            check("✗", "down", name, figures)
    if groups["passing"]:
        ui.html(f"<h3 style='margin-top:10px'>Passing ({len(groups['passing'])})</h3>", sanitize=False)
        for name, figures in groups["passing"][:PASSING_SHOWN]:
            check("✓", "up", name, figures)
        rest = groups["passing"][PASSING_SHOWN:]
        if rest:
            with ui.expansion(f"Show all {len(groups['passing'])}").classes("w-full"):
                for name, figures in rest:
                    check("✓", "up", name, figures)
    if groups["unknown"]:
        with ui.expansion(f"Not known ({len(groups['unknown'])})").classes("w-full"):
            ui.label(f"{'The bank' if rows is bank else 'Yahoo'} gave no figures for these.").classes("soft")
            for name, figures in groups["unknown"]:
                check("?", "soft", name, figures)


def _watch_controls(symbol: str, on_change: Callable[[], None]) -> None:
    """Watch the stock and keep a note of why."""
    saved = database.watchlist()
    found = saved[saved["symbol"] == symbol]
    state = {"watched": not found.empty}
    ui.html("<h3 style='margin-top:10px'>Your note</h3>", sanitize=False)
    note = ui.textarea(placeholder="Why you are watching it",
                       value=found["note"].iloc[0] if not found.empty and pd.notna(found["note"].iloc[0]) else "")
    note.props("autogrow outlined dense dark").classes("w-full")
    with ui.row().classes("gap-2"):
        star = button("Watch")
        save = ui.button("Save note", color=None).props("flat no-caps").classes("ledger-text-btn")

    def show() -> None:
        star.text = "Watching ★" if state["watched"] else "Watch"

    def changed(message: str) -> None:
        show()
        ui.notify(message, color="positive")
        on_change()

    def toggle() -> None:
        if state["watched"]:
            database.unwatch(symbol)
            state["watched"] = False
            changed(f"Stopped watching {symbol}")
        else:
            database.watch(symbol, note.value)
            state["watched"] = True
            changed(f"Watching {symbol}")

    def save_note() -> None:
        database.watch(symbol, note.value)
        state["watched"] = True
        changed("Note saved")

    star.on_click(toggle)
    save.on_click(save_note)
    show()
