from datetime import datetime
from pathlib import Path

import pandas as pd
from nicegui import ui
from nicegui.events import UploadEventArguments

from src.config import (
    F1_THRESHOLD,
    F_SCORE_STATUS_COLUMN,
    FILE_DIR,
    LOG_FILE_PATH,
    PROCESS_DATA_FILE_PATH,
    get_current_csv_file,
    set_uploaded_file_path,
)
from src.pipeline import run_full_pipeline, run_step
from src.utils import (
    ensure_directory,
    normalize_stock_symbol,
    safe_read_csv,
    safe_read_excel,
    safe_write_csv,
    sanitize_filename,
    validate_csv_structure,
    validate_stock_symbol,
)


# ==================== DESIGN SYSTEM ====================

def setup_global_styles():
    """Set up modern design system with CSS variables and global styles"""
    ui.add_head_html("""
    <style>
        @import url('https://fonts.googleapis.com/css2?family=Inter:wght@300;400;500;600;700;800&display=swap');

        :root {
            --primary: #6366f1;
            --primary-dark: #4f46e5;
            --primary-light: #818cf8;
            --secondary: #0ea5e9;
            --accent: #f59e0b;
            --success: #10b981;
            --warning: #f59e0b;
            --danger: #ef4444;
            --background: #f8fafc;
            --surface: #ffffff;
            --surface-elevated: #ffffff;
            --text-primary: #0f172a;
            --text-secondary: #475569;
            --text-muted: #94a3b8;
            --border: #e2e8f0;
            --border-light: #f1f5f9;
            --shadow-sm: 0 1px 2px 0 rgba(0, 0, 0, 0.05);
            --shadow-md: 0 4px 6px -1px rgba(0, 0, 0, 0.1), 0 2px 4px -1px rgba(0, 0, 0, 0.06);
            --shadow-lg: 0 10px 15px -3px rgba(0, 0, 0, 0.1), 0 4px 6px -2px rgba(0, 0, 0, 0.05);
            --shadow-xl: 0 20px 25px -5px rgba(0, 0, 0, 0.1), 0 10px 10px -5px rgba(0, 0, 0, 0.04);
            --radius-sm: 0.375rem;
            --radius-md: 0.5rem;
            --radius-lg: 0.75rem;
            --radius-xl: 1rem;
            --radius-2xl: 1.5rem;
        }

        * {
            font-family: 'Inter', -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
        }

        body {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            min-height: 100vh;
            margin: 0;
            padding: 0;
        }

        .glass-card {
            background: rgba(255, 255, 255, 0.95);
            backdrop-filter: blur(20px);
            border: 1px solid rgba(255, 255, 255, 0.2);
            box-shadow: 0 8px 32px rgba(0, 0, 0, 0.1);
        }

        .gradient-text {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .modern-button {
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            border: none;
            border-radius: var(--radius-lg);
            color: white;
            font-weight: 600;
            padding: 0.75rem 1.5rem;
            transition: all 0.3s ease;
            box-shadow: 0 4px 15px rgba(102, 126, 234, 0.4);
        }

        .modern-button:hover {
            transform: translateY(-2px);
            box-shadow: 0 6px 20px rgba(102, 126, 234, 0.6);
        }

        .modern-button:active {
            transform: translateY(0);
        }

        .stat-card {
            background: white;
            border-radius: var(--radius-xl);
            padding: 1.5rem;
            box-shadow: var(--shadow-lg);
            transition: all 0.3s ease;
            border: 1px solid var(--border-light);
        }

        .stat-card:hover {
            transform: translateY(-4px);
            box-shadow: var(--shadow-xl);
        }

        .icon-button {
            width: 48px;
            height: 48px;
            border-radius: 50%;
            display: flex;
            align-items: center;
            justify-content: center;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            color: white;
            transition: all 0.3s ease;
        }

        .icon-button:hover {
            transform: scale(1.1);
        }

        .nav-link {
            color: var(--text-secondary);
            font-weight: 500;
            padding: 0.5rem 1rem;
            border-radius: var(--radius-md);
            transition: all 0.2s ease;
        }

        .nav-link:hover {
            color: var(--primary);
            background: rgba(99, 102, 241, 0.1);
        }

        .nav-link.active {
            color: var(--primary);
            background: rgba(99, 102, 241, 0.1);
        }

        .data-table {
            border-radius: var(--radius-lg);
            overflow: hidden;
            box-shadow: var(--shadow-md);
        }

        .input-field {
            border: 2px solid var(--border);
            border-radius: var(--radius-md);
            padding: 0.75rem 1rem;
            transition: all 0.2s ease;
            background: white;
        }

        .input-field:focus {
            border-color: var(--primary);
            outline: none;
            box-shadow: 0 0 0 3px rgba(99, 102, 241, 0.1);
        }

        .loading-spinner {
            border: 3px solid var(--border-light);
            border-top: 3px solid var(--primary);
            border-radius: 50%;
            width: 40px;
            height: 40px;
            animation: spin 1s linear infinite;
        }

        @keyframes spin {
            0% { transform: rotate(0deg); }
            100% { transform: rotate(360deg); }
        }

        .fade-in {
            animation: fadeIn 0.5s ease-in;
        }

        @keyframes fadeIn {
            from { opacity: 0; transform: translateY(10px); }
            to { opacity: 1; transform: translateY(0); }
        }
    </style>
    """)


