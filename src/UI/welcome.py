"""Welcome page for Equity Analysis Dashboard"""

from nicegui import ui

from src.UI.theme import card_container


def welcome_page():
    """Create the welcome landing page"""

    # Hero section
    with ui.column().classes(
        "w-full text-center py-16 bg-gradient-to-br from-blue-600 via-blue-700 to-purple-800 text-white"
    ):
        ui.label("Equity Analysis Dashboard").classes("text-5xl font-bold mb-4")
        ui.label("Professional Stock Screening Platform").classes(
            "text-xl opacity-90 mb-8 max-w-2xl mx-auto"
        )
        ui.label(
            "Discover high-quality stocks using advanced fundamental analysis and technical screening"
        ).classes("text-lg opacity-75 mb-8 max-w-3xl mx-auto leading-relaxed")

        with ui.row().classes("gap-4 justify-center"):
            ui.button(
                "Get Started", on_click=lambda: ui.navigate.to("/dashboard"), icon="rocket_launch"
            ).classes(
                "bg-white text-blue-600 hover:bg-gray-100 px-8 py-3 text-lg font-semibold rounded-lg shadow-lg transition-all transform hover:scale-105"
            )
            ui.button(
                "View Features",
                on_click=lambda: ui.run_javascript(
                    'document.getElementById("features").scrollIntoView({behavior: "smooth"})'
                ),
                icon="star",
            ).classes(
                "bg-transparent border-2 border-white text-white hover:bg-white hover:text-blue-600 px-8 py-3 text-lg font-semibold rounded-lg transition-all"
            )

    # Features section
    with ui.column().classes("w-full max-w-6xl mx-auto p-8").props("id=features"):
        ui.label("Key Features").classes("text-3xl font-bold text-center mb-12 text-gray-800")

        with ui.grid(columns=3).classes("gap-8"):
            # Feature 1: Piotroski F-Score
            with ui.card().classes(
                "p-6 text-center shadow-lg hover:shadow-xl transition-shadow border-t-4 border-blue-500"
            ):
                ui.icon("analytics", size="3rem").classes("text-blue-500 mb-4")
                ui.label("Piotroski F-Score Analysis").classes(
                    "text-xl font-semibold mb-3 text-gray-800"
                )
                ui.label(
                    "Evaluate financial health using the proven Piotroski F-Score methodology. Screen for fundamentally strong companies with consistent profitability and financial stability."
                ).classes("text-gray-600 leading-relaxed")

            # Feature 2: Technical Analysis
            with ui.card().classes(
                "p-6 text-center shadow-lg hover:shadow-xl transition-shadow border-t-4 border-green-500"
            ):
                ui.icon("trending_up", size="3rem").classes("text-green-500 mb-4")
                ui.label("Technical Screening").classes("text-xl font-semibold mb-3 text-gray-800")
                ui.label(
                    "Advanced breakout detection with pullback confirmation. Identify stocks showing technical strength with proper volume confirmation and trend analysis."
                ).classes("text-gray-600 leading-relaxed")

            # Feature 3: Automated Pipeline
            with ui.card().classes(
                "p-6 text-center shadow-lg hover:shadow-xl transition-shadow border-t-4 border-purple-500"
            ):
                ui.icon("auto_mode", size="3rem").classes("text-purple-500 mb-4")
                ui.label("Automated Pipeline").classes("text-xl font-semibold mb-3 text-gray-800")
                ui.label(
                    "Streamlined Luigi-based workflow for consistent and repeatable analysis. Process hundreds of stocks efficiently with parallel processing capabilities."
                ).classes("text-gray-600 leading-relaxed")

    # How it works section
    with ui.column().classes("w-full bg-gray-50 py-16"):
        with ui.column().classes("w-full max-w-6xl mx-auto p-8"):
            ui.label("How It Works").classes("text-3xl font-bold text-center mb-12 text-gray-800")

            with ui.row().classes("justify-center items-start gap-8"):
                # Step 1
                with ui.card().classes("p-6 max-w-sm text-center shadow-md"):
                    with ui.row().classes("justify-center mb-4"):
                        ui.badge("1", color="blue").classes("text-lg p-3")
                    ui.label("Upload Symbols").classes("text-lg font-semibold mb-3 text-gray-800")
                    ui.label(
                        "Upload a CSV file containing stock symbols you want to analyze"
                    ).classes("text-gray-600")

                ui.icon("arrow_forward", size="2rem").classes("text-gray-400 mt-8 hidden lg:block")

                # Step 2
                with ui.card().classes("p-6 max-w-sm text-center shadow-md"):
                    with ui.row().classes("justify-center mb-4"):
                        ui.badge("2", color="green").classes("text-lg p-3")
                    ui.label("Run Analysis").classes("text-lg font-semibold mb-3 text-gray-800")
                    ui.label(
                        "Execute the automated pipeline to gather data and perform comprehensive analysis"
                    ).classes("text-gray-600")

                ui.icon("arrow_forward", size="2rem").classes("text-gray-400 mt-8 hidden lg:block")

                # Step 3
                with ui.card().classes("p-6 max-w-sm text-center shadow-md"):
                    with ui.row().classes("justify-center mb-4"):
                        ui.badge("3", color="purple").classes("text-lg p-3")
                    ui.label("View Results").classes("text-lg font-semibold mb-3 text-gray-800")
                    ui.label(
                        "Review screening results with detailed metrics and export filtered stock lists"
                    ).classes("text-gray-600")

    # About section
    with ui.column().classes("w-full max-w-4xl mx-auto p-8"):
        ui.label("About This Platform").classes("text-3xl font-bold text-center mb-8 text-gray-800")

        with card_container():
            ui.label("Advanced Stock Screening Made Simple").classes(
                "text-xl font-semibold mb-4 text-gray-800"
            )

            ui.markdown("""
This comprehensive equity analysis platform combines fundamental and technical analysis to help identify high-quality investment opportunities. Built with modern Python technologies and designed for both individual investors and financial professionals.

**Key Methodologies:**

- **Piotroski F-Score**: A 9-point scale that assesses financial strength based on profitability, leverage/liquidity, and operating efficiency metrics
- **Technical Breakout Analysis**: Identifies stocks breaking out from pullbacks in established uptrends with volume confirmation
- **Swing High/Low Analysis**: Maps key resistance and support levels for better entry and exit timing

**Technology Stack:**

- **Backend**: Luigi pipeline framework for robust, scalable data processing
- **Frontend**: NiceGUI for modern, responsive web interface
- **Data Source**: Yahoo Finance integration for real-time market data
- **Analysis**: Pandas and custom algorithms for comprehensive financial analysis
            """).classes("text-gray-600 leading-relaxed")

    # Call to action
    with ui.column().classes("w-full text-center py-12 bg-blue-600 text-white"):
        ui.label("Ready to Start Your Analysis?").classes("text-2xl font-bold mb-4")
        ui.label("Join professionals who trust our platform for equity screening").classes(
            "text-lg opacity-90 mb-6"
        )

        ui.button(
            "Launch Dashboard", on_click=lambda: ui.navigate.to("/dashboard"), icon="dashboard"
        ).classes(
            "bg-white text-blue-600 hover:bg-gray-100 px-8 py-3 text-lg font-semibold rounded-lg shadow-lg transition-all transform hover:scale-105"
        )
