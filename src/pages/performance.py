"""Performance: the track record of real signals, the paper portfolio and the backtest, as tabs."""

from nicegui import ui

from src import theme
from src.backtest_page import backtest_tab
from src.paper_page import paper_tab
from src.track_page import track_tab

TABS = {"track": "Track record", "paper": "Paper portfolio", "backtest": "Backtest"}


def performance_page(tab: str = "track") -> None:
    """``tab`` comes from the address: /performance?tab=backtest opens the backtest."""
    tab = tab if tab in TABS else "track"
    with theme.page("performance"):
        with ui.tabs(value=tab).props("dense no-caps align=left inline-label active-color=white indicator-color=primary").classes(
                "w-full").style(f"border-bottom: 1px solid {theme.COLOURS['rule']}; color: {theme.COLOURS['soft']}") as tabs:
            for key, label in TABS.items():
                ui.tab(key, label)
        with ui.tab_panels(tabs, value=tab).props("animated=false").classes("w-full").style("background: transparent"):
            with ui.tab_panel("track").classes("gap-2").style("padding: 16px 0"):
                track_tab()
            with ui.tab_panel("paper").classes("gap-2").style("padding: 16px 0"):
                paper_tab()
            with ui.tab_panel("backtest").classes("gap-2").style("padding: 16px 0"):
                backtest_tab()
        tabs.on_value_change(lambda e: ui.navigate.history.replace(f"/performance?tab={e.value}"))