# ==================== COMPONENTS ====================

def modern_navbar():
    """Create a modern, glassmorphism navigation bar"""
    ui.add_head_html("""
    <style>
        .modern-navbar {
            background: rgba(255, 255, 255, 0.9);
            backdrop-filter: blur(20px);
            border-bottom: 1px solid rgba(255, 255, 255, 0.2);
            box-shadow: 0 4px 20px rgba(0, 0, 0, 0.08);
            position: fixed;
            top: 0;
            left: 0;
            right: 0;
            z-index: 1000;
            height: 72px;
        }

        .navbar-content {
            max-width: 1400px;
            margin: 0 auto;
            padding: 0 2rem;
            height: 100%;
            display: flex;
            align-items: center;
            justify-content: space-between;
        }

        .navbar-brand {
            font-size: 1.5rem;
            font-weight: 700;
            background: linear-gradient(135deg, #667eea 0%, #764ba2 100%);
            -webkit-background-clip: text;
            -webkit-text-fill-color: transparent;
            background-clip: text;
        }

        .navbar-links {
            display: flex;
            gap: 0.5rem;
        }

        .main-content {
            padding-top: 88px;
            min-height: 100vh;
        }
    </style>
    """)

    with ui.row().classes("modern-navbar w-full"):
        with ui.row().classes("navbar-content w-full"):
            ui.label("EquityFlow").classes("navbar-brand")
            with ui.row().classes("navbar-links"):
                ui.button("Dashboard", on_click=lambda: ui.navigate.to("/dashboard")).classes("nav-link")
                ui.button("Results", on_click=lambda: ui.navigate.to("/results")).classes("nav-link")
                ui.button("Symbols", on_click=lambda: ui.navigate.to("/symbols")).classes("nav-link")
                ui.button("Pipeline", on_click=lambda: ui.navigate.to("/pipeline")).classes("nav-link")


def hero_section(title: str, subtitle: str, cta_text: str = "Get Started", cta_action=None):
    """Create a modern hero section"""
    with ui.column().classes("w-full text-center py-20 px-6"):
        ui.label(title).classes("text-5xl md:text-6xl font-bold text-white mb-6 fade-in")
        ui.label(subtitle).classes("text-xl md:text-2xl text-white/80 mb-10 max-w-3xl mx-auto fade-in")
        if cta_action:
            ui.button(cta_text, on_click=cta_action).classes("modern-button text-lg px-8 py-4 fade-in")


def metric_card_modern(title: str, value: str, subtitle: str = None, icon: str = None, color: str = "primary"):
    """Create a modern metric card with icon"""
    colors = {
        "primary": "#6366f1",
        "success": "#10b981",
        "warning": "#f59e0b",
        "danger": "#ef4444",
        "info": "#0ea5e9"
    }
    card_color = colors.get(color, colors["primary"])

    with ui.card().classes("stat-card w-full"):
        with ui.row().classes("items-center justify-between mb-4"):
            with ui.column():
                ui.label(title).classes("text-sm font-medium text-gray-500 uppercase tracking-wide")
                ui.label(value).classes("text-3xl font-bold text-gray-900")
            if icon:
                with ui.card().classes(f"icon-button").style(f"background: {card_color}"):
                    ui.icon(icon, size="lg").classes("text-white")
        if subtitle:
            ui.label(subtitle).classes("text-sm text-gray-500")


