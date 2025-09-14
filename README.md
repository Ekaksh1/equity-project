# Equity Analysis System

A comprehensive equity screening and analysis system that combines fundamental analysis (Piotroski F-Score) with technical pattern recognition to identify high-quality investment opportunities in the Indian stock market.

## 🚀 Quick Start

**Launch the application:**
```bash
python run.py          # GUI mode (default)
python run.py --mode cli  # CLI mode
```

For detailed setup and usage instructions, see the [documentation](docs/).

## 📁 Project Structure

```
equity-project/
├── 📱 run.py                    # Main application entry point
├── 🖥️  app.py                    # GUI application class
├── 🎯 main_ui.py                 # Legacy UI entry point (deprecated)
├── 🗂️  src/                      # Source code
│   ├── 🔧 core/                  # Core configuration and utilities
│   │   ├── global_constants.py  # Configuration constants
│   │   └── logging_config.py    # Logging setup
│   ├── 📊 analysis/              # Data processing and analysis
│   │   ├── main.py              # Luigi pipeline orchestration
│   │   ├── luigi_tasks.py       # Pipeline task definitions
│   │   └── pipeline_runner.py   # Pipeline execution utilities
│   ├── 💾 yfinance_data/         # Financial data models
│   │   ├── equities.py         # Stock ticker data models
│   │   └── fundamentals.py     # F-Score calculations
│   └── 🎨 UI/                   # User interface components
│       ├── homepage.py         # Main dashboard
│       ├── navigation.py       # Navigation utilities
│       ├── theme.py            # UI theming
│       ├── tickers_ui.py       # Symbol upload interface
│       └── welcome.py          # Welcome page
├── 📂 data/                     # Analysis output and results
├── 📄 logs/                     # Application logs
├── 🔄 temp/                     # Temporary processing files
├── 📚 docs/                     # Documentation
│   ├── README.md               # Detailed project documentation
│   ├── SETUP.md                # Setup instructions
│   ├── QUICKSTART.md           # Quick start guide
│   ├── UPDATE_SUMMARY.md       # Version history
│   └── WARP.md                 # AI development guide
├── 🧪 tests/                    # Unit tests and test utilities
│   └── test_navigation.py      # Navigation tests
├── 🔨 scripts/                  # Utility scripts
│   └── run.bat                 # Windows batch runner
├── ⚙️  pyproject.toml           # Python project configuration
├── 📦 uv.lock                   # Dependency lock file
├── 🔧 .gitignore                # Git ignore rules
├── 🔍 .pylintrc                 # Pylint configuration
├── 🎣 .pre-commit-config.yaml   # Pre-commit hooks
└── 🐍 .python-version           # Python version specification
```

## 🌟 Features

- **🔍 Multi-Step Analysis Pipeline**: Automated data collection, F-Score calculation, technical analysis
- **📊 Advanced Financial Metrics**: Custom weighted Piotroski F-Score implementation
- **⚡ High Performance**: Concurrent processing with multiprocessing
- **🛠️ Professional Development**: Modern Python with comprehensive tooling
- **🖥️ Dual Interface**: Both GUI and CLI modes available

## 🚀 Core Components

### Entry Points
- **`run.py`**: Unified application entry point (recommended)
- **`app.py`**: GUI application class (can be run directly)
- **`main_ui.py`**: Legacy entry point (deprecated)

### Source Code (`src/`)
- **`core/`**: Configuration, constants, logging setup
- **`analysis/`**: Luigi pipelines, financial analysis algorithms
- **`yfinance_data/`**: Pydantic models for financial data
- **`UI/`**: NiceGUI frontend components

### Support Directories
- **`data/`**: Output files and processed results
- **`logs/`**: Application and pipeline logs
- **`temp/`**: Temporary processing files
- **`docs/`**: Comprehensive documentation
- **`tests/`**: Unit tests and test utilities
- **`scripts/`**: Helper scripts and utilities

## 🔧 Configuration

Key configuration is located in `src/core/global_constants.py`:
- F-Score thresholds
- Market cap filters
- File paths and directories
- Analysis parameters

## 📖 Documentation

- **[Complete Documentation](docs/README.md)**: Comprehensive guide
- **[Setup Instructions](docs/SETUP.md)**: Installation and configuration
- **[Quick Start Guide](docs/QUICKSTART.md)**: Get running in minutes
- **[Development Guide](docs/WARP.md)**: AI-assisted development

## 🤝 Contributing

1. Follow the existing project structure
2. Use the pre-commit hooks for code quality
3. Add tests for new functionality
4. Update documentation as needed

## 📄 License

This project is for educational and research purposes. Please ensure compliance with data provider terms of service.

---

**Need help?** Check the [documentation](docs/) or review the development guide in [WARP.md](docs/WARP.md).
