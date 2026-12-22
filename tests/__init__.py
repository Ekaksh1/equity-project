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
    atexit.register(shutil.rmtree, _scratch, True)