def feature_card(title: str, description: str, icon: str, action=None):
    """Create a modern feature card"""
    with ui.card().classes("stat-card w-full cursor-pointer").on("click", action if action else lambda: None):
        with ui.column().classes("items-center text-center p-6"):
            with ui.card().classes("icon-button mb-4"):
                ui.icon(icon, size="lg").classes("text-white")
            ui.label(title).classes("text-lg font-semibold text-gray-900 mb-2")
            ui.label(description).classes("text-sm text-gray-500")


def modern_table(df: pd.DataFrame):
    """Create a modern data table"""
    with ui.card().classes("data-table w-full overflow-hidden"):
        df = df.astype(object).where(df.notna(), "N/A")
        ui.table.from_pandas(df).classes("w-full").props("flat bordered")


# ==================== PAGES ====================

def welcome_page():
    """Modern welcome page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full"):
            hero_section(
                "Professional Equity Analysis",
                "Advanced stock screening powered by Piotroski F-Score and technical pattern recognition",
                "Start Analysis",
                lambda: ui.navigate.to("/dashboard")
            )

            with ui.column().classes("w-full max-w-6xl mx-auto px-6 py-16"):
                ui.label("Key Features").classes("text-3xl font-bold text-white text-center mb-12")

                with ui.grid(columns=3).classes("gap-6 w-full"):
                    feature_card(
                        "Smart Screening",
                        "AI-powered stock analysis with advanced financial metrics",
                        "auto_awesome",
                        lambda: ui.navigate.to("/dashboard")
                    )
                    feature_card(
                        "Real-time Data",
                        "Live market data with instant analysis and updates",
                        "speed",
                        lambda: ui.navigate.to("/results")
                    )
                    feature_card(
                        "Professional Reports",
                        "Detailed analysis with exportable results",
                        "assessment",
                        lambda: ui.navigate.to("/pipeline")
                    )

            with ui.column().classes("w-full bg-white/10 backdrop-blur-lg py-16 mt-12"):
                with ui.column().classes("w-full max-w-4xl mx-auto px-6 text-center"):
                    ui.label("Ready to transform your investment strategy?").classes("text-2xl font-semibold text-white mb-6")
                    ui.button("Start Your Analysis", on_click=lambda: ui.navigate.to("/dashboard")).classes("modern-button text-lg px-8 py-4")


def home():
    """Modern dashboard"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header section
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Dashboard").classes("text-3xl font-bold text-white")
                        ui.label("Welcome back! Here's your portfolio overview").classes("text-white/70")

                    with ui.row().classes("gap-3"):
                        ui.button("Upload CSV", on_click=lambda: ui.navigate.to("/symbols"), icon="upload_file").classes("modern-button")
                        ui.button("Run Analysis", on_click=run_analysis, icon="play_arrow").classes("modern-button")

                # Metrics grid
                if PROCESS_DATA_FILE_PATH.exists():
                    try:
                        df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                        with ui.grid(columns=4).classes("gap-6 w-full mb-8"):
                            metric_card_modern("Total Stocks", str(len(df)), "In portfolio", "inventory_2", "primary")
                            if "Piotroski F1 Score" in df.columns:
                                df["Piotroski F1 Score"] = pd.to_numeric(df["Piotroski F1 Score"], errors="coerce")
                                high = len(df[df["Piotroski F1 Score"] >= F1_THRESHOLD])
                                metric_card_modern("High Quality", str(high), f"F-Score ≥ {F1_THRESHOLD}", "star", "success")
                            if "sector" in df.columns:
                                metric_card_modern("Sectors", str(df["sector"].nunique()), "Diversification", "business", "info")
                            if "market_capitalization" in df.columns:
                                df["market_capitalization"] = pd.to_numeric(df["market_capitalization"], errors="coerce")
                                total = df["market_capitalization"].sum() / 1e12
                                metric_card_modern("Total Cap", f"₹{total:.1f}T", "Combined value", "account_balance", "warning")
                    except Exception:
                        pass

                # Quick actions
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Quick Actions").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.grid(columns=3).classes("gap-4 w-full"):
                        feature_card("View Results", "See detailed analysis results", "table_chart", lambda: ui.navigate.to("/results"))
                        feature_card("Manage Symbols", "Upload and manage stock symbols", "manage_accounts", lambda: ui.navigate.to("/symbols"))
                        feature_card("Pipeline Control", "Manage analysis pipeline", "settings", lambda: ui.navigate.to("/pipeline"))

                # Recent data preview
                if PROCESS_DATA_FILE_PATH.exists():
                    with ui.card().classes("glass-card rounded-2xl p-8"):
                        with ui.row().classes("items-center justify-between mb-6"):
                            ui.label("Recent Analysis").classes("text-xl font-semibold text-gray-900")
                            ui.button("View All", on_click=lambda: ui.navigate.to("/results")).classes("nav-link")

                        try:
                            df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                            if "Piotroski F1 Score" in df.columns:
                                top = df.dropna(subset=["Piotroski F1 Score"]).nlargest(5, "Piotroski F1 Score")[["symbol", "name", "Piotroski F1 Score", "sector"]]
                                for _, stock in top.iterrows():
                                    with ui.row().classes("items-center justify-between p-4 border-b border-gray-100 last:border-b-0 hover:bg-gray-50"):
                                        with ui.row().classes("items-center gap-4"):
                                            with ui.card().classes("w-10 h-10 rounded-full flex items-center justify-center").style("background: linear-gradient(135deg, #667eea 0%, #764ba2 100%)"):
                                                ui.label(stock["symbol"][:2]).classes("text-white font-bold text-sm")
                                            with ui.column():
                                                ui.label(stock["symbol"]).classes("font-semibold text-gray-900")
                                                if pd.notna(stock.get("name")):
                                                    ui.label(str(stock["name"])[:30]).classes("text-sm text-gray-500")
                                        score = stock["Piotroski F1 Score"]
                                        color = "text-green-600" if score >= F1_THRESHOLD else "text-yellow-600"
                                        ui.label(f"{score:.1f}").classes(f"text-lg font-bold {color}")
                        except Exception:
                            ui.label("No data available").classes("text-gray-500")
                else:
                    with ui.card().classes("glass-card rounded-2xl p-12 text-center"):
                        ui.icon("cloud_upload", size="4rem").classes("text-gray-300 mb-4")
                        ui.label("No Analysis Data").classes("text-xl font-semibold text-gray-600 mb-2")
                        ui.label("Upload your stock symbols to get started").classes("text-gray-500 mb-6")
                        ui.button("Upload Symbols", on_click=lambda: ui.navigate.to("/symbols"), icon="upload").classes("modern-button")


