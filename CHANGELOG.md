# Changelog

All notable changes to the Equity Analysis project will be documented in this file.

## [2.0.0] - 2026-09-14

### Added
- Unified entry point (`run.py`) for all functionality
- Updated project structure with modern Python practices
- Enhanced error handling and logging configuration
- Security-first design with input validation
- Memory management utilities for large datasets
- Comprehensive documentation

### Changed
- Updated from Luigi to custom pipeline implementation
- Restructured source code into logical modules (`src/core/`, `src/analysis/`, `src/yfinance_data/`, `src/UI/`)
- Updated dependency management with `uv` support
- Improved Pydantic models for financial data
- Enhanced UI components with modern design

### Fixed
- Import errors in application entry points
- Path handling across different platforms
- CSV file validation and processing
- Virtual environment activation issues
- Build configuration for hatchling

### Removed
- Legacy entry points (`main.py`, `main_ui.py`)
- Duplicate markdown files
- Obsolete test files
- Redundant configuration files

## [1.0.0] - 2026-08-05

### Initial Release
- Piotroski F-Score calculation
- Technical breakout pattern detection
- Swing high/low analysis
- Web-based dashboard interface
- CLI pipeline execution
