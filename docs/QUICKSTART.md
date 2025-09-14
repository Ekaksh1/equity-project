# 🚀 Quick Start Guide

## 🎯 Single Entry Point

Your entire equity analysis project now has **ONE** entry point:

```bash
python run.py
```

## Common Commands

### 🖥️ Launch GUI Dashboard
```bash
python run.py
# Opens web interface at http://localhost:8080
```

### ⚙️ Run Full Analysis Pipeline
```bash
python run.py --mode cli
```

### 🎯 Run Specific Analysis Steps
```bash
python run.py --mode cli --step 0  # Data gathering
python run.py --mode cli --step 1  # F1 scores
python run.py --mode cli --step 2  # Breakout patterns
python run.py --mode cli --step 3  # Swing analysis
```

### 📋 Get Help
```bash
python run.py --help
```

## Windows Users

Double-click `run.bat` or use it from command prompt:
```cmd
run.bat                    # Launch GUI
run.bat --mode cli         # Run CLI pipeline
```

## 🔄 Migration

- **Old**: `python main.py` → **New**: `python run.py --mode cli`
- **Old**: `python app.py` → **New**: `python run.py --mode gui`
- **Old**: `python main_ui.py` → **New**: `python run.py --mode gui`

---

## 🎯 Key Features of Unified App

### 1. **Homepage Dashboard** (`/`)
- Upload CSV files with stock symbols
- Run analysis pipeline with one click
- **Live data preview** with key metrics and top performers
- Quick action cards for navigation
- Recent activity logs

### 2. **Results Page** (`/results`)
- Interactive data tables with analysis results
- Summary statistics and portfolio overview
- Download options (CSV/Excel)
- Visual metrics dashboard

### 3. **Pipeline Management** (`/pipeline`)
- Run complete pipeline or individual steps
- Monitor execution logs in real-time
- Step-by-step control over analysis process
- Background execution with progress notifications

### 4. **Symbol Management** (`/symbols`)
- Upload and validate CSV files
- Preview uploaded data
- Create sample CSV files
- Clear and manage data

---

## 📊 How It Works

### Backend Integration
- **Luigi Pipeline**: Runs in background threads
- **Global File Management**: Unified file handling across UI and pipeline
- **Real-time Updates**: Live notifications and log viewing
- **Error Handling**: Comprehensive error reporting and recovery

### Frontend Features
- **Responsive Design**: Works on desktop and mobile
- **Real-time Notifications**: Progress updates without page refresh
- **Interactive Tables**: Sortable and searchable data views
- **One-click Actions**: Upload, analyze, export with single clicks

---

## 🔄 Typical Workflow

1. **Start App**: `python app.py`
2. **Upload Data**: Click "Upload CSV File" on homepage
3. **Run Analysis**: Click "Run Analysis Pipeline"
4. **Monitor Progress**: Watch notifications and logs
5. **Preview Data**: See key metrics and top performers right on homepage
6. **Full Results**: Click "View Complete Results" for detailed analysis
7. **Export Data**: Download from results page

---

## 🆚 Comparison with Separate Apps

| Feature | Separate (main.py + main_ui.py) | Unified (app.py) |
|---------|--------------------------------|-------------------|
| **Startup** | Run 2 separate commands | Single command |
| **File Management** | Manual file path coordination | Global file state |
| **Pipeline Control** | Command-line only | Web interface + CLI |
| **Real-time Feedback** | Log files only | Live notifications |
| **Data Export** | Manual file access | One-click downloads |
| **Progress Monitoring** | Terminal output | Web dashboard |

---

## 🛠️ Advanced Usage

### Custom Configuration
```python
# Modify app.py run() parameters
app.run(
    port=8080,           # Change port
    host='0.0.0.0',      # Allow external access
    title='My Dashboard', # Custom title
    debug=True           # Enable debug mode
)
```

### Background Pipeline Execution
The unified app runs Luigi pipelines in background threads, allowing:
- Non-blocking UI interactions
- Real-time progress updates
- Multiple concurrent operations
- Graceful error handling

### File Management
- **Global State**: `global_constants.py` manages current uploaded file
- **Automatic Discovery**: System finds most recent uploaded file
- **Persistent Storage**: Files retained between app restarts
- **Validation**: Built-in CSV format checking

---

## 🚨 Troubleshooting

**App Won't Start**: Check dependencies with `pip list`
**Port Busy**: Change port in `app.py` or kill process on 8080
**Pipeline Fails**: Check `/pipeline` page for detailed logs
**No Data**: Ensure CSV upload completed successfully

**Quick Debug**:
```bash
# Check if file uploaded correctly
ls temp/symbols_*.csv

# Check Luigi logs
tail -f luigi.log

# Restart with debug mode
python -c "from app import EquityAnalysisApp; app = EquityAnalysisApp(); app.run(debug=True)"
```

---

This unified application provides the best of both worlds - powerful backend analysis with an intuitive web interface!
