"""
Tests package for the Equity Analysis System.

Tests run against a throwaway data folder, so they never touch the real workbook,
run history or price cache.
"""

import atexit
import os
import shutil
import sys
import tempfile

if "src.config" not in sys.modules:
    _scratch = tempfile.mkdtemp(prefix="equity-tests-")
    os.environ["DATA_DIR"] = os.path.join(_scratch, "data")
    os.environ["TEMP_DIR"] = os.path.join(_scratch, "temp")
    os.environ["LOGS_DIR"] = os.path.join(_scratch, "logs")
    atexit.register(shutil.rmtree, _scratch, True)

# Tests never download: a batch price download fails at once, and the code falls back to
# the per-stock fetch that each test replaces with its own data.
from unittest.mock import patch as _patch  # noqa: E402

import yfinance as _yf  # noqa: E402


def _no_network(*args, **kwargs):
    raise RuntimeError("Network access is disabled in tests")


_patch.object(_yf, "download", _no_network).start()
_patch.object(_yf.Ticker, "history", _no_network).start()
