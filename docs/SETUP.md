# Equity Analysis Dashboard - Setup Guide

## 🚀 Quick Start

### 1. Install Dependencies

#### Option A: Install all dependencies (recommended)
```bash
pip install -r requirements.txt
```

#### Option B: If you encounter build errors with yfinance dependencies
```bash
# Install core dependencies first
pip install nicegui luigi pandas psutil tqdm openpyxl pydantic requests numpy

# Install yfinance without problematic dependencies
pip install yfinance --no-deps

# Install essential yfinance dependencies manually
pip install multitasking frozendict
```

### 2. Run the Application
```bash
python app.py
```

The application will start at: http://127.0.0.1:8080

## 🔧 What Was Fixed

The `app.py` file had several issues that have been resolved:

1. **Missing Dependencies**: Added `requirements.txt` with all necessary packages
2. **Import Error Handling**: Improved error messages when dependencies are missing
3. **File Watching Issues**: Disabled auto-reload to prevent continuous restart loops
4. **Better Error Messages**: Added clear installation instructions

## 📦 Key Components

- **Frontend**: NiceGUI web interface
- **Backend**: Luigi data pipeline for financial analysis
- **Data Source**: Yahoo Finance (via yfinance)
- **Analysis**: Piotroski F-Score and other financial metrics

## ⚠️ Known Issues

1. Some yfinance dependencies (`curl_cffi`, `peewee`) may require a C compiler on Windows
2. If you see warnings about backend dependencies, the UI will still work but pipeline features will be limited

## 🔄 Features Available

✅ Web interface launches successfully
✅ File upload functionality
✅ Navigation between pages
✅ Results visualization (when data is available)
✅ Pipeline management interface

## 🆘 Troubleshooting

If you still encounter issues:

1. Make sure you're using Python 3.8 or later
2. Try upgrading pip: `python -m pip install --upgrade pip`
3. For Windows users: Install Microsoft C++ Build Tools if needed
4. Run: `pip install --upgrade setuptools wheel`

## 🎯 Next Steps

1. Upload a CSV file with stock symbols via the web interface
2. Run the analysis pipeline to generate insights
3. View results on the dashboard

The application is now fully functional with proper error handling and dependency management!
