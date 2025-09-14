#!/usr/bin/env python3
"""
Centralized Pipeline Runner for Equity Analysis

This module provides centralized functions for running Luigi pipeline steps
to avoid code duplication across UI components.
"""

import subprocess
import sys
import threading
from pathlib import Path
from typing import Callable, Optional, Union

from src.core.global_constants import get_current_csv_file
from src.core.logging_config import get_logger

logger = get_logger(__name__)


class PipelineRunner:
    """Centralized pipeline execution with consistent error handling and logging."""

    DEFAULT_TIMEOUT = 1800  # 30 minutes

    def __init__(self, timeout: int = DEFAULT_TIMEOUT):
        """
        Initialize pipeline runner.

        Args:
            timeout: Maximum time to wait for pipeline completion (seconds)
        """
        self.timeout = timeout
        self.is_running = False

    def run_full_pipeline(
        self,
        csv_path: Optional[Union[str, Path]] = None,
        on_success: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        """
        Run the complete Luigi pipeline (all steps).

        Args:
            csv_path: Path to CSV file (if None, uses uploaded file)
            on_success: Callback for successful completion
            on_error: Callback for errors
            on_progress: Callback for progress updates
        """
        if self.is_running:
            if on_error:
                on_error("Pipeline is already running")
            return

        # Get CSV file path
        actual_csv_path = csv_path or get_current_csv_file()
        if not actual_csv_path:
            if on_error:
                on_error("No CSV file provided and no uploaded file found")
            return

        actual_csv_path = Path(actual_csv_path)
        if not actual_csv_path.exists():
            if on_error:
                on_error(f"CSV file does not exist: {actual_csv_path}")
            return

        if on_progress:
            on_progress(f"Starting full pipeline with {actual_csv_path.name}")

        def _run_pipeline():
            self.is_running = True
            try:
                # Use run.py unified entry point for consistency
                cmd = [
                    sys.executable,
                    "run.py",
                    "--mode",
                    "cli",
                    "--csv-file",
                    str(actual_csv_path.absolute()),
                ]

                logger.info(f"Starting full pipeline: {' '.join(cmd)}")
                if on_progress:
                    on_progress("Pipeline started, this may take several minutes...")

                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=Path.cwd(),
                    timeout=self.timeout,
                    check=False,
                )

                if result.returncode == 0:
                    logger.info("Full pipeline completed successfully")
                    if on_success:
                        on_success("Full pipeline completed successfully!")
                else:
                    error_msg = result.stderr or result.stdout or "Unknown error"
                    logger.error(
                        f"Pipeline failed with return code {result.returncode}: {error_msg}"
                    )
                    if on_error:
                        on_error("Pipeline failed. Check logs for details.")

            except subprocess.TimeoutExpired:
                logger.error(f"Pipeline timed out after {self.timeout} seconds")
                if on_error:
                    on_error(f"Pipeline timed out after {self.timeout // 60} minutes")
            except Exception as e:
                logger.error(f"Pipeline execution error: {e}")
                if on_error:
                    on_error(f"Pipeline error: {str(e)}")
            finally:
                self.is_running = False

        # Run in background thread
        threading.Thread(target=_run_pipeline, daemon=True).start()

    def run_single_step(
        self,
        step: int,
        csv_path: Optional[Union[str, Path]] = None,
        on_success: Optional[Callable[[str], None]] = None,
        on_error: Optional[Callable[[str], None]] = None,
        on_progress: Optional[Callable[[str], None]] = None,
    ) -> None:
        """
        Run a single pipeline step.

        Args:
            step: Step number (0-3)
            csv_path: Path to CSV file (required for step 0)
            on_success: Callback for successful completion
            on_error: Callback for errors
            on_progress: Callback for progress updates
        """
        if self.is_running:
            if on_error:
                on_error("Pipeline is already running")
            return

        if step < 0 or step > 3:
            if on_error:
                on_error(f"Invalid step number: {step}. Must be 0-3")
            return

        # Step 0 requires CSV file
        if step == 0:
            actual_csv_path = csv_path or get_current_csv_file()
            if not actual_csv_path:
                if on_error:
                    on_error("Step 0 requires a CSV file. Upload one first.")
                return

            actual_csv_path = Path(actual_csv_path)
            if not actual_csv_path.exists():
                if on_error:
                    on_error(f"CSV file does not exist: {actual_csv_path}")
                return

        if on_progress:
            on_progress(f"Starting Step {step}")

        def _run_step():
            self.is_running = True
            try:
                # Use run.py unified entry point for consistency
                cmd = [sys.executable, "run.py", "--mode", "cli", "--step", str(step)]

                # Add CSV file for step 0
                if step == 0 and csv_path:
                    cmd.extend(["--csv-file", str(Path(csv_path).absolute())])

                logger.info(f"Starting Step {step}: {' '.join(cmd)}")

                result = subprocess.run(
                    cmd,
                    capture_output=True,
                    text=True,
                    cwd=Path.cwd(),
                    timeout=self.timeout,
                    check=False,
                )

                if result.returncode == 0:
                    logger.info(f"Step {step} completed successfully")
                    if on_success:
                        on_success(f"Step {step} completed successfully!")
                else:
                    error_msg = result.stderr or result.stdout or "Unknown error"
                    logger.error(
                        f"Step {step} failed with return code {result.returncode}: {error_msg}"
                    )
                    if on_error:
                        on_error(f"Step {step} failed. Check logs for details.")

            except subprocess.TimeoutExpired:
                logger.error(f"Step {step} timed out after {self.timeout} seconds")
                if on_error:
                    on_error(f"Step {step} timed out after {self.timeout // 60} minutes")
            except Exception as e:
                logger.error(f"Step {step} execution error: {e}")
                if on_error:
                    on_error(f"Step {step} error: {str(e)}")
            finally:
                self.is_running = False

        # Run in background thread
        threading.Thread(target=_run_step, daemon=True).start()


# Global instance for reuse
_pipeline_runner = PipelineRunner()


def run_full_pipeline(**kwargs) -> None:
    """Convenience function to run full pipeline."""
    _pipeline_runner.run_full_pipeline(**kwargs)


def run_single_step(step: int, **kwargs) -> None:
    """Convenience function to run single step."""
    _pipeline_runner.run_single_step(step, **kwargs)


def is_pipeline_running() -> bool:
    """Check if pipeline is currently running."""
    return _pipeline_runner.is_running
