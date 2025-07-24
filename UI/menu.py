from nicegui import ui


def menu() -> None:
    ui.link("Home", "/").classes(replace="text-white")
    ui.link("Symbols", "/symbols").classes(replace="text-white")
