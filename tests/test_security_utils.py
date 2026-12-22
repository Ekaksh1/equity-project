"""Unit tests for utility and validation helpers."""

import tempfile
import unittest
from pathlib import Path

import pandas as pd

from src.config import PROJECT_ROOT
from src.utils import (
    check_file_size,
    normalize_stock_symbol,
    safe_append_to_excel,
    safe_read_excel,
    safe_write_excel,
    sanitize_filename,
    validate_csv_structure,
    validate_stock_symbol,
)


class TestUtils(unittest.TestCase):
    def test_validate_stock_symbol(self):
        for symbol in ("RELIANCE", "TCS", "INFY.NS", "HDFCBANK", "ITC", "M&M.NS"):
            self.assertTrue(validate_stock_symbol(symbol), symbol)

        for symbol in ("", "A" * 25, "REL<IANCE", "TCS;DROP", "HDF|CBANK", "A.B.C", ".NS", 123, None):
            self.assertFalse(validate_stock_symbol(symbol), repr(symbol))

    def test_normalize_stock_symbol(self):
        self.assertEqual(normalize_stock_symbol(" reliance "), "RELIANCE.NS")
        self.assertEqual(normalize_stock_symbol("tcs.ns"), "TCS.NS")
        self.assertEqual(normalize_stock_symbol("infy.bo"), "INFY.BO")
        self.assertEqual(normalize_stock_symbol("   "), "")

    def test_sanitize_filename(self):
        self.assertEqual(sanitize_filename("normal_file.csv"), "normal_file.csv")
        self.assertEqual(sanitize_filename("dangerous<>file.csv"), "dangerous__file.csv")
        self.assertEqual(sanitize_filename("path/to/file.csv"), "file.csv")
        self.assertEqual(sanitize_filename(""), "unknown_file")
        self.assertEqual(len(sanitize_filename("a" * 200)), 100)
        self.assertEqual(sanitize_filename(123), "unknown_file")

    def test_check_file_size(self):
        with tempfile.NamedTemporaryFile(delete=False) as small_file:
            small_file.write(b"a" * 1024)
            small_path = Path(small_file.name)

        try:
            self.assertTrue(check_file_size(small_path, max_size_mb=1))
            self.assertFalse(check_file_size(small_path, max_size_mb=0.0001))
            self.assertFalse(check_file_size("nonexistent_file.csv"))
        finally:
            small_path.unlink(missing_ok=True)

    def test_validate_csv_structure(self):
        with tempfile.NamedTemporaryFile(mode="w", suffix=".csv", delete=False, encoding="utf-8") as f:
            f.write("symbol\nRELIANCE\nTCS\n")
            csv_path = Path(f.name)

        try:
            ok = validate_csv_structure(csv_path, required_columns=["SYMBOL"], min_rows=1)
            self.assertTrue(ok["is_valid"])
            bad = validate_csv_structure(csv_path, required_columns=["MISSING"], min_rows=1)
            self.assertFalse(bad["is_valid"])
            sample_check = validate_csv_structure(PROJECT_ROOT / "sample_stocks.csv", required_columns=["SYMBOL"], min_rows=1)
            self.assertTrue(sample_check["is_valid"])
        finally:
            csv_path.unlink(missing_ok=True)

    def test_excel_roundtrip_and_append(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            xlsx = Path(temp_dir) / "test.xlsx"
            df1 = pd.DataFrame([{"symbol": "TCS", "score": 72.5}])
            df2 = pd.DataFrame([{"symbol": "TCS", "Swing Price": 3500.0}])

            safe_write_excel(df1, xlsx)
            safe_append_to_excel(df2, xlsx, sheet_name="Swings_5")

            loaded = safe_read_excel(xlsx)
            self.assertEqual(float(loaded.loc[0, "score"]), 72.5)
            swings = safe_read_excel(xlsx, sheet_name="Swings_5")
            self.assertEqual(swings.loc[0, "symbol"], "TCS")

            df1_updated = pd.DataFrame([{"symbol": "TCS", "score": 88.0}])
            safe_write_excel(df1_updated, xlsx)
            reloaded = safe_read_excel(xlsx)
            self.assertEqual(float(reloaded.loc[0, "score"]), 88.0)
            swings_after = safe_read_excel(xlsx, sheet_name="Swings_5")
            self.assertEqual(swings_after.loc[0, "symbol"], "TCS")


if __name__ == "__main__":
    unittest.main()
