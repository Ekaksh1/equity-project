# Equity Analysis Pipeline

A comprehensive equity screening and analysis system that combines fundamental analysis (Piotroski F-Score) with technical pattern recognition to identify high-quality investment opportunities in the Indian stock market.

## Features

🔍 **Multi-Step Analysis Pipeline**
- Automated data collection from Yahoo Finance
- Fundamental analysis using custom Piotroski F-Score implementation
- Technical breakout pattern detection
- Swing high/low identification for entry/exit points

📊 **Advanced Financial Metrics**
- Custom weighted Piotroski F-Score (Profitability: 50%, Leverage: 30%, Efficiency: 20%)
- Market capitalization filtering for large-cap focus
- Indian financial year awareness (April-March cycle)
- Volume-confirmed breakout detection

⚡ **High Performance**
- Concurrent processing using multiprocessing
- Incremental updates to avoid reprocessing
- Progress tracking for long-running operations
- Efficient pandas operations for large datasets

🛠️ **Professional Development Setup**
- Modern Python 3.13+ with type hints
- Comprehensive code quality tools (Black, Ruff, Pylint)
- Pre-commit hooks for consistent code standards
- Fast dependency management with `uv`

## 🚀 Unified Entry Point

**This project now uses a single entry point for all functionality:**

```bash
python run.py
```

## Quick Start

### Prerequisites

- Python 3.13 or higher
- Windows/macOS/Linux
- Internet connection for market data

### Installation

1. **Clone and setup the environment:**
```bash
# Install dependencies using uv (recommended)
uv sync

# Or using pip with the project file
pip install -e .

# Install pre-commit hooks (if using dev dependencies)
pre-commit install
```

2. **Prepare your data:**
   - Place your CSV file with stock symbols in the project directory
   - Ensure the CSV has a 'SYMBOL' column with stock symbols
   - Example: `RELIANCE`, `TCS`, `INFY` (without .NS suffix)

### Basic Usage

**🖥️ Launch GUI Dashboard (Default):**
```bash
python run.py
# or explicitly
python run.py --mode gui
```

**⚙️ Run Complete Analysis Pipeline:**
```bash
python run.py --mode cli
```

This will execute all steps:
1. **Step 0**: Download market data (market cap, sector, industry)
2. **Step 1**: Calculate Piotroski F-Scores
3. **Step 2**: Identify breakout patterns
4. **Step 3**: Detect swing levels

**🎯 Run Individual Steps:**
```bash
# Data collection
python run.py --mode cli --step 0 --csv-file "path/to/your/symbols.csv"

# Calculate F1 scores only
python run.py --mode cli --step 1

# Breakout analysis only
python run.py --mode cli --step 2

# Swing analysis only
python run.py --mode cli --step 3
```

**📋 Get Help:**
```bash
python run.py --help
```

## Project Structure

```
equity-project/
├── run.py                 # 🎯 UNIFIED ENTRY POINT
├── main.py                # Luigi pipeline components (library)
├── app.py                 # GUI application class (library)
├── main_ui.py             # Legacy UI entry point (deprecated)
├── global_constants.py    # Configuration and constants
├── logging_config.py      # Centralized logging setup
├── UI/                    # Frontend components
│   ├── homepage.py        # Main dashboard
│   ├── navigation.py      # Navigation utilities
│   ├── theme.py           # UI theming
│   ├── tickers_ui.py      # Symbol upload interface
│   └── welcome.py         # Welcome page
├── yfinance_data/         # Data layer
│   ├── equities.py       # Stock data models (Pydantic)
│   └── fundamentals.py   # F-Score calculations
├── data/                  # Output directory
│   └── process_data.xlsx  # Main results file
├── logs/                  # Application logs
├── temp/                  # Temporary files
├── test.ipynb            # Analysis notebook
├── README.md             # This documentation
├── pyproject.toml        # Dependencies and metadata
├── .pre-commit-config.yaml # Code quality automation
├── .pylintrc             # Custom linting rules
└── WARP.md              # AI assistant guidance
```

## Understanding the Analysis

### Piotroski F-Score Implementation

Our custom F-Score uses weighted components:

**Profitability (50% weight):**
- Return on Assets (ROA) > 0
- Operating Cash Flow > 0
- Change in ROA (current vs previous year)
- Accruals quality

