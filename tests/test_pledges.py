"""Promoter pledges read from NSE shareholding filings (src/pledges.py)."""

import unittest
from datetime import date
from pathlib import Path

from src import pledges
from src.pledges import Filing

FIXTURES = Path(__file__).resolve().parent / "fixtures"
QUARTER = date(2026, 9, 30)


def shares(context: str, number: int) -> str:
    return f'<in-bse-shp:NumberOfShares contextRef="{context}" unitRef="shares">{number}</in-bse-shp:NumberOfShares>'


NEW_DECLARATION = "WhetherAnySharesHeldByPromotersAreEncumberedUnderPledged"
OLD_DECLARATION = "WhetherAnySharesHeldByPromotersArePledgeOrOtherwiseEncumbered"
PROMOTER_500 = shares("ShareholdingOfPromoterAndPromoterGroup_ContextI", 500)


def declared(answer: str, tag: str = NEW_DECLARATION) -> str:
    return "".join(f'<in-bse-shp:{t} contextRef="MainI">{answer}</in-bse-shp:{t}>' for t in (tag, tag + "ForPromoterAndPromoterGroup"))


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

    def test_declared_unpledged_without_a_figure_means_nothing_pledged(self):
        self.assertEqual(pledges.read_filing(PROMOTER_500 + declared("false"), QUARTER), Filing(QUARTER, 500, 0, "pledged"))
        self.assertEqual(pledges.read_filing(PROMOTER_500 + declared("false", OLD_DECLARATION), QUARTER),
                         Filing(QUARTER, 500, 0, "encumbered"))

    def test_declared_pledged_without_a_figure_is_unreadable(self):
        self.assertIsNone(pledges.read_filing(PROMOTER_500 + declared("true"), QUARTER))
        self.assertIsNone(pledges.read_filing(PROMOTER_500 + declared("true", OLD_DECLARATION), QUARTER))

    def test_no_figure_and_no_declaration_is_unreadable(self):
        self.assertIsNone(pledges.read_filing(PROMOTER_500, QUARTER))

    def test_pledge_that_is_not_a_number_is_unreadable(self):
        tag = "in-bse-shp:NumberOfSharesEncumberedUnderPledged"
        xml = PROMOTER_500 + f'<{tag} contextRef="ShareholdingOfPromoterAndPromoterGroup_ContextI">n/a</{tag}>'
        self.assertIsNone(pledges.read_filing(xml + declared("true"), QUARTER))
        self.assertIsNone(pledges.read_filing(xml, QUARTER))

    def test_renamed_promoter_group_is_not_no_promoters(self):
        # 500 of the 600 shares belong to a group this code does not know
        xml = (PROMOTER_500.replace("ShareholdingOfPromoterAndPromoterGroup", "PromoterHoldingNewName")
               + shares("PublicShareholding_ContextI", 100) + shares("ShareholdingPattern_ContextI", 600))
        self.assertIsNone(pledges.read_filing(xml, QUARTER))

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


NEW_XML = (FIXTURES / "shp_new.xml").read_text(encoding="utf-8")


class FakeNse:
    """Stands in for NseSession: filings per NSE symbol, XBRL text per URL, refusals by symbol."""

    def __init__(self, filings=None, refuse=()):
        self._filings = filings or {}
        self._refuse = set(refuse)
        self.asked: list[str] = []
        self.read: list[str] = []

    def filings(self, nse_symbol):
        self.asked.append(nse_symbol)
        if nse_symbol in self._refuse:
            raise pledges.NseRefused("blocked")
        return self._filings.get(nse_symbol, [])

    def text(self, url):
        self.read.append(url)
        return NEW_XML


def row(quarter: str, url: str = "https://x/f.xml"):
    return {"date": quarter, "xbrl": url}


