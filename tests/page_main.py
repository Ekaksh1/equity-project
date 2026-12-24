"""Main file for the page tests: the real routes, run by NiceGUI's simulated user (no server)."""

from nicegui import ui

from app import register_pages

register_pages()
ui.run(storage_secret="page tests", dark=True)
