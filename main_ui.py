#!/usr/bin/env python3
from nicegui import ui

from UI import homepage, theme
from UI.tickers_ui import symbols_page

symbols_page()


@ui.page("/")
def index_page() -> None:
    with theme.frame():
        homepage.home()


ui.run(title="Equity Project Dashboard")