def results_page():
    """Modern results page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Analysis Results").classes("text-3xl font-bold text-white")
                        ui.button("← Back to Dashboard", on_click=lambda: ui.navigate.to("/dashboard")).classes("nav-link mt-2")

                if not PROCESS_DATA_FILE_PATH.exists():
                    with ui.card().classes("glass-card rounded-2xl p-12 text-center"):
                        ui.icon("table_chart", size="4rem").classes("text-gray-300 mb-4")
                        ui.label("No Results Available").classes("text-xl font-semibold text-gray-600 mb-2")
                        ui.label("Run the analysis pipeline to generate results").classes("text-gray-500 mb-6")
                        ui.button("Start Analysis", on_click=lambda: ui.navigate.to("/dashboard"), icon="play_arrow").classes("modern-button")
                    return

                try:
                    df = safe_read_excel(PROCESS_DATA_FILE_PATH)

                    # Summary metrics
                    with ui.grid(columns=4).classes("gap-6 w-full mb-8"):
                        metric_card_modern("Total Stocks", str(len(df)), "In portfolio", "inventory_2", "primary")
                        if "Piotroski F1 Score" in df.columns:
                            high = len(df[df["Piotroski F1 Score"] >= F1_THRESHOLD])
                            metric_card_modern("High Quality", str(high), f"F-Score ≥ {F1_THRESHOLD}", "star", "success")
                        if "sector" in df.columns:
                            metric_card_modern("Sectors", str(df["sector"].nunique()), "Diversification", "business", "info")
                        if "market_capitalization" in df.columns:
                            total = df["market_capitalization"].sum() / 1e12
                            metric_card_modern("Total Cap", f"₹{total:.1f}T", "Combined value", "account_balance", "warning")

                    # Data table
                    with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                        with ui.row().classes("items-center justify-between mb-6"):
                            ui.label("Stock Data").classes("text-xl font-semibold text-gray-900")
                            with ui.row().classes("gap-3"):
                                ui.button("Download CSV", on_click=lambda: _download_csv(df), icon="download").classes("modern-button")
                                ui.button("Download Excel", on_click=lambda: _download_excel(df), icon="download").classes("modern-button")

                        cols = [c for c in ["symbol", "name", "sector", "market_capitalization", "Piotroski F1 Score", F_SCORE_STATUS_COLUMN] if c in df.columns]
                        if cols:
                            display = df.reindex(columns=cols).head(50)
                            if "market_capitalization" in display.columns:
                                display = display.copy()
                                display["market_capitalization"] = display["market_capitalization"].apply(lambda x: f"₹{x / 1e9:.1f}B" if pd.notnull(x) and x > 0 else "N/A")
                            modern_table(display)
                            if len(df) > 50:
                                ui.label(f"Showing 50 of {len(df)} stocks").classes("text-sm text-gray-500 mt-4")
                        else:
                            ui.label("No displayable columns").classes("text-gray-500")

                except Exception as e:
                    ui.label(f"Error loading data: {e}").classes("text-red-600")


def pipeline_page():
    """Modern pipeline management page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Pipeline Management").classes("text-3xl font-bold text-white")
                        ui.button("← Back to Dashboard", on_click=lambda: ui.navigate.to("/dashboard")).classes("nav-link mt-2")

                # Pipeline controls
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Pipeline Controls").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4 flex-wrap"):
                        ui.button("Run Full Pipeline", on_click=_run_full, icon="play_arrow").classes("modern-button")
                        for i, label in enumerate(["Step 0: Data", "Step 1: F1 Scores", "Step 2: Breakouts", "Step 3: Swings"]):
                            button_classes = "modern-button" if i == 0 else "nav-link"
                            ui.button(label, on_click=lambda s=i: _run_step(s), icon=f"looks_{i+1}").classes(button_classes)

                # Pipeline status
                with ui.card().classes("glass-card rounded-2xl p-8"):
                    ui.label("Pipeline Status").classes("text-xl font-semibold text-gray-900 mb-6")
                    log_path = LOG_FILE_PATH
                    if log_path.exists():
                        try:
                            with open(log_path, encoding="utf-8") as f:
                                lines = f.readlines()[-20:]
                            with ui.expansion("View Recent Logs", icon="history").classes("w-full"):
                                for line in lines:
                                    ui.label(line.strip()).classes("text-xs font-mono text-gray-600 mb-1 font-mono")
                        except Exception as e:
                            ui.label(f"Error reading log: {e}").classes("text-red-600")
                    else:
                        ui.label("No log file found. Run the pipeline to generate logs.").classes("text-gray-500")


