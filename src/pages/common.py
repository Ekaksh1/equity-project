"""Small building blocks the pages share: ruled tables, stock links, score bars, figures."""

from contextlib import contextmanager
from typing import Any, Awaitable, Callable, Iterator, Optional
from urllib.parse import quote

from nicegui import ui

from src import database, views
from src.results import currency_for
from src.views import signed_pct


def watched_symbols() -> set[str]:
    try:
        return database.watched_symbols()
    except Exception:
        return set()


def stock_href(symbol: str) -> str:
    return f"/stocks?stock={quote(symbol)}"


def stock_link(symbol: str, name: str = "", watched: Optional[set[str]] = None) -> None:
    """The stock's name (or symbol), opening it on the Stocks page; a star when watched."""
    with ui.row().classes("items-center gap-1 no-wrap"):
        ui.link(name or symbol, stock_href(symbol)).tooltip(symbol)
        if watched and symbol in watched:
            ui.label("★").classes("soft").tooltip("On your watchlist")


def money(price: Optional[float], symbol: str, currency: Optional[str] = None) -> str:
    return "" if price is None else f"{currency_for(symbol, currency)}{price:,.2f}"


def day_label(day: Optional[float]) -> None:
    """Day's change with its sign, green or red; nothing when unknown."""
    text = signed_pct(day)
    label = ui.label(text)
    if day is not None and text != "0.0%":
        label.classes("up" if day > 0 else "down")


def score_cell(score: Optional[float], missing_text: str = "Not scored") -> None:
    """A bar out of 9 with the breakout scan's cutoff marked, then the number."""
    if score is None:
        ui.label(missing_text).classes("ledger-note")
        return
    with ui.row().classes("items-center gap-0 no-wrap"):
        ui.html(f'<span class="score-bar" aria-hidden="true"><i style="width:{views.score_bar_percent(score):.1f}%"></i><b></b></span>',
                sanitize=False)
        ui.label(f"{score:g}")


@contextmanager
def table(headers: list[tuple[str, str]]) -> Iterator[None]:
    """A ruled table. ``headers`` are (text, extra class such as 'num'). Add rows with ``row()``."""
    with ui.element("table").classes("ledger-table"):
        with ui.element("thead"), ui.element("tr"):
            for text, extra in headers:
                with ui.element("th").classes(extra):
                    ui.label(text)
        with ui.element("tbody"):
            yield


@contextmanager
def row(selected: bool = False) -> Iterator[ui.element]:
    with ui.element("tr").classes("sel" if selected else "") as tr:
        yield tr


@contextmanager
def cell(extra: str = "") -> Iterator[ui.element]:
    with ui.element("td").classes(extra) as td:
        yield td


def text_cell(text: Any, extra: str = "") -> None:
    with cell(extra):
        ui.label("" if text is None else str(text))


def button(text: str, on_click=None, primary: bool = False) -> ui.button:
    return ui.button(text, on_click=on_click, color=None).props("flat no-caps").classes(
        "ledger-btn-primary" if primary else "ledger-btn")


def empty(message: str) -> None:
    ui.label(message).classes("soft")


def close_then(dialog: Any, action: Callable[[], Awaitable[Any]]) -> Callable[[], Awaitable[None]]:
    """A click handler that closes a dialog and then runs ``action``, awaiting it.
    A lambda returning (dialog.close(), action()) would drop the coroutine unrun."""
    async def handler() -> None:
        dialog.close()
        await action()
    return handler
