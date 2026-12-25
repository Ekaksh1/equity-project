"""The app's look: dark grey Ledger colours, local fonts, page header and chart styling."""

import copy
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from nicegui import ui

FONT_DIR = Path(__file__).resolve().parent.parent / "static" / "fonts"
FONT_URL = "/fonts"

COLOURS = {
    "bg": "#2A2A2C",      # page background
    "side": "#323235",    # side column, panels
    "raised": "#38383C",  # selected row
    "ink": "#DEDEE0",     # body text
    "head": "#F4F4F5",    # headings
    "soft": "#A3A3A8",    # secondary text
    "rule": "#3E3E42",    # rules and dividers
    "accent": "#E8798B",  # active menu item, header rule, primary button, cutoff mark
    "up": "#6CC79A",      # gain, pass
    "down": "#E8798B",    # loss, fail
}

# Chart series colours, each at least 5:1 against the page background.
CHART_SERIES = {
    "price": "#6AA8F0",
    "sma20": "#F28C5B",
    "sma50": "#3CC8A0",
    "ema20": "#F2B640",
    "volume": "#5A5A60",
}

MENU = {
    "today": ("/", "Today"),
    "stocks": ("/stocks", "Stocks"),
    "performance": ("/performance", "Performance"),
    "settings": ("/settings", "Settings"),
}