**Leverage (30% weight):**
- Decrease in long-term debt ratio
- Increase in current ratio
- No new equity issued

**Efficiency (20% weight):**
- Increase in gross margin
- Increase in asset turnover

**Score Range:** 0-100 (higher is better)
**Default Threshold:** 30+ for further analysis

### Breakout Detection Algorithm

1. **Trend Confirmation:** SMA20 > SMA50 (uptrend)
2. **Pullback Pattern:** 2+ closes below EMA20 in last 4 candles
3. **Breakout Signal:** Current close > recent high (10 periods)
4. **Volume Confirmation:** Current volume > 20-period average

### Output Files

- **`data/processed_data.xlsx`** - Main sheet with all stocks and metrics
- **`Swings_5` sheet** - Swing high/low levels for technical analysis
- **Backup files** - Automatic backups created before F-Score calculations

## Configuration

### Key Parameters (in `global_constants.py`):

```python
F1_THRESHOLD = 30                    # Minimum F-Score for breakout analysis
market_cap_threshold = 50e9          # 50B+ market cap filter
LATEST_FINANCIAL_YEAR = 2024         # Indian financial year
```

## 🔄 Migration from Legacy Entry Points

**If you previously used:**

- **`python main.py`** → Use `python run.py --mode cli`
- **`python app.py`** → Use `python run.py --mode gui`
- **`python main_ui.py`** → Use `python run.py --mode gui`

The legacy entry points will show deprecation warnings but continue to work.

## Customizing Analysis:

**All customization is now done through the unified entry point:**
```bash
# Change breakout parameters (via CLI mode)
python run.py --mode cli --step 2  # Uses default parameters

# For advanced customization, you can still use Luigi directly:
luigi --module main Step2 --lower-rolling-window 20 --upper-rolling-window 50 --breakout-type "Custom Breakout" --local-scheduler
```

**Modify swing detection window:**
```bash
luigi --module main Step3 --window 7 --local-scheduler
```

## Code Quality

**Run all quality checks:**
```bash
pre-commit run --all-files
```

**Individual tools:**
```bash
black .                    # Code formatting
ruff check . --fix         # Linting with auto-fixes
isort . --profile black    # Import sorting
pylint . --rcfile=.pylintrc # Comprehensive analysis
```

## Development

### Adding New Analysis Steps

1. Create a new Luigi Task class in `main.py`:
```python
class Step4(luigi.Task):
    def requires(self):
        return Step3()

    def run(self):
        # Your analysis logic here
        pass

    def complete(self):
        # Define completion criteria
        return True
```

2. Update the main execution to include your step

### Extending Financial Metrics

Add new calculations to `yfinance_data/fundamentals.py`:
```python
def _custom_metric(self) -> float:
    # Implement your financial metric
    return score
```

## Monitoring and Logs

**View recent logs:**
```bash
# PowerShell
Get-Content luigi.log -Tail 50

# Unix/WSL
tail -f luigi.log
```

**Log rotation:** Automatically rotates daily, keeps 7 days of history

## Troubleshooting

**Common Issues:**

1. **Permission errors with Excel files:**
   - Close Excel if the output file is open
   - Check file permissions in the `data/` directory

2. **API rate limiting:**
   - Reduce `max_workers` in `main.py`
   - Add delays between requests if needed

3. **Missing financial data:**
   - Some stocks may not have complete fundamental data
   - Check the logs for specific symbol errors

4. **Memory issues with large datasets:**
   - Process in smaller batches
   - Increase system memory or reduce concurrent workers

## Performance Tips

- **Incremental runs:** The system skips already processed symbols
- **Parallel processing:** Adjust `max_workers` based on your system (default: CPU cores - 1)
- **Data persistence:** Results are saved incrementally to prevent data loss
- **Memory optimization:** Large datasets are processed in chunks

## Contributing

1. Follow the existing code style (enforced by pre-commit hooks)
2. Add type hints for all new functions
3. Update tests when adding new financial calculations
4. Document any new configuration parameters

## License

This project is for educational and research purposes. Please ensure compliance with data provider terms of service when using financial data.

---

**Need help?** Check the `WARP.md` file for detailed development guidance or review the Jupyter notebook (`test.ipynb`) for analysis examples.
