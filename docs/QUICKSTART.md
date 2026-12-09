# Quick Start Guide

## Single Entry Point

Your entire equity analysis project now has **ONE** entry point:

```bash
python run.py
```

## Common Commands

### Launch GUI Dashboard
```bash
python run.py
# Opens web interface at http://localhost:8081
```

### Run Full Analysis Pipeline
```bash
python run.py --mode cli
```

### Run Specific Analysis Steps
```bash
python run.py --mode cli --step 0  # Data gathering
python run.py --mode cli --step 1  # F1 scores
python run.py --mode cli --step 2  # Breakout patterns
python run.py --mode cli --step 3  # Swing analysis
```

### Get Help
```bash
python run.py --help
```

## Setup and Installation

### 1. Activate Virtual Environment
```bash
# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS/Linux
source .venv/bin/activate
```

### 2. Install Dependencies
```bash
# Using uv (recommended)
uv sync

# Or using pip
pip install -r requirements.txt
```

### 3. Run the Application
```bash
python run.py
```

The application will be available at http://localhost:8081

## Application Routes

- **`/`** - Welcome page with contact information
- **`/dashboard`** - Main analysis dashboard
- **`/results`** - Analysis results with data tables
- **`/pipeline`** - Pipeline management and controls
- **`/symbols`** - Symbol upload and management

## Key Features

### Dashboard
- Upload CSV files with stock symbols
- Run analysis pipeline with one click
- Live data preview with key metrics
- Quick action cards for navigation

### Results Page
- Interactive data tables with analysis results
- Summary statistics and portfolio overview
- Download options (CSV/Excel)
- Visual metrics dashboard

### Pipeline Management
- Run complete pipeline or individual steps
- Monitor execution logs in real-time
- Step-by-step control over analysis process

### Symbol Management
- Upload and validate CSV files
- Preview uploaded data
- Create sample CSV files
- Clear and manage data

## Typical Workflow

1. **Start App**: `python run.py`
2. **Navigate to Dashboard**: Click "Dashboard" in navigation
3. **Upload Data**: Click "Upload CSV File" on dashboard
4. **Run Analysis**: Click "Run Analysis Pipeline"
5. **Monitor Progress**: Watch notifications and logs
6. **View Results**: Navigate to Results page
7. **Export Data**: Download from results page

## Troubleshooting

**App Won't Start**: Check dependencies with `pip list`
**Port Busy**: Change port with `python run.py --port 8082`
**Pipeline Fails**: Check Pipeline page for detailed logs
**No Data**: Ensure CSV upload completed successfully

**Quick Debug**:
```bash
# Check dependencies
pip list

# Run with different port
python run.py --port 8082

# Check logs
ls logs/
```