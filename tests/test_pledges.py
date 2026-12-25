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


class StoreTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"

    def test_latest_is_the_newest_quarter(self):
        from src import database
        database.save_pledge("A.NS", Filing(date(2026, 6, 30), 100, 10, "pledged"), db_path=self.db)
        database.save_pledge("A.NS", Filing(QUARTER, 100, 30, "pledged"), db_path=self.db)
        database.save_pledge("B.NS", Filing(date(2022, 9, 30), 50, 5, "encumbered"), db_path=self.db)
        latest = database.latest_pledges(db_path=self.db).set_index("symbol")
        self.assertEqual(latest.loc["A.NS", "quarter"], "2026-09-30")
        self.assertEqual(latest.loc["A.NS", "pledged_shares"], 30)
        self.assertEqual(latest.loc["B.NS", "kind"], "encumbered")
        self.assertEqual(database.stored_quarters("A.NS", db_path=self.db), {date(2026, 6, 30), QUARTER})

    def test_saving_a_quarter_again_keeps_one_row(self):
        from src import database
        database.save_pledge("A.NS", Filing(QUARTER, 100, 10, "pledged"), db_path=self.db)
        database.save_pledge("A.NS", Filing(QUARTER, 100, 20, "pledged"), db_path=self.db)
        latest = database.latest_pledges(db_path=self.db)
        self.assertEqual(len(latest), 1)
        self.assertEqual(latest["pledged_shares"].iloc[0], 20)

    def test_clearing_results_keeps_pledges(self):
        from src import database, store
        database.save_pledge("A.NS", Filing(QUARTER, 100, 10, "pledged"), db_path=self.db)
        store.clear(db_path=self.db)
        self.assertEqual(len(database.latest_pledges(db_path=self.db)), 1)

    def test_empty_table_gives_named_columns(self):
        from src import database
        latest = database.latest_pledges(db_path=self.db)
        self.assertTrue(latest.empty)
        self.assertEqual(list(latest.columns), ["symbol", "quarter", "promoter_shares", "pledged_shares", "kind"])


class DueTests(unittest.TestCase):
    def test_due_when_never_read(self):
        self.assertTrue(pledges.is_due(None, QUARTER))

    def test_due_after_95_days(self):
        from datetime import timedelta
        self.assertTrue(pledges.is_due(QUARTER - timedelta(days=96), QUARTER))
        self.assertFalse(pledges.is_due(QUARTER - timedelta(days=95), QUARTER))
