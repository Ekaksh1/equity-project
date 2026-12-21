# Equity Analysis Documentation

## System Overview

An equity screening and analysis tool that combines a weighted Piotroski F-Score with technical breakout and swing pattern detection using Yahoo Finance (`yfinance`).

## Technology Stack

- **Runtime**: Python 3.9+
- **Frontend**: NiceGUI
- **Data Source**: Yahoo Finance (`yfinance`)
- **Data Processing**: `pandas`, `openpyxl`
- **Package Management**: `pip`

## Source Code Structure

```
src/
├── config.py    # Paths, constants, uploaded-file state, logging
├── models.py    # EquityTicker and FundamentalAnalysis
├── database.py  # SQLite storage (not used by the pipeline yet)
├── pipeline.py  # 4-step pipeline: gather, F1 scores, breakouts, swings
├── utils.py     # File I/O, validation, and API rate limiting
└── ui.py        # NiceGUI pages and UI helpers
```

## Guides

- [Quick Start Guide](QUICKSTART.md)
- [Setup Guide](SETUP.md)