_C = COLOURS
CSS = f"""
@font-face {{ font-family: "Newsreader"; src: url("{FONT_URL}/Newsreader.ttf") format("truetype");
  font-weight: 200 800; font-style: normal; font-display: swap; }}
@font-face {{ font-family: "Newsreader"; src: url("{FONT_URL}/Newsreader-Italic.ttf") format("truetype");
  font-weight: 200 800; font-style: italic; font-display: swap; }}
@font-face {{ font-family: "Public Sans"; src: url("{FONT_URL}/PublicSans.ttf") format("truetype");
  font-weight: 100 900; font-style: normal; font-display: swap; }}
@font-face {{ font-family: "Public Sans"; src: url("{FONT_URL}/PublicSans-Italic.ttf") format("truetype");
  font-weight: 100 900; font-style: italic; font-display: swap; }}

body, .q-page, .nicegui-content {{ background: {_C["bg"]}; color: {_C["ink"]}; }}
body {{ font-family: "Public Sans", "Segoe UI", sans-serif; font-size: 14px; line-height: 1.5;
  font-variant-numeric: tabular-nums; }}
.nicegui-content {{ padding: 0; gap: 0; }}
h1, h2, h3, .serif {{ font-family: "Newsreader", Georgia, serif; color: {_C["head"]}; font-weight: 600; margin: 0; }}
h1 {{ font-size: 28px; line-height: 1.2; }}
h2 {{ font-size: 21px; line-height: 1.25; }}
h3 {{ font-size: 16px; line-height: 1.3; }}
a {{ color: {_C["head"]}; text-decoration: none; }}
a:hover {{ text-decoration: underline; text-decoration-color: {_C["accent"]}; }}
:focus-visible {{ outline: 2px solid {_C["accent"]}; outline-offset: 2px; }}

.ledger-header {{ display: flex; align-items: baseline; flex-wrap: wrap; gap: 8px 24px; width: 100%;
  padding: 18px 28px 12px; border-bottom: 3px double {_C["accent"]}; }}
.ledger-nav {{ display: flex; gap: 22px; margin-left: auto; flex-wrap: wrap; }}
.ledger-nav a {{ color: {_C["soft"]}; padding-bottom: 2px; }}
.ledger-nav a.on {{ color: {_C["accent"]}; border-bottom: 2px solid {_C["accent"]}; }}
.ledger-nav a:hover {{ color: {_C["head"]}; text-decoration: none; }}
.ledger-main {{ width: 100%; max-width: 1280px; margin: 0 auto; padding: 0 28px 40px; gap: 0; }}
.ledger-line {{ display: flex; align-items: center; flex-wrap: wrap; gap: 8px 16px; width: 100%;
  padding: 10px 0; border-bottom: 1px solid {_C["rule"]}; color: {_C["soft"]}; }}
.ledger-cols {{ display: grid; grid-template-columns: minmax(0, 1fr) 300px; width: 100%; align-items: start; }}
.ledger-cols > .ledger-body {{ padding: 18px 24px 24px 0; min-width: 0; gap: 6px; }}
.ledger-side {{ background: {_C["side"]}; border-left: 1px solid {_C["rule"]}; padding: 18px 18px 24px;
  min-height: 100%; gap: 6px; }}
.stocks-cols {{ grid-template-columns: minmax(0, 1fr) 360px; }}
@media (max-width: 1000px) {{ .stocks-cols {{ grid-template-columns: minmax(0, 1fr); }}
  .stocks-cols > .ledger-body {{ padding-right: 0; }}
  .stocks-cols > .ledger-side {{ border-left: 0; border-top: 1px solid {_C["rule"]}; }} }}
.ledger-setting {{ display: grid; grid-template-columns: minmax(140px, 200px) minmax(0, 1fr); gap: 8px 24px; }}
@media (max-width: 960px) {{ .ledger-setting {{ grid-template-columns: minmax(0, 1fr); }} }}
@media (max-width: 820px) {{
  .ledger-cols {{ grid-template-columns: minmax(0, 1fr); }}
  .ledger-cols > .ledger-body {{ padding-right: 0; }}
  .ledger-side {{ border-left: 0; border-top: 1px solid {_C["rule"]}; }}
  .today-cols > .ledger-side {{ order: -1; border-top: 0; border-bottom: 1px solid {_C["rule"]}; }}
  .ledger-nav {{ margin-left: 0; }}
  .ledger-main, .ledger-header {{ padding-left: 16px; padding-right: 16px; }}
}}
.ledger-section {{ width: 100%; padding: 16px 0; border-bottom: 1px solid {_C["rule"]}; gap: 6px; }}
.ledger-section:last-child {{ border-bottom: 0; }}
.ledger-note {{ font-family: "Newsreader", Georgia, serif; font-style: italic; color: {_C["soft"]}; }}
.ledger-verdict {{ font-family: "Newsreader", Georgia, serif; font-size: 17px; color: {_C["head"]}; }}
.soft {{ color: {_C["soft"]}; }}
.up {{ color: {_C["up"]}; }}
.down {{ color: {_C["down"]}; }}
.num {{ text-align: right; font-variant-numeric: tabular-nums; }}
.run-steps {{ display: grid; grid-template-columns: 1.2em max-content max-content max-content 1fr;
  gap: 2px 16px; align-items: baseline; font-variant-numeric: tabular-nums; }}
.run-steps .mark {{ text-align: center; }}
.run-steps .waiting, .run-steps .not-run {{ color: {_C["soft"]}; }}
.run-steps .running {{ color: {_C["head"]}; }}
.run-steps .done .mark {{ color: {_C["up"]}; }}
.run-steps .failed {{ color: {_C["down"]}; }}
.run-log {{ font-family: ui-monospace, Consolas, monospace; font-size: 12px; line-height: 1.5;
  white-space: pre-wrap; overflow-wrap: anywhere; margin: 0; color: {_C["soft"]}; }}
.run-log .warn {{ color: {CHART_SERIES["ema20"]}; }}
.run-log .error {{ color: {_C["down"]}; }}

table.ledger-table {{ width: 100%; border-collapse: collapse; }}
.ledger-table th, .ledger-table td {{ text-align: left; padding: 7px 10px; font-weight: 500; vertical-align: top; }}
.ledger-table th {{ color: {_C["soft"]}; font-size: 12px; border-bottom: 1px solid {_C["accent"]}; }}
.ledger-table td {{ border-bottom: 1px solid {_C["rule"]}; }}
.ledger-table th.num, .ledger-table td.num {{ text-align: right; }}
.ledger-table tr.sel td {{ background: {_C["raised"]}; }}

.score-bar {{ position: relative; display: inline-block; width: 72px; height: 6px; border-radius: 3px;
  background: {_C["rule"]}; vertical-align: middle; margin-right: 8px; }}
.score-bar > i {{ position: absolute; left: 0; top: 0; bottom: 0; border-radius: 3px; background: {_C["head"]}; opacity: .75; }}
.score-bar > b {{ position: absolute; left: var(--cutoff, 44.44%); top: -3px; bottom: -3px; width: 1px; background: {_C["accent"]}; }}

.chip {{ border: 1px solid {_C["rule"]}; border-radius: 14px; padding: 2px 12px; color: {_C["soft"]};
  cursor: pointer; background: transparent; font: inherit; }}
.chip:hover {{ color: {_C["head"]}; }}
.chip-on {{ border-color: {_C["accent"]}; color: {_C["head"]}; }}

.q-btn.ledger-btn {{ border: 1px solid {_C["accent"]}; color: {_C["head"]}; background: transparent;
  border-radius: 6px; text-transform: none; font-weight: 500; letter-spacing: 0; }}
.q-btn.ledger-btn-primary {{ background: {_C["accent"]}; color: #1E1E20; border-radius: 6px;
  text-transform: none; font-weight: 600; letter-spacing: 0; }}
.q-btn.ledger-text-btn {{ color: {_C["soft"]}; text-transform: none; letter-spacing: 0; padding: 0 4px; min-height: 0; }}
.q-expansion-item .q-item {{ padding-left: 0; padding-right: 0; min-height: 36px; }}
.q-expansion-item .q-item__label {{ font-family: "Newsreader", Georgia, serif; color: {_C["head"]}; font-size: 15px; }}
.q-table__card, .q-table__container {{ background: transparent; box-shadow: none; }}
.q-table thead th {{ color: {_C["soft"]}; border-bottom: 1px solid {_C["accent"]}; font-weight: 500; }}
.q-table tbody td {{ border-color: {_C["rule"]}; }}
.q-dialog .q-card, .q-menu {{ background: {_C["side"]}; color: {_C["ink"]}; }}
.q-linear-progress {{ color: {_C["accent"]}; }}
"""


