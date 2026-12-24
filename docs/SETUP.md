# Setup Guide

## Prerequisites

- Python 3.9 or higher
- Internet connection for market data

## Installation

### 1. Create and Activate Virtual Environment

```bash
# Windows PowerShell
python -m venv .venv
.venv\Scripts\Activate.ps1

# macOS/Linux
python3 -m venv .venv
source .venv/bin/activate
```

### 2. Install Dependencies

```bash
pip install -r requirements.txt
```

## Running the Application

### GUI Mode (Default)

```bash
python run.py
```

Opens at `http://localhost:8081`.

### CLI Mode

```bash
python run.py --mode cli --csv-file sample_stocks.csv
python run.py --mode cli --step 0 --csv-file sample_stocks.csv
python run.py --mode cli --step 1
python run.py --mode cli --step 2
python run.py --mode cli --step 3
```

### Tests

```bash
python run.py --mode test
```

## Configuration

Settings are defined in `src/config.py` (`F1_THRESHOLD`, `F1_MCAP_THRESHOLD`, `PROCESS_DATA_FILE_PATH` and others). See the README's Configuration section.
