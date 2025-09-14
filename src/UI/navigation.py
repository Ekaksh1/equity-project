"""Modern navigation bar component for Equity Analysis Dashboard"""

from nicegui import ui


def create_navigation():
    """Create a modern navigation bar"""

    # Add custom CSS for the navigation
    ui.add_head_html("""
    <style>
        .modern-nav {
            background-color: rgba(0, 0, 0, 0.8) !important;
            backdrop-filter: blur(20px) !important;
            -webkit-backdrop-filter: blur(20px) !important;
            border-bottom: 1px solid rgba(255, 255, 255, 0.1) !important;
            position: sticky !important;
            top: 0 !important;
            z-index: 999 !important;
        }

        .nav-item {
            color: #f5f5f7 !important;
            font-size: 12px !important;
            font-weight: 400 !important;
            letter-spacing: -0.01em !important;
            line-height: 1.33337 !important;
            padding: 8px 12px !important;
            margin: 0 4px !important;
            border-radius: 4px !important;
            transition: all 0.3s ease !important;
            text-decoration: none !important;
            border: none !important;
            background: transparent !important;
            cursor: pointer !important;
            white-space: nowrap !important;
        }

        .nav-item:hover {
            background-color: rgba(255, 255, 255, 0.1) !important;
            color: #ffffff !important;
        }

        .nav-item.active {
            background-color: rgba(255, 255, 255, 0.15) !important;
            color: #ffffff !important;
        }

        .nav-logo {
            color: #f5f5f7 !important;
            font-size: 16px !important;
            font-weight: 500 !important;
            margin-right: 20px !important;
        }

        .nav-container {
            max-width: 980px !important;
            margin: 0 auto !important;
            padding: 0 22px !important;
            height: 44px !important;
            display: flex !important;
            align-items: center !important;
            justify-content: space-between !important;
        }

        .nav-links {
            display: flex !important;
            align-items: center !important;
            gap: 4px !important;
        }

        .nav-right {
            display: flex !important;
            align-items: center !important;
            gap: 8px !important;
        }

        /* Mobile responsive */
        @media (max-width: 768px) {
            .nav-container {
                padding: 0 16px !important;
            }

            .nav-item {
                font-size: 11px !important;
                padding: 6px 8px !important;
                margin: 0 2px !important;
            }

            .nav-links {
                gap: 2px !important;
            }
        }
    </style>
    """)

    # Navigation bar container
    with ui.row().classes("modern-nav w-full").style("margin: 0; padding: 0;"):
        with ui.row().classes("nav-container w-full"):
            # Left side - Logo/Brand
            with ui.row().classes("items-center"):
                ui.label("📊").classes("nav-logo")

            # Center - Main navigation links
            with ui.row().classes("nav-links"):
                ui.button("Dashboard", on_click=lambda: ui.navigate.to("/")).classes("nav-item")

                ui.button("Results", on_click=lambda: ui.navigate.to("/results")).classes(
                    "nav-item"
                )

                ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes(
                    "nav-item"
                )

                ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline")).classes(
                    "nav-item"
                )

                ui.button("Analysis", on_click=lambda: ui.navigate.to("/analysis")).classes(
                    "nav-item"
                )

            # Right side - Additional actions
            with ui.row().classes("nav-right"):
                ui.button(
                    "Support", on_click=lambda: ui.notify("Support coming soon!", color="info")
                ).classes("nav-item")