def css() -> str:
    """The page styles, with the score bars' cutoff mark at the current F-Score cutoff."""
    from src import settings  # here, so the theme can be imported before the settings

    return CSS + f":root {{ --cutoff: {100 * settings.current().f_score_cutoff / 9:.2f}%; }}\n"


def apply() -> None:
    """Add the fonts, page styles and dark Quasar components to the current page."""
    ui.add_css(css())
    ui.dark_mode(True)
    ui.colors(primary=_C["accent"], secondary=_C["soft"], accent=_C["accent"], dark=_C["bg"],
              positive=_C["up"], negative=_C["down"], info=CHART_SERIES["price"], warning=CHART_SERIES["ema20"])
    ui.query("body").style(f"background: {_C['bg']}")


def header(active: str) -> None:
    with ui.element("header").classes("ledger-header"):
        ui.link("EquityFlow", "/").classes("serif").style(f"font-size: 28px; color: {_C['head']}")
        with ui.element("nav").classes("ledger-nav"):
            for key, (path, label) in MENU.items():
                link = ui.link(label, path)
                if key == active:
                    link.classes("on").props('aria-current="page"')


@contextmanager
def page(active: str) -> Iterator[ui.column]:
    """Draw the look and header, then yield the page's main column. ``active`` is a key of MENU."""
    apply()
    header(active)
    with ui.column().classes("ledger-main") as main:
        yield main


def chart(options: dict[str, Any]) -> dict[str, Any]:
    """A copy of ECharts options in the app's colours. Series data is left alone."""
    styled = copy.deepcopy(options)
    styled["backgroundColor"] = "transparent"
    styled["textStyle"] = {**styled.get("textStyle", {}), "color": _C["ink"], "fontFamily": "Public Sans, sans-serif"}
    tooltip = styled.setdefault("tooltip", {})
    tooltip.update({"backgroundColor": _C["side"], "borderColor": _C["rule"], "textStyle": {"color": _C["ink"]}})
    for key in ("xAxis", "yAxis"):
        axes = styled.get(key)
        for axis in axes if isinstance(axes, list) else [axes] if isinstance(axes, dict) else []:
            axis.setdefault("axisLine", {}).setdefault("lineStyle", {})["color"] = _C["rule"]
            axis.setdefault("axisLabel", {})["color"] = _C["soft"]
            axis.setdefault("splitLine", {}).setdefault("lineStyle", {})["color"] = _C["rule"]
            if "nameTextStyle" in axis:
                axis["nameTextStyle"]["color"] = _C["soft"]
    legend = styled.get("legend")
    if isinstance(legend, dict):
        legend.setdefault("textStyle", {})["color"] = _C["ink"]
    return styled