class RefreshTests(unittest.TestCase):
    TODAY = date(2026, 12, 25)

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(pledges, "_pause", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def refresh(self, symbols, nse):
        return pledges.refresh(symbols, self.TODAY, session=nse, db_path=self.db)

    def test_reads_and_saves_the_newest_quarter(self):
        from src import database
        nse = FakeNse({"ADANIENT": [row("30-SEP-2026", "https://x/new.xml"), row("30-JUN-2026", "https://x/old.xml")]})
        result = self.refresh(["ADANIENT.NS"], nse)
        self.assertEqual(result["read"], 1)
        self.assertEqual(nse.read, ["https://x/new.xml"])
        self.assertEqual(database.stored_quarters("ADANIENT.NS", db_path=self.db), {QUARTER})

    def test_fresh_stock_is_not_asked(self):
        from src import database
        database.save_pledge("TCS.NS", Filing(QUARTER, 1, 0, "pledged"), db_path=self.db)
        nse = FakeNse({"TCS": [row("30-SEP-2026")]})
        result = self.refresh(["TCS.NS"], nse)
        self.assertEqual(nse.asked, [])
        self.assertEqual(result["skipped"], 1)

    def test_stored_newest_quarter_is_not_read_again(self):
        from src import database
        database.save_pledge("TCS.NS", Filing(date(2026, 6, 30), 1, 0, "pledged"), db_path=self.db)
        database.save_pledge("TCS.NS", Filing(QUARTER, 1, 0, "pledged"), db_path=self.db)
        nse = FakeNse({"TCS": [row("30-SEP-2026"), row("30-JUN-2026")]})
        self.refresh(["TCS.NS"], nse)  # 30 Sep is 86 days old: not due at all
        self.assertEqual(nse.read, [])
        later = pledges.refresh(["TCS.NS"], date(2027, 1, 10), session=nse, db_path=self.db)
        self.assertEqual((nse.read, later["read"]), ([], 0))  # due, but no newer filing yet

    def test_non_nse_symbols_are_left_out(self):
        nse = FakeNse()
        result = self.refresh(["AAPL", "RELIANCE.BO"], nse)
        self.assertEqual((nse.asked, result["skipped"]), ([], 2))

    def test_ampersand_symbol_is_passed_through_and_encoded(self):
        nse = FakeNse({"M&M": [row("30-SEP-2026")]})
        self.refresh(["M&M.NS"], nse)
        self.assertEqual(nse.asked, ["M&M"])
        self.assertIn("symbol=M%26M", pledges.NseSession.filings_url("M&M"))

    def test_three_refusals_in_a_row_stop(self):
        nse = FakeNse(refuse={"A", "B", "C"})
        result = self.refresh(["A.NS", "B.NS", "C.NS", "D.NS"], nse)
        self.assertTrue(result["stopped"])
        self.assertEqual(nse.asked, ["A", "B", "C"])
        self.assertEqual(set(result["failed"]), {"A.NS", "B.NS", "C.NS"})

    def test_one_refusal_then_carry_on(self):
        nse = FakeNse({"B": [row("30-SEP-2026")]}, refuse={"A"})
        result = self.refresh(["A.NS", "B.NS"], nse)
        self.assertFalse(result["stopped"])
        self.assertEqual((result["read"], list(result["failed"])), (1, ["A.NS"]))

    def test_filing_without_xbrl_is_skipped_not_failed(self):
        nse = FakeNse({"OLD": [{"date": "31-MAR-2018", "xbrl": "-"}]})
        result = self.refresh(["OLD.NS"], nse)
        self.assertEqual((result["read"], result["failed"], nse.read), (0, {}, []))

    def test_nse_answering_html_is_a_refusal(self):
        from unittest.mock import patch
        session = pledges.NseSession.__new__(pledges.NseSession)
        with patch.object(pledges.NseSession, "_get", return_value=b"<html>Access Denied</html>"):
            with self.assertRaises(pledges.NseRefused):
                session.filings("TCS")


def stock(share, kind="pledged", quarter="2026-09-30"):
    import pandas as pd
    return pd.Series({"Promoter pledge": share, "Pledge quarter": quarter, "Pledge kind": kind})


class WarningTests(unittest.TestCase):
    def test_warning_from_25_percent(self):
        from src import views
        self.assertEqual(views.pledge_warning(stock(0.249)), "")
        self.assertEqual(views.pledge_warning(stock(0.25)), "Promoters have pledged 25% of their shares (Sep 2026)")
        self.assertEqual(views.pledge_warning(stock(None, None, None)), "")

    def test_older_filings_say_tied_up(self):
        from src import views
        self.assertEqual(views.pledge_warning(stock(0.32, "encumbered", "2022-09-30")),
                         "Promoters have pledged or otherwise tied up 32% of their shares (Sep 2022)")

    def test_figures_text(self):
        from src import views
        self.assertEqual(views.pledge_text(stock(0.0079)), "0.8% of promoter shares pledged (Sep 2026)")
        self.assertEqual(views.pledge_text(stock(0.32)), "32% of promoter shares pledged (Sep 2026)")
        self.assertEqual(views.pledge_text(stock(0.0, "encumbered")),
                         "0.0% of promoter shares pledged or otherwise tied up (Sep 2026)")
        self.assertEqual(views.pledge_text(stock(None, None, None)), "")

    def test_watch_rows_carry_the_warning(self):
        import pandas as pd

        from src import views
        df = pd.DataFrame({"symbol": ["A.NS"], "name": ["A"], "Promoter pledge": [0.4], "Pledge quarter": ["2026-09-30"],
                           "Pledge kind": ["pledged"]})
        rows = views.watch_rows(pd.DataFrame({"symbol": ["A.NS", "GONE.NS"], "note": ["", ""]}), df)
        self.assertEqual(rows[0]["pledge"], "Promoters have pledged 40% of their shares (Sep 2026)")
        self.assertEqual(rows[1]["pledge"], "")


class ScanPledgesTests(unittest.TestCase):
    def setUp(self):
        import tempfile
        from unittest.mock import patch

        import pandas as pd

        from src import database
        from tests.helpers import use_temp_store, write_results
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        use_temp_store(self, folder)
        p = patch.object(database, "DB_PATH", folder / "history.db")
        p.start()
        self.addCleanup(p.stop)
        write_results(pd.DataFrame({"symbol": ["A.NS", "B.NS"]}), folder)
        database.save_pledge("A.NS", Filing(QUARTER, 100, 40, "pledged"))

    def test_failure_in_refresh_still_writes_columns(self):
        from unittest.mock import patch

        from src import pipeline, store
        with patch.object(pledges, "refresh", side_effect=RuntimeError("NSE down")):
            self.assertEqual(pipeline.scan_pledges(), 0)
        df = store.read_stocks().set_index("symbol")
        self.assertAlmostEqual(df.loc["A.NS", "Promoter pledge"], 0.4)
        self.assertEqual(df.loc["A.NS", "Pledge quarter"], "2026-09-30")
        self.assertTrue(pd_isna(df.loc["B.NS", "Promoter pledge"]))

    def test_returns_the_number_read(self):
        from unittest.mock import patch

        from src import pipeline
        with patch.object(pledges, "refresh", return_value={"read": 7, "skipped": 0, "failed": {}, "stopped": False}):
            self.assertEqual(pipeline.scan_pledges(), 7)


def pd_isna(value) -> bool:
    import pandas as pd
    return bool(pd.isna(value))


NO_PROMOTER_XML = (shares("PublicShareholding_ContextI", 95) + shares("SharesHeldByNonPromoterNonPublicShareholders_ContextI", 5)
                   + shares("ShareholdingPattern_ContextI", 100))


class ReviewFixTests(unittest.TestCase):
    """Found on the first live run: companies without promoters, stale filings, unlogged failures."""

    TODAY = date(2026, 12, 25)

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(pledges, "_pause", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def test_filing_without_a_promoter_group_means_no_promoters(self):
        self.assertEqual(pledges.read_filing(NO_PROMOTER_XML, QUARTER), Filing(QUARTER, 0, 0, "pledged"))

    def test_company_without_promoters_is_stored_and_not_due_again(self):
        nse = FakeNse({"ITC": [row("30-SEP-2026")]})
        nse.text = lambda url: NO_PROMOTER_XML
        first = pledges.refresh(["ITC.NS"], self.TODAY, session=nse, db_path=self.db)
        self.assertEqual((first["read"], first["failed"]), (1, {}))
        pledges.refresh(["ITC.NS"], self.TODAY, session=nse, db_path=self.db)
        self.assertEqual(nse.asked, ["ITC"])

    def test_filing_over_a_year_old_is_not_used(self):
        nse = FakeNse({"ABBOTINDIA": [row("31-DEC-2018")]})
        result = pledges.refresh(["ABBOTINDIA.NS"], self.TODAY, session=nse, db_path=self.db)
        self.assertEqual((result["read"], result["failed"], nse.read), (0, {}, []))

    def test_unreadable_filing_is_logged(self):
        nse = FakeNse({"X": [row("30-SEP-2026")]})
        nse.text = lambda url: "<html/>"
        with self.assertLogs("src.pledges", "WARNING") as logs:
            result = pledges.refresh(["X.NS"], self.TODAY, session=nse, db_path=self.db)
        self.assertIn("X.NS", result["failed"])
        self.assertTrue(any("X.NS" in line for line in logs.output))

    def test_no_promoters_shows_in_the_figures(self):
        from src import views
        self.assertEqual(views.pledge_text(stock(None)), "No promoter holding (Sep 2026)")
        self.assertEqual(views.pledge_warning(stock(None)), "")


class StaleStoredTests(ScanPledgesTests):
    def test_stored_quarter_over_a_year_old_is_left_blank(self):
        from unittest.mock import patch

        from src import database, pipeline, store
        database.save_pledge("B.NS", Filing(date(2018, 12, 31), 100, 0, "pledged"))
        with patch.object(pledges, "refresh", return_value={"read": 0, "skipped": 2, "failed": {}, "stopped": False}):
            pipeline.scan_pledges()
        df = store.read_stocks().set_index("symbol")
        self.assertTrue(pd_isna(df.loc["B.NS", "Pledge quarter"]))
        self.assertEqual(df.loc["A.NS", "Pledge quarter"], "2026-09-30")


class FinalReviewTests(ScanPledgesTests):
    """Fixes from the whole-change review."""

    def test_empty_table_and_nse_down_does_not_fail_the_step(self):
        from unittest.mock import patch

        from src import database, pipeline, store
        with database.get_connection() as conn:
            conn.execute("DELETE FROM pledges")
        with patch.object(pledges, "refresh", side_effect=RuntimeError("NSE down")):
            self.assertEqual(pipeline.scan_pledges(), 0)
        self.assertTrue(store.read_stocks()["Promoter pledge"].isna().all())

    def test_write_back_error_does_not_fail_the_step(self):
        from unittest.mock import patch

        from src import database, pipeline
        with patch.object(pledges, "refresh", return_value={"read": 2, "skipped": 0, "failed": {}, "stopped": False}), \
                patch.object(database, "latest_pledges", side_effect=RuntimeError("database locked")):
            self.assertEqual(pipeline.scan_pledges(), 2)

    def test_promoter_context_without_a_figure_is_unreadable(self):
        xml = ('<xbrli:context id="ShareholdingOfPromoterAndPromoterGroup_ContextI"/>'
               '<in-bse-shp:NumberOfShares contextRef="ShareholdingOfPromoterAndPromoterGroup_ContextI" xsi:nil="true"/>'
               + NO_PROMOTER_XML)
        self.assertIsNone(pledges.read_filing(xml, QUARTER))


class CheckAgainTests(unittest.TestCase):
    """A stock with no usable filing is asked again after CHECK_AGAIN_DAYS, not every run."""

    TODAY = date(2026, 12, 25)

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(pledges, "_pause", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def run_twice(self, nse, symbol, days_between=1):
        from datetime import timedelta
        pledges.refresh([symbol], self.TODAY, session=nse, db_path=self.db)
        pledges.refresh([symbol], self.TODAY + timedelta(days=days_between), session=nse, db_path=self.db)

    def test_no_filings_waits(self):
        nse = FakeNse({"EMBASSY": []})
        self.run_twice(nse, "EMBASSY.NS")
        self.assertEqual(nse.asked, ["EMBASSY"])

    def test_stale_filing_waits(self):
        nse = FakeNse({"ABBOTINDIA": [row("31-DEC-2018")]})
        self.run_twice(nse, "ABBOTINDIA.NS")
        self.assertEqual(nse.asked, ["ABBOTINDIA"])

    def test_unreadable_filing_waits(self):
        nse = FakeNse({"X": [row("30-SEP-2026")]})
        nse.text = lambda url: "<html/>"
        with self.assertLogs("src.pledges", "WARNING"):
            self.run_twice(nse, "X.NS")
        self.assertEqual(nse.asked, ["X"])

    def test_asked_again_after_the_wait(self):
        nse = FakeNse({"EMBASSY": []})
        self.run_twice(nse, "EMBASSY.NS", days_between=pledges.CHECK_AGAIN_DAYS + 1)
        self.assertEqual(nse.asked, ["EMBASSY", "EMBASSY"])

    def test_refusal_is_not_a_check(self):
        nse = FakeNse(refuse={"A"})
        self.run_twice(nse, "A.NS")
        self.assertEqual(nse.asked, ["A", "A"])


class NseTroubleTests(unittest.TestCase):
    """What refresh does when NSE half works, waits on a quarter, or corrects a filing."""

    TODAY = date(2026, 12, 25)

    def setUp(self):
        import tempfile
        from unittest.mock import patch
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(pledges, "_pause", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def store(self, symbol, quarter, read_at, pledged=0):
        from src import database
        database.save_pledge(symbol, Filing(quarter, 100, pledged, "pledged"), db_path=self.db)
        with database.get_connection(self.db) as conn:
            conn.execute("UPDATE pledges SET read_at = ? WHERE symbol = ?", (read_at, symbol))

    def refresh(self, symbols, nse, today=None):
        return pledges.refresh(symbols, today or self.TODAY, session=nse, db_path=self.db)

    def test_file_server_refusing_three_in_a_row_stops(self):
        names = ["A", "B", "C", "D", "E"]
        nse = FakeNse({n: [row("30-SEP-2026", f"https://x/{n}.xml")] for n in names})
        tried = []

        def refuse(url):
            tried.append(url)
            raise pledges.NseRefused("timed out")
        nse.text = refuse
        result = self.refresh([f"{n}.NS" for n in names], nse)
        self.assertTrue(result["stopped"])
        self.assertEqual(len(tried), 3)

    def test_block_page_instead_of_a_filing_is_a_refusal(self):
        from unittest.mock import patch
        session = pledges.NseSession.__new__(pledges.NseSession)
        with patch.object(pledges.NseSession, "_get", return_value=b"<html>Access Denied</html>"):
            with self.assertRaises(pledges.NseRefused):
                session.text("https://x/f.xml")
        with patch.object(pledges.NseSession, "_get", return_value=NEW_XML.encode()):
            self.assertEqual(session.text("https://x/f.xml"), NEW_XML)

    def test_empty_lists_for_everyone_are_not_checks(self):
        from src import database
        nse = FakeNse()
        result = self.refresh(["A.NS", "B.NS", "C.NS", "D.NS"], nse)
        self.assertTrue(result["stopped"])
        self.assertEqual(nse.asked, ["A", "B", "C"])
        self.assertEqual(database.pledge_checks(self.db), {})

    def test_empty_lists_beside_a_real_one_are_checks(self):
        from src import database
        nse = FakeNse({"D": [row("30-SEP-2026")]})
        self.refresh(["D.NS", "A.NS", "B.NS", "C.NS"], nse)
        self.assertTrue({"A.NS", "B.NS", "C.NS"} <= set(database.pledge_checks(self.db)))

    def test_empty_list_for_a_stock_that_had_filings_is_a_refusal(self):
        from src import database
        self.store("A.NS", date(2026, 6, 30), "2026-07-25T16:30:00")
        result = self.refresh(["A.NS"], FakeNse())
        self.assertIn("A.NS", result["failed"])
        self.assertEqual(database.pledge_checks(self.db), {})

    def test_waiting_for_a_new_quarter_asks_weekly(self):
        self.store("A.NS", QUARTER, "2026-12-25T19:48:00")
        nse = FakeNse({"A": [row("30-SEP-2026")]})
        for day in range(4, 21):  # 4 to 20 January
            self.refresh(["A.NS"], nse, date(2027, 1, day))
        self.assertEqual(len(nse.asked), 3)  # 4, 12 and 20 January

    def test_new_quarter_is_read_when_it_appears(self):
        from src import database
        self.store("A.NS", QUARTER, "2026-12-25T19:48:00")
        self.refresh(["A.NS"], FakeNse({"A": [row("30-SEP-2026")]}), date(2027, 1, 4))
        result = self.refresh(["A.NS"], FakeNse({"A": [row("31-DEC-2026"), row("30-SEP-2026")]}), date(2027, 1, 12))
        self.assertEqual(result["read"], 1)
        self.assertIn(date(2026, 12, 31), database.stored_quarters("A.NS", self.db))

    def test_corrected_filing_is_read_again(self):
        from src import database
        self.store("A.NS", QUARTER, "2026-10-22T16:30:00", pledged=1)
        fixed = {**row("30-SEP-2026"), "broadcastDate": "10-NOV-2026 16:20:31"}
        result = self.refresh(["A.NS"], FakeNse({"A": [fixed]}))
        self.assertEqual(result["read"], 1)
        self.assertEqual(database.latest_pledges(self.db)["pledged_shares"].iloc[0], 7700000)

    def test_uncorrected_filing_is_not_read_again(self):
        self.store("A.NS", QUARTER, "2026-10-22T16:30:00", pledged=1)
        for sent in ("21-OCT-2026 14:13:35", None, "soon"):
            nse = FakeNse({"A": [{**row("30-SEP-2026"), "broadcastDate": sent}]})
            self.refresh(["A.NS"], nse, date(2026, 12, 25))
            self.assertEqual(nse.read, [])

    def test_looking_for_corrections_is_spread_out_oldest_first(self):
        count = pledges.CORRECTION_CHECKS + 5
        symbols = [f"S{i}.NS" for i in range(count)]
        for i, symbol in enumerate(symbols):
            self.store(symbol, QUARTER, f"2026-10-{25 if i < 5 else 24}T16:30:00")
        nse = FakeNse({s[:-3]: [row("30-SEP-2026")] for s in symbols})
        self.refresh(symbols, nse)
        self.assertEqual(sorted(nse.asked), sorted(s[:-3] for s in symbols[5:]))
        self.refresh(symbols, nse)
        self.assertEqual(sorted(nse.asked), sorted(s[:-3] for s in symbols))