def create_enhanced_navigation():
    """Alternative navigation with enhanced styling"""

    # Enhanced CSS for professional look
    ui.add_head_html("""
    <style>
        .enhanced-nav {
            background-color: rgba(22, 22, 23, 0.8) !important;
            backdrop-filter: saturate(180%) blur(20px) !important;
            -webkit-backdrop-filter: saturate(180%) blur(20px) !important;
            border-bottom: 0.5px solid rgba(255, 255, 255, 0.1) !important;
            position: sticky !important;
            top: 0 !important;
            z-index: 1000 !important;
            height: 48px !important;
        }

        .enhanced-nav-content {
            max-width: 980px !important;
            margin: 0 auto !important;
            padding: 0 22px !important;
            height: 100% !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
        }

        .enhanced-nav-item {
            color: #f5f5f7 !important;
            font-size: 12px !important;
            font-weight: 400 !important;
            letter-spacing: -0.01em !important;
            line-height: 1.33337 !important;
            padding: 0 8px !important;
            margin: 0 12px !important;
            height: 44px !important;
            display: flex !important;
            align-items: center !important;
            border: none !important;
            background: transparent !important;
            cursor: pointer !important;
            white-space: nowrap !important;
            transition: color 0.3s ease !important;
            text-decoration: none !important;
            font-family: "SF Pro Display", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
        }

        .enhanced-nav-item:hover {
            color: #ffffff !important;
        }

        .enhanced-nav-item.active {
            color: #0071e3 !important;
        }

        .nav-logo {
            color: #f5f5f7 !important;
            font-size: 18px !important;
            margin-right: 16px !important;
            margin-left: -12px !important;
        }

        /* Mobile responsive */
        @media (max-width: 833px) {
            .enhanced-nav-content {
                padding: 0 16px !important;
                justify-content: space-between !important;
            }

            .enhanced-nav-item {
                font-size: 11px !important;
                margin: 0 8px !important;
            }
        }

        @media (max-width: 600px) {
            .enhanced-nav-item {
                margin: 0 4px !important;
                padding: 0 6px !important;
            }
        }
    </style>
    """)

    # Enhanced navigation
    with ui.row().classes("enhanced-nav w-full").style("margin: 0; padding: 0;"):
        with ui.row().classes("enhanced-nav-content w-full"):
            # Logo
            ui.label("📊").classes("nav-logo")

            # Navigation items
            ui.button("Dashboard", on_click=lambda: ui.navigate.to("/")).classes(
                "enhanced-nav-item"
            )

            ui.button("Analysis", on_click=lambda: ui.navigate.to("/results")).classes(
                "enhanced-nav-item"
            )

            ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes(
                "enhanced-nav-item"
            )

            ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline")).classes(
                "enhanced-nav-item"
            )

            ui.button(
                "Reports", on_click=lambda: ui.notify("Reports feature coming soon!", color="info")
            ).classes("enhanced-nav-item")

            ui.button(
                "Settings", on_click=lambda: ui.notify("Settings coming soon!", color="info")
            ).classes("enhanced-nav-item")


def create_simple_nav():
    """Simplified modern navigation bar"""

    ui.add_head_html("""
    <style>
        .simple-nav {
            background: linear-gradient(135deg, rgba(37, 99, 235, 0.95), rgba(59, 130, 246, 0.9)) !important;
            backdrop-filter: saturate(180%) blur(20px) !important;
            -webkit-backdrop-filter: saturate(180%) blur(20px) !important;
            border-bottom: 1px solid rgba(255, 255, 255, 0.2) !important;
            box-shadow: 0 1px 3px 0 rgba(0, 0, 0, 0.1), 0 1px 2px 0 rgba(0, 0, 0, 0.06) !important;
            position: sticky !important;
            top: 0 !important;
            z-index: 1000 !important;
            height: 64px !important;
            width: 100% !important;
        }

        .simple-nav-content {
            max-width: 980px !important;
            margin: 0 auto !important;
            padding: 0 22px !important;
            height: 100% !important;
            display: flex !important;
            align-items: center !important;
            justify-content: center !important;
            gap: 40px !important;
        }

        .simple-nav-item {
            color: #ffffff !important;
            font-size: 14px !important;
            font-weight: 500 !important;
            letter-spacing: -0.01em !important;
            padding: 8px 16px !important;
            margin: 0 !important;
            border: none !important;
            border-radius: 8px !important;
            background: rgba(255, 255, 255, 0.1) !important;
            cursor: pointer !important;
            transition: all 0.3s ease !important;
            font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif !important;
            text-shadow: 0 1px 2px rgba(0, 0, 0, 0.1) !important;
        }

        .simple-nav-item:hover {
            color: #ffffff !important;
            background: rgba(255, 255, 255, 0.25) !important;
            transform: translateY(-1px) !important;
            box-shadow: 0 2px 4px rgba(0, 0, 0, 0.1) !important;
        }

        /* Mobile adjustments */
        @media (max-width: 768px) {
            .simple-nav {
                height: 56px !important;
            }

            .simple-nav-content {
                gap: 16px !important;
                padding: 0 16px !important;
            }

            .simple-nav-item {
                font-size: 12px !important;
                padding: 6px 12px !important;
            }
        }

        @media (max-width: 480px) {
            .simple-nav-content {
                gap: 8px !important;
                padding: 0 12px !important;
            }

            .simple-nav-item {
                font-size: 11px !important;
                padding: 4px 8px !important;
            }
        }
    </style>
    """)

    with ui.row().classes("simple-nav w-full").style("margin: 0; padding: 0;"):
        with ui.row().classes("simple-nav-content"):
            ui.button("Dashboard", on_click=lambda: ui.navigate.to("/")).classes("simple-nav-item")
            ui.button("Results", on_click=lambda: ui.navigate.to("/results")).classes(
                "simple-nav-item"
            )
            ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes(
                "simple-nav-item"
            )
            ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline")).classes(
                "simple-nav-item"
            )
            ui.button(
                "Analytics", on_click=lambda: ui.notify("Analytics coming soon!", color="info")
            ).classes("simple-nav-item")
            ui.button(
                "Settings", on_click=lambda: ui.notify("Settings coming soon!", color="info")
            ).classes("simple-nav-item")
