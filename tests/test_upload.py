"""Tests for checking and saving an uploaded symbols CSV (no network, no browser)."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import config, stock_lists


class TestSaveUpload(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        for p in (patch.object(stock_lists, "FILE_DIR", self.folder), patch.object(config, "FILE_DIR", self.folder),
                  patch.object(config, "_current_uploaded_file", None)):
            p.start()
            self.addCleanup(p.stop)

    def files(self):
        return sorted(p.name for p in self.folder.glob("symbols_*.csv"))

    def refused(self, name: str, data: bytes, message: str):
        with self.assertRaises(stock_lists.UploadError) as caught:
            stock_lists.save_upload(name, data)
        self.assertIn(message, str(caught.exception))
        self.assertEqual(self.files(), [], "a refused upload leaves no file")
        self.assertIsNone(config.get_uploaded_file_path())

    def test_symbols_are_cleaned_and_the_list_is_chosen(self):
        data = b"symbol,Note\ntcs,a\n INFY.NS ,b\nM&M,c\ntcs,dup\nbad symbol!,d\n,blank\nDROP;TABLE,e\n"
        upload = stock_lists.save_upload("my list.csv", data)
        self.assertEqual(upload.count, 3)
        self.assertEqual(upload.skipped, ["BAD SYMBOL!.NS", "DROP;TABLE.NS"])
        saved = pd.read_csv(upload.path)
        self.assertEqual(saved["SYMBOL"].tolist(), ["TCS.NS", "INFY.NS", "M&M.NS"])
        self.assertEqual(saved["NOTE"].tolist(), ["a", "b", "c"])  # other columns kept, first copy wins
        self.assertEqual(upload.path.parent, self.folder)
        self.assertTrue(upload.path.name.startswith("symbols_") and upload.path.name.endswith("_my list.csv"),
                        upload.path.name)
        self.assertEqual(config.get_uploaded_file_path(), upload.path)

    def test_an_unsafe_file_name_is_cleaned(self):
        upload = stock_lists.save_upload("..\\..\\evil.csv", b"SYMBOL\nTCS\n")
        self.assertEqual(upload.path.parent, self.folder)

    def test_empty_file(self):
        self.refused("list.csv", b"", "File is empty")

    def test_not_a_csv(self):
        self.refused("list.xlsx", b"SYMBOL\nTCS\n", "Only CSV files allowed")

    def test_too_large(self):
        with patch.object(stock_lists, "MAX_UPLOAD_BYTES", 10):
            self.refused("list.csv", b"SYMBOL\nTCS\nINFY\n", "File too large")

    def test_no_symbol_column(self):
        self.refused("list.csv", b"ticker\nTCS\n", "CSV validation failed")

    def test_no_valid_symbols(self):
        self.refused("list.csv", b"SYMBOL\nbad symbol!\n", "No valid symbols found. Skipped: BAD SYMBOL!.NS")


if __name__ == "__main__":
    unittest.main()
