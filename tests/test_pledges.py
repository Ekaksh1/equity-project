"""Promoter pledges read from NSE shareholding filings (src/pledges.py)."""

import unittest
from datetime import date
from pathlib import Path

from src import pledges
from src.pledges import Filing

FIXTURES = Path(__file__).resolve().parent / "fixtures"
QUARTER = date(2026, 9, 30)


class ReadFilingTests(unittest.TestCase):
    def test_reads_new_layout(self):
        f = pledges.read_filing((FIXTURES / "shp_new.xml").read_text(encoding="utf-8"), QUARTER)
        self.assertEqual(f, Filing(QUARTER, 974234554, 7700000, "pledged"))

    def test_reads_old_layout(self):
        q = date(2022, 9, 30)
        f = pledges.read_filing((FIXTURES / "shp_old.xml").read_text(encoding="utf-8"), q)
        self.assertEqual(f, Filing(q, 827949621, 22019934, "encumbered"))

    def test_missing_promoter_context_gives_none(self):
        self.assertIsNone(pledges.read_filing("<xbrl/>", QUARTER))

    def test_no_pledge_tag_means_nothing_pledged(self):
        xml = ('<in-bse-shp:NumberOfShares contextRef="ShareholdingOfPromoterAndPromoterGroup_ContextI" '
               'unitRef="shares">500</in-bse-shp:NumberOfShares>')
        self.assertEqual(pledges.read_filing(xml, QUARTER), Filing(QUARTER, 500, 0, "pledged"))

    def test_share_none_without_promoters(self):
        self.assertIsNone(pledges.share(Filing(QUARTER, 0, 0, "pledged")))
        self.assertEqual(pledges.share(Filing(QUARTER, 200, 50, "pledged")), 0.25)


if __name__ == "__main__":
    unittest.main()