def symbols_page():
    """Modern symbols management page"""
    setup_global_styles()

    with ui.column().classes("w-full min-h-screen"):
        modern_navbar()

        with ui.column().classes("main-content w-full p-6"):
            with ui.column().classes("w-full max-w-7xl mx-auto"):
                # Header
                with ui.row().classes("items-center justify-between mb-8"):
                    with ui.column():
                        ui.label("Symbol Management").classes("text-3xl font-bold text-white")
                        ui.label("Upload and manage your stock symbols").classes("text-white/70")

                # Upload section
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Upload CSV File").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4"):
                        ui.button("Upload CSV", icon="upload_file", on_click=_open_upload_popup).classes("modern-button")
                        ui.button("Create Sample", icon="download", on_click=_create_sample).classes("nav-link")

                    with ui.card().classes("bg-gray-50 rounded-xl p-6 mt-6"):
                        ui.label("CSV Requirements:").classes("font-semibold text-gray-700 mb-3")
                        ui.label("• Must contain a SYMBOL column (case-insensitive)").classes("text-sm text-gray-600")
                        ui.label("• NSE symbols with or without .NS suffix (e.g., RELIANCE or RELIANCE.NS)").classes("text-sm text-gray-600")

                # Current data
                with ui.card().classes("glass-card rounded-2xl p-8 mb-8"):
                    ui.label("Current Stock Data").classes("text-xl font-semibold text-gray-900 mb-6")
                    if PROCESS_DATA_FILE_PATH.exists():
                        try:
                            df = safe_read_excel(PROCESS_DATA_FILE_PATH)
                            with ui.grid(columns=3).classes("gap-6 w-full mb-6"):
                                metric_card_modern("Total Stocks", str(len(df)), "", "inventory_2", "primary")
                                if "sector" in df.columns:
                                    metric_card_modern("Sectors", str(df["sector"].nunique()), "", "business", "info")
                                if "Piotroski F1 Score" in df.columns:
                                    average = df["Piotroski F1 Score"].mean()
                                    metric_card_modern("Avg F-Score", "N/A" if pd.isna(average) else f"{average:.1f}", "", "star", "success")

                            display_cols = [c for c in ["symbol", "name", "sector", "market_capitalization", "Piotroski F1 Score", F_SCORE_STATUS_COLUMN] if c in df.columns]
                            display_df = df[display_cols].head(10) if display_cols else df.head(10)
                            modern_table(display_df)
                            if len(df) > 10:
                                ui.label(f"Showing 10 of {len(df)} stocks").classes("text-sm text-gray-500 mt-4")
                        except Exception as e:
                            ui.label(f"Error reading data: {e}").classes("text-red-600")
                    else:
                        with ui.column().classes("text-center py-12"):
                            ui.icon("table_chart", size="3rem").classes("text-gray-300 mb-4")
                            ui.label("No Data Available").classes("text-xl font-semibold text-gray-600 mb-2")
                            ui.button("Go to Dashboard", on_click=lambda: ui.navigate.to("/dashboard"), icon="dashboard").classes("modern-button mt-4")

                # Actions
                with ui.card().classes("glass-card rounded-2xl p-8"):
                    ui.label("Actions").classes("text-xl font-semibold text-gray-900 mb-6")
                    with ui.row().classes("gap-4"):
                        ui.button("Download Data", on_click=_download_data).classes("nav-link")
                        ui.button("Clear All Data", on_click=_clear_data).classes("nav-link text-red-600")
                        ui.button("Refresh", on_click=lambda: ui.navigate.reload()).classes("nav-link")


