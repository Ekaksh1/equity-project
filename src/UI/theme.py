"""Theme and styling for the Equity Analysis Dashboard"""

from contextlib import contextmanager

from nicegui import ui

from .navigation import create_simple_nav


@contextmanager
def frame():
    """Create a consistent frame layout for all pages with Apple-style navigation"""
    with ui.column().classes("w-full min-h-screen bg-gray-50"):
        # Modern navigation bar
        create_simple_nav()

        # Main content area
        with ui.column().classes("flex-1 p-6 max-w-7xl mx-auto w-full"):
            yield


def setup_theme():
    """Configure global theme settings"""
    ui.colors(
        primary="#2563eb",
        secondary="#64748b",
        accent="#059669",
        dark="#1f2937",
        positive="#10b981",
        negative="#ef4444",
        info="#3b82f6",
        warning="#f59e0b",
    )


def card_container():
    """Create a styled card container"""
    return ui.card().classes("p-6 shadow-md border border-gray-200 rounded-lg")


def metric_card(title: str, value: str, subtitle: str = None, color: str = "primary"):
    """Create a metric display card"""
    with ui.card().classes(f"p-4 bg-{color}-50 border border-{color}-200 rounded-lg"):
        ui.label(title).classes(f"text-{color}-600 text-sm font-medium")
        ui.label(value).classes("text-2xl font-bold text-gray-900 mt-1")
        if subtitle:
            ui.label(subtitle).classes("text-gray-500 text-xs mt-1")


def welcome_hero_section():
    """Create a styled hero section container for welcome page"""
    return ui.column().classes(
        "w-full text-center py-16 bg-gradient-to-br from-blue-600 via-blue-700 to-purple-800 text-white"
    )


def feature_card(icon: str, title: str, description: str, color: str = "blue"):
    """Create a feature card for the welcome page"""
    with ui.card().classes(
        f"p-6 text-center shadow-lg hover:shadow-xl transition-shadow border-t-4 border-{color}-500"
    ):
        ui.icon(icon, size="3rem").classes(f"text-{color}-500 mb-4")
        ui.label(title).classes("text-xl font-semibold mb-3 text-gray-800")
        ui.label(description).classes("text-gray-600 leading-relaxed")


def cta_button(text: str, onclick_action, icon: str = None, style: str = "primary"):
    """Create a call-to-action button for welcome page"""
    if style == "primary":
        classes = "bg-white text-blue-600 hover:bg-gray-100 px-8 py-3 text-lg font-semibold rounded-lg shadow-lg transition-all transform hover:scale-105"
    elif style == "secondary":
        classes = "bg-transparent border-2 border-white text-white hover:bg-white hover:text-blue-600 px-8 py-3 text-lg font-semibold rounded-lg transition-all"
    else:
        classes = "px-8 py-3 text-lg font-semibold rounded-lg transition-all"

    return ui.button(text, on_click=onclick_action, icon=icon).classes(classes)
