# WARP.md

This file provides guidance to WARP (warp.dev) when working with code in this repository.

## Project Overview

This is an equity analysis project that performs stock screening and analysis using the Luigi workflow framework. The system downloads equity data, calculates financial metrics (particularly Piotroski F-Scores), and identifies trading opportunities through breakout and swing pattern detection.

## Common Development Commands

### Setup and Installation
```bash
# Install dependencies using uv (fast Python package manager)
uv sync

# Install pre-commit hooks
pre-commit install
```

### Running the Application
```bash
# Run the main Luigi pipeline (completes all analysis steps)
python main.py

# Run specific Luigi tasks
luigi --module main Step0 --csv-file-path "path/to/your/file.csv" --local-scheduler
luigi --module main Step1 --local-scheduler  # Calculate F1 scores
luigi --module main Step2 --local-scheduler  # Breakout analysis
luigi --module main Step3 --local-scheduler  # Swing analysis

# Run the web UI
python main_ui.py
```

### Code Quality and Linting
```bash
# Run pre-commit hooks manually
pre-commit run --all-files

# Format code with black
black .

# Sort imports with isort
isort . --profile black

# Run ruff linting with fixes
ruff check . --fix

# Run pylint
pylint . --rcfile=.pylintrc
```

### Testing and Analysis
```bash
# Run Jupyter notebook for analysis
jupyter lab test.ipynb

# Check logs
Get-Content luigi.log -Tail 50  # PowerShell
tail -f luigi.log              # Unix/WSL
```

## Architecture Overview

### Core Pipeline (Luigi-based)
The application follows a multi-step ETL pipeline using Luigi tasks:

1. **Step0**: Data collection - downloads market data for equity symbols
2. **Step1**: Fundamental analysis - calculates Piotroski F1 scores
3. **Step2**: Technical analysis - identifies breakout patterns
4. **Step3**: Pattern analysis - detects swing highs/lows

Each step has completion checks and dependency requirements, ensuring data integrity throughout the pipeline.

### Key Components

**Data Layer (`yfinance_data/`)**:
- `EquityTicker`: Pydantic model for stock data with yfinance integration
- `FundamentalAnalysis`: Implements Piotroski F-Score calculations using financial statements

**Pipeline Layer (`main.py`)**:
- Luigi tasks with multiprocessing for concurrent data processing
- Comprehensive logging with rotating file handlers
- Progress tracking with tqdm for long-running operations

**Configuration (`global_constants.py`)**:
- Centralized constants for file paths, scoring thresholds, and column names
- Financial year calculations specific to Indian market cycles

### Data Flow
1. Input: CSV with stock symbols → Process equity information (market cap, sector, etc.)
2. Filter by market cap threshold → Calculate F1 scores for fundamental analysis
3. Apply F1 threshold filter → Scan for technical breakout patterns
4. Generate swing analysis → Output to Excel with multiple sheets

### Key Features
- **Multiprocessing**: Utilizes `ProcessPoolExecutor` for CPU-intensive financial calculations
- **Data Persistence**: Excel-based storage with automatic backup creation
- **Incremental Processing**: Skips already processed symbols to optimize reruns
- **Robust Error Handling**: Comprehensive exception handling with detailed logging

## Development Guidelines

### Code Style
- Follows Black formatting with 200-character line length
- Uses snake_case for functions/variables, PascalCase for classes
- Comprehensive pylint configuration with custom rules for financial domain
- Type hints required (Python 3.13+ with modern type syntax)

### Financial Domain Specifics
- F1 Score threshold: 30 (configurable via `F1_THRESHOLD`)
- Market cap filtering: 50B default threshold for large-cap analysis
- Financial year based on Indian fiscal calendar (April-March)
- Breakout detection uses moving averages (20/50 SMA) with volume confirmation

### Performance Considerations
- Uses `ProcessPoolExecutor` for I/O-bound yfinance API calls
- Configurable worker count based on CPU cores minus 1
- Batch processing with progress bars for user feedback
- Efficient pandas operations for large datasets

### File Structure Patterns
- Configuration centralized in `global_constants.py`
- Modular separation: data models, analysis logic, pipeline orchestration
- Logging configured per module with rotation
- Output organized in Excel workbooks with multiple sheets for different analysis types
