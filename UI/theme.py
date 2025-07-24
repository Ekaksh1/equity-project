from contextlib import contextmanager

from nicegui import ui

from UI.menu import menu


@contextmanager
def frame():
    """Custom page frame to share the same styling and behavior across all pages"""
    ui.colors(
        primary="#6EB7D6", secondary="#8153B6", accent="#111B1E", positive="#53B689"
    )
    # Create the left_drawer first so it can be referenced in the header
    left_drawer = ui.left_drawer().classes("bg-gray-900")
    with left_drawer:
        menu()

    with ui.header().classes("w-full gap-0"):
        ui.button(on_click=left_drawer.toggle(), icon="menu").props("flat color=white")
        ui.label("Equity Project").classes("font-bold")
        ui.space()

    with ui.column().classes("absolute-center items-center w-full h-full m-5"):
        yield