# ==================== HELPER FUNCTIONS ====================

def _download_csv(df: pd.DataFrame):
    try:
        content = df.to_csv(index=False)
        ui.download(content.encode("utf-8"), f"equity_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        ui.notify("Downloaded CSV", color="positive")
    except Exception as e:
        ui.notify(f"Download error: {e}", color="negative")


def _download_excel(df: pd.DataFrame):
    try:
        path = Path(f"equity_analysis_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
        df.to_excel(path, index=False)
        with open(path, "rb") as f:
            ui.download(f.read(), path.name)
        path.unlink(missing_ok=True)
        ui.notify("Downloaded Excel", color="positive")
    except Exception as e:
        ui.notify(f"Download error: {e}", color="negative")


def _notify_failures(failures: dict[str, str]):
    if not failures:
        return
    shown = "; ".join(f"{symbol}: {reason}" for symbol, reason in list(failures.items())[:5])
    more = f" and {len(failures) - 5} more" if len(failures) > 5 else ""
    ui.notify(f"Could not fetch {len(failures)} symbols. {shown}{more}", color="warning", timeout=10000)


def _run_full():
    csv = get_current_csv_file()
    if not csv:
        ui.notify("No CSV file found. Upload one first.", color="negative")
        return
    ui.notify(f"Processing: {csv.name}", color="info")
    try:
        result = run_full_pipeline(str(csv))
        ui.notify(f"Pipeline complete! Gathered: {result['step0_gathered']}, F1: {result['step1_f1_scores']}, Breakouts: {result['step2_breakouts']}, Swings: {result['step3_swings']}", color="positive")
        _notify_failures(result["step0_failed"])
    except Exception as e:
        ui.notify(f"Pipeline error: {e}", color="negative")


def _run_step(step: int):
    try:
        failures: dict[str, str] = {}
        result = run_step(step, get_current_csv_file() if step == 0 else None, failures=failures)
        ui.notify(f"Step {step} complete: {result} records processed", color="positive")
        _notify_failures(failures)
    except Exception as e:
        ui.notify(f"Step {step} error: {e}", color="negative")


def _open_upload_popup():
    with ui.dialog() as dialog, ui.card().classes("w-96 rounded-2xl"):
        ui.label("Upload CSV File").classes("text-xl font-bold mb-4")
        ui.upload(label="Choose CSV File", on_upload=lambda e: _handle_popup_upload(e, dialog), auto_upload=True, multiple=False).props('accept=".csv"')
        with ui.expansion("Example CSV Format", icon="info"):
            ui.code("SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO").classes("text-xs bg-gray-100 p-2 rounded")
        ui.button("Cancel", on_click=dialog.close).classes("nav-link")
    dialog.open()


async def _handle_popup_upload(event: UploadEventArguments, dialog):
    try:
        if event.file.size() == 0:
            ui.notify("File is empty", color="negative")
            return
        safe_name = sanitize_filename(event.file.name)
        if not safe_name.lower().endswith(".csv"):
            ui.notify("Only CSV files allowed", color="negative")
            return
        if event.file.size() > 50 * 1024 * 1024:
            ui.notify("File too large (max 50MB)", color="negative")
            return
        ensure_directory(FILE_DIR)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        file_path = FILE_DIR / f"symbols_{timestamp}_{Path(safe_name).stem}.csv"
        file_path.write_bytes(await event.file.read())
        validation = validate_csv_structure(file_path, required_columns=["SYMBOL"], min_rows=1)
        if not validation["is_valid"]:
            ui.notify(f"CSV validation failed: {', '.join(validation['errors'])}", color="negative")
            file_path.unlink(missing_ok=True)
            return
        df = safe_read_csv(file_path)
        df.columns = [str(c).strip().upper() for c in df.columns]
        df["SYMBOL"] = df["SYMBOL"].fillna("").astype(str).map(normalize_stock_symbol)
        df = df[df["SYMBOL"].str.len() > 0]
        valid = [s for s in df["SYMBOL"].tolist() if validate_stock_symbol(s)]
        if not valid:
            ui.notify("No valid symbols found", color="negative")
            file_path.unlink(missing_ok=True)
            return
        df = df[df["SYMBOL"].isin(valid)].drop_duplicates(subset=["SYMBOL"])
        safe_write_csv(df, file_path)
        set_uploaded_file_path(file_path)
        ui.notify(f"Uploaded {len(df)} valid symbols", color="positive")
        dialog.close()
    except Exception as e:
        ui.notify(f"Upload error: {e}", color="negative")


def _create_sample():
    sample = "SYMBOL\nRELIANCE\nTCS\nINFY\nHDFC\nWIPRO\nICICIBANK\nSBIN\nHDFCBANK\nITC\nHINDALCO"
    ui.download(sample.encode("utf-8"), "sample_symbols.csv")
    ui.notify("Sample CSV downloaded!", color="positive")


def _download_data():
    if not PROCESS_DATA_FILE_PATH.exists():
        ui.notify("No data available", color="negative")
        return
    try:
        df = safe_read_excel(PROCESS_DATA_FILE_PATH)
        content = df.to_csv(index=False)
        ui.download(content.encode("utf-8"), f"equity_data_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv")
        ui.notify("Downloaded CSV", color="positive")
    except Exception as e:
        ui.notify(f"Download error: {e}", color="negative")


def _clear_data():
    def do_clear():
        if PROCESS_DATA_FILE_PATH.exists():
            PROCESS_DATA_FILE_PATH.unlink()
        ui.notify("All data cleared", color="positive")
        ui.navigate.reload()
    with ui.dialog() as dialog, ui.card().classes("w-96 rounded-2xl"):
        ui.label("Confirm Deletion").classes("text-xl font-bold mb-4 text-red-600")
        ui.label("Are you sure you want to clear all data? This cannot be undone.").classes("mb-4")
        with ui.row().classes("gap-3 justify-end w-full"):
            ui.button("Cancel", on_click=dialog.close).classes("nav-link")
            ui.button("Delete All", on_click=lambda: (do_clear(), dialog.close())).classes("modern-button bg-red-600")
    dialog.open()


def run_analysis():
    csv = get_current_csv_file()
    if not csv:
        ui.notify("No CSV file found. Upload one first.", color="warning")
        return
    ui.notify("Starting analysis pipeline...", color="info")
    try:
        result = run_full_pipeline(str(csv))
        ui.notify(f"Pipeline complete! Gathered: {result['step0_gathered']}, F1: {result['step1_f1_scores']}, Breakouts: {result['step2_breakouts']}, Swings: {result['step3_swings']}", color="positive")
        _notify_failures(result["step0_failed"])
    except Exception as e:
        ui.notify(f"Pipeline error: {e}", color="negative")
