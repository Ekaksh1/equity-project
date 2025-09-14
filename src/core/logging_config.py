"""
Centralized logging configuration for the Equity Analysis project.

This module provides consistent logging setup across all components.
"""

import logging
import sys
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Optional

# Default log configuration
DEFAULT_LOG_LEVEL = logging.INFO
DEFAULT_LOG_FORMAT = (
    "%(asctime)s - %(name)s - %(levelname)s - %(funcName)s:%(lineno)d - %(message)s"
)
DEFAULT_CONSOLE_FORMAT = "%(levelname)s - %(name)s - %(message)s"

# Project root for log files
_PROJECT_ROOT = Path(__file__).parent.absolute()
_LOG_DIR = _PROJECT_ROOT / "logs"


def setup_logging(
    name: str = None,
    log_level: int = DEFAULT_LOG_LEVEL,
    log_to_file: bool = True,
    log_to_console: bool = True,
    log_file_name: Optional[str] = None,
) -> logging.Logger:
    """
    Set up centralized logging configuration.

    Args:
        name: Logger name (usually __name__)
        log_level: Logging level (default: INFO)
        log_to_file: Whether to log to file
        log_to_console: Whether to log to console
        log_file_name: Custom log file name (default: equity_analysis.log)

    Returns:
        Configured logger instance
    """
    logger_instance = logging.getLogger(name or __name__)

    # Clear existing handlers to avoid duplicates
    logger_instance.handlers.clear()
    logger_instance.setLevel(log_level)
    logger_instance.propagate = False

    # File handler for persistent logging
    if log_to_file:
        _LOG_DIR.mkdir(parents=True, exist_ok=True)
        log_file = _LOG_DIR / (log_file_name or "equity_analysis.log")

        file_handler = TimedRotatingFileHandler(
            filename=log_file,
            when="midnight",
            interval=1,
            backupCount=7,  # Keep 7 days of logs
            encoding="utf-8",
            delay=False,
        )
        file_formatter = logging.Formatter(DEFAULT_LOG_FORMAT)
        file_handler.setFormatter(file_formatter)
        file_handler.setLevel(log_level)
        logger_instance.addHandler(file_handler)

    # Console handler for immediate feedback
    if log_to_console:
        console_handler = logging.StreamHandler(sys.stdout)
        console_formatter = logging.Formatter(DEFAULT_CONSOLE_FORMAT)
        console_handler.setFormatter(console_formatter)
        console_handler.setLevel(log_level)
        logger_instance.addHandler(console_handler)

    return logger_instance


def setup_module_logger(module_name: str) -> logging.Logger:
    """
    Quick setup for module-level logging.

    Args:
        module_name: Usually pass __name__ from the calling module

    Returns:
        Configured logger for the module
    """
    return setup_logging(
        name=module_name,
        log_level=DEFAULT_LOG_LEVEL,
        log_to_file=True,
        log_to_console=True,
    )


def get_logger(name: str = None) -> logging.Logger:
    """
    Get a logger instance. If not already configured, sets up default configuration.

    Args:
        name: Logger name

    Returns:
        Logger instance
    """
    local_logger = logging.getLogger(name or __name__)

    # If logger has no handlers, set it up with defaults
    if not local_logger.handlers:
        return setup_module_logger(name)

    return local_logger


# Pre-configured loggers for common components
def get_main_logger() -> logging.Logger:
    """Get logger for main.py pipeline operations."""
    return setup_logging("main", log_file_name="pipeline.log")


def get_ui_logger() -> logging.Logger:
    """Get logger for UI components."""
    return setup_logging("UI", log_file_name="ui.log")


def get_data_logger() -> logging.Logger:
    """Get logger for data operations."""
    return setup_logging("data", log_file_name="data.log")


# Module-level logger for this config module
logger = setup_module_logger(__name__)
