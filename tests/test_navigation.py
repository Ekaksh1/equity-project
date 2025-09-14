#!/usr/bin/env python3
"""
Test script to run the application with new Apple-style navigation
"""

from nicegui import ui

from UI import theme
from UI.navigation import create_simple_nav

# Setup theme
theme.setup_theme()


@ui.page("/")
def test_page():
    """Test page to demonstrate the navigation"""
    with theme.frame():
        ui.label("🎉 Modern Navigation Test").classes("text-4xl font-bold text-gray-800 mb-4")
        ui.label("This is a test of the new navigation bar").classes("text-lg text-gray-600 mb-6")

        with ui.card().classes("p-6 mb-6"):
            ui.label("Navigation Features:").classes("text-xl font-semibold mb-3")
            ui.label("✓ Modern design with blur effects").classes("text-gray-700")
            ui.label("✓ Sticky positioning that follows as you scroll").classes("text-gray-700")
            ui.label("✓ Smooth hover animations").classes("text-gray-700")
            ui.label("✓ Responsive design for mobile devices").classes("text-gray-700")
            ui.label("✓ Dark background with semi-transparent overlay").classes("text-gray-700")

        with ui.card().classes("p-6"):
            ui.label("Try These Navigation Items:").classes("text-xl font-semibold mb-3")
            with ui.row().classes("gap-4"):
                ui.button("Go to Dashboard", on_click=lambda: ui.navigate.to("/")).classes(
                    "bg-blue-600 hover:bg-blue-700 text-white px-4 py-2"
                )
                ui.button("View Results", on_click=lambda: ui.navigate.to("/results")).classes(
                    "bg-green-600 hover:bg-green-700 text-white px-4 py-2"
                )
                ui.button("Manage Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes(
                    "bg-purple-600 hover:bg-purple-700 text-white px-4 py-2"
                )
                ui.button("Pipeline Control", on_click=lambda: ui.navigate.to("/pipeline")).classes(
                    "bg-orange-600 hover:bg-orange-700 text-white px-4 py-2"
                )


@ui.page("/test-nav")
def test_nav_only():
    """Page to test just the navigation component"""
    ui.label("Testing Navigation Only").classes("text-2xl font-bold p-4")
    create_simple_nav()

    with ui.column().classes("p-6"):
        ui.label("Navigation Test Page").classes("text-3xl font-bold mb-4")
        ui.label("This page shows just the navigation component").classes("text-lg text-gray-600")


if __name__ == "__main__":
    print("🚀 Starting Navigation Test...")
    print("📱 Features:")
    print("  - Modern navigation bar")
    print("  - Backdrop blur effects")
    print("  - Responsive design")
    print("  - Smooth hover animations")
    print("🌐 Open http://localhost:8080 to test")
    print("🔍 Try /test-nav for navigation-only view")

    ui.run(title="Modern Navigation Test", port=8080, show=True, reload=False)
