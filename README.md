# Equity Analysis System

An equity screening and analysis application combining fundamental analysis (weighted Piotroski F-Score) with technical breakout and swing pattern detection using Yahoo Finance data.

## Quick Start

### Prerequisites
- Python 3.9+
- Internet connection for market data

### Installation

```bash
# Activate virtual environment
.venv\Scripts\Activate.ps1  # Windows PowerShell
source .venv/bin/activate   # macOS/Linux

# Install dependencies
pip install -r requirements.txt
```

### Running the Application

```bash
# Launch GUI Dashboard (default, http://localhost:8081)
python run.py

# Run complete analysis pipeline via CLI
python run.py --mode cli --csv-file sample_stocks.csv

# Run specific pipeline steps
python run.py --mode cli --step 0 --csv-file sample_stocks.csv  # Gather equity info
python run.py --mode cli --step 1  # Calculate F1 scores
python run.py --mode cli --step 2  # Scan breakout patterns
python run.py --mode cli --step 3  # Scan swing highs/lows

# Run unit tests
python run.py --mode test
```

## Project Structure

```
equity-project/
├── run.py              # Unified CLI / GUI / test entry point
├── app.py              # NiceGUI application configuration & routes
├── src/
│   ├── config.py       # Paths, thresholds, and logging setup
│   ├── models.py       # EquityTicker and FundamentalAnalysis
│   ├── database.py     # SQLite storage (not used by the pipeline yet)
│   ├── pipeline.py     # 4-step analysis pipeline (gather, F1, breakouts, swings)
│   ├── utils.py        # CSV/Excel I/O, validation, and rate limiting
│   └── ui.py           # NiceGUI pages and components
├── tests/              # Unit tests
├── data/               # Processed Excel outputs
├── logs/               # Application logs
├── temp/               # Uploaded CSVs and cached price history
├── docs/               # Documentation
├── scripts/run.bat     # Windows launcher script
├── sample_stocks.csv   # Sample input CSV
└── pyproject.toml      # Project configuration
```

## Configuration

Key configuration lives in [src/config.py](src/config.py):
- `F1_THRESHOLD`: Minimum F-Score for the breakout scan (default `30.0` on a `0–100` scale)
- `F1_MCAP_THRESHOLD`: Minimum market cap for F-Score scoring (default `50e9`, in the listing's currency; override with the `F1_MCAP_THRESHOLD` env var)
- `INFO_MAX_AGE_HOURS`: Step 0 re-fetches company info older than this (default `24`)
- `MCAP_THRESHOLD_SMALL` / `MCAP_THRESHOLD_MID` / `MCAP_THRESHOLD_LARGE`: Market cap thresholds
- `PROCESS_DATA_FILE_PATH`: Output workbook path (`data/processed_data.xlsx`)

## Documentation

- [Documentation Overview](docs/README.md)
- [Quick Start Guide](docs/QUICKSTART.md)
- [Setup Guide](docs/SETUP.md)
