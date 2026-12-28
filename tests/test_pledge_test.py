"""Tests for the pledge warning backtest: past filings and monthly baskets of pledged stocks."""

import json
import tempfile
import unittest
from datetime import date
from pathlib import Path

import pandas as pd

from src import backtest, lowvol, pledge_test
from src.pledges import NseRefused

FIXTURES = Path(__file__).parent / "fixtures"
NEW = (FIXTURES / "shp_new.xml").read_text(encoding="utf-8")  # 7700000 of 974234554 pledged


def filing_row(quarter: str, broadcast: str, xbrl: str = "https://x/a.xml", submission: str = "") -> dict:
    return {"date": quarter, "broadcastDate": broadcast, "submissionDate": submission, "xbrl": xbrl}


class FakeSession:
    def __init__(self, filings: dict, refuse: tuple = ()):
        self._filings, self._refuse, self.asked = filings, refuse, []

    def filings(self, nse_symbol):
        self.asked.append(nse_symbol)
        if nse_symbol in self._refuse:
            raise NseRefused("refused")
        return self._filings.get(nse_symbol, [])

    def text(self, url):
        return NEW


class TestPublicDate(unittest.TestCase):
    def test_uses_submission_date_the_original_filing_day(self):
        # a correction keeps the first submission date but gets a later broadcast date
        row = filing_row("30-SEP-2018", "20-JUN-2023 10:00:00", submission="15-OCT-2018")
        self.assertEqual(pledge_test.public_date(row), date(2018, 10, 15))

    def test_falls_back_to_broadcast_date(self):
        self.assertEqual(pledge_test.public_date(filing_row("30-SEP-2022", "12-OCT-2022 18:48:24")), date(2022, 10, 12))

    def test_marks_corrected_filings(self):
        self.assertTrue(pledge_test.corrected(filing_row("30-SEP-2018", "20-JUN-2023 10:00:00", submission="15-OCT-2018")))
        self.assertFalse(pledge_test.corrected(filing_row("30-SEP-2022", "16-OCT-2022 10:00:00", submission="15-OCT-2022")))

    def test_none_when_neither_reads(self):
        self.assertIsNone(pledge_test.public_date(filing_row("30-SEP-2022", "soon")))


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "pledge_history.json"

    def test_stores_every_filing_with_its_public_date(self):
        session = FakeSession({"AAA": [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00"),
                                       filing_row("30-JUN-2022", "15-JUL-2022 10:00:00")]})
        result = pledge_test.download(["AAA.NS"], session=session, path=self.path, pause=False)
        self.assertEqual(result["read"], 2)
        saved = json.loads(self.path.read_text(encoding="utf-8"))["symbols"]["AAA.NS"]
        self.assertEqual({f["public"] for f in saved}, {"2022-10-12", "2022-07-15"})
        self.assertEqual(saved[0]["pledged"], 7700000)

    def test_resumes_without_asking_again(self):
        session = FakeSession({"AAA": [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]})
        pledge_test.download(["AAA.NS"], session=session, path=self.path, pause=False)
        again = FakeSession({})
        pledge_test.download(["AAA.NS", "BBB.NS"], session=again, path=self.path, pause=False)
        self.assertEqual(again.asked, ["BBB"])

    def test_skips_non_nse_and_filings_without_xml(self):
        session = FakeSession({"AAA": [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00", xbrl="-")]})
        pledge_test.download(["AAA.NS", "MSFT"], session=session, path=self.path, pause=False)
        self.assertEqual(session.asked, ["AAA"])
        self.assertEqual(json.loads(self.path.read_text(encoding="utf-8"))["symbols"]["AAA.NS"], [])

    def test_stops_after_refusals_and_keeps_what_it_read(self):
        session = FakeSession({"AAA": [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]},
                              refuse=("B1", "B2", "B3"))
        result = pledge_test.download(["AAA.NS", "B1.NS", "B2.NS", "B3.NS", "C.NS"], session=session,
                                      path=self.path, pause=False)
        self.assertTrue(result["stopped"])
        self.assertNotIn("C", session.asked)
        symbols = json.loads(self.path.read_text(encoding="utf-8"))["symbols"]
        self.assertIn("AAA.NS", symbols)
        self.assertNotIn("B1.NS", symbols)  # refused stocks are tried again next time

    def test_file_host_refusing_counts_too(self):
        class FileRefused(FakeSession):
            def text(self, url):
                raise NseRefused("file host refused")
        rows = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]
        session = FileRefused({s: rows for s in ("A", "B", "C", "D")})
        result = pledge_test.download(["A.NS", "B.NS", "C.NS", "D.NS"], session=session, path=self.path, pause=False)
        self.assertTrue(result["stopped"])
        self.assertNotIn("D", session.asked)

    def test_a_missing_file_skips_that_filing_only(self):
        class OneGone(FakeSession):
            def text(self, url):
                if url.endswith("gone.xml"):
                    raise NseRefused("HTTPError: HTTP Error 404: Not Found")
                return NEW
        rows = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00"),
                filing_row("30-JUN-2018", "15-JUL-2018 10:00:00", xbrl="https://x/gone.xml")]
        result = pledge_test.download(["AAA.NS"], session=OneGone({"AAA": rows}), path=self.path, pause=False)
        self.assertEqual(result["missing_files"], 1)
        self.assertEqual(len(pledge_test.read_history(self.path)["AAA.NS"]), 1)

    def test_update_reads_only_new_quarters(self):
        old = [filing_row("30-JUN-2022", "15-JUL-2022 10:00:00", xbrl="https://x/jun.xml")]
        pledge_test.download(["AAA.NS"], session=FakeSession({"AAA": old}), path=self.path, pause=False)

        class Counting(FakeSession):
            files = []
            def text(self, url):
                self.files.append(url)
                return NEW
        new = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00", xbrl="https://x/sep.xml")] + old
        session = Counting({"AAA": new})
        result = pledge_test.download(["AAA.NS"], session=session, path=self.path, pause=False, update=True)
        self.assertEqual(session.files, ["https://x/sep.xml"])
        self.assertEqual(result["read"], 1)
        quarters = sorted(r["quarter"] for r in pledge_test.read_history(self.path)["AAA.NS"])
        self.assertEqual(quarters, ["2022-06-30", "2022-09-30"])

    def test_without_update_stored_stocks_are_not_asked(self):
        pledge_test.download(["AAA.NS"], session=FakeSession({}), path=self.path, pause=False)
        again = FakeSession({})
        pledge_test.download(["AAA.NS"], session=again, path=self.path, pause=False)
        self.assertEqual(again.asked, [])


class TestRetry(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / "pledge_history.json"
        self.waits = []

    def test_a_dropped_connection_is_tried_again(self):
        class Flaky(FakeSession):
            fails = 2
            def text(self, url):
                if self.fails:
                    self.fails -= 1
                    raise NseRefused("URLError: <urlopen error [Errno 11001] getaddrinfo failed>")
                return NEW
        rows = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]
        result = pledge_test.download(["AAA.NS"], session=Flaky({"AAA": rows}), path=self.path, pause=False,
                                      wait=self.waits.append)
        self.assertEqual(result["read"], 1)
        self.assertEqual(len(self.waits), 2)
        self.assertLess(self.waits[0], self.waits[1])  # waits longer each time

    def test_a_dropped_list_is_tried_again(self):
        class FlakyList(FakeSession):
            fails = 1
            def filings(self, nse_symbol):
                if self.fails:
                    self.fails -= 1
                    raise NseRefused("ConnectionResetError: [WinError 10054] closed by the remote host")
                return super().filings(nse_symbol)
        rows = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]
        result = pledge_test.download(["AAA.NS"], session=FlakyList({"AAA": rows}), path=self.path, pause=False,
                                      wait=self.waits.append)
        self.assertEqual(result["read"], 1)

    def test_gives_up_after_the_last_try(self):
        class Down(FakeSession):
            def filings(self, nse_symbol):
                raise NseRefused("URLError: <urlopen error [WinError 10013] socket forbidden>")
        result = pledge_test.download(["AAA.NS"], session=Down({}), path=self.path, pause=False,
                                      wait=self.waits.append)
        self.assertIn("AAA.NS", result["failed"])
        self.assertEqual(len(self.waits), len(pledge_test.RETRY_WAITS))

    def test_an_answer_that_is_not_a_filing_is_not_retried(self):
        class NotAFiling(FakeSession):
            def text(self, url):
                raise NseRefused("NSE did not answer with a filing")
        rows = [filing_row("30-SEP-2022", "12-OCT-2022 10:00:00")]
        pledge_test.download(["AAA.NS"], session=NotAFiling({"AAA": rows}), path=self.path, pause=False,
                             wait=self.waits.append)
        self.assertEqual(self.waits, [])


def prices(symbols, start="2019-01-01", days=300, volume=1e7):
    index = pd.bdate_range(start, periods=days)
    return {s: pd.DataFrame({"Open": 100.0, "High": 101.0, "Low": 99.0, "Close": 100.0, "Volume": volume},
                            index=index) for s in symbols}


def record(quarter, public, promoter, pledged):
    return {"quarter": quarter, "public": public, "promoter": promoter, "pledged": pledged, "kind": "pledged"}


class TestBaskets(unittest.TestCase):
    def test_holds_stocks_at_or_above_the_warning_once_public(self):
        history = {"HIGH": [record("2019-03-31", "2019-04-20", 100, 30)],
                   "LOW": [record("2019-03-31", "2019-04-20", 100, 10)]}
        baskets = pledge_test.pledged_baskets(prices(["HIGH", "LOW"]), history, volume_floor=0)
        march = [d for d in baskets if d.month == 3 and d.year == 2019]
        april = [d for d in baskets if d.month == 4 and d.year == 2019][0]
        self.assertFalse(march)  # nothing public yet
        self.assertEqual(baskets[april], ["HIGH"])

    def test_newest_public_filing_wins(self):
        history = {"A": [record("2019-03-31", "2019-04-20", 100, 30), record("2019-06-30", "2019-07-20", 100, 0)]}
        baskets = pledge_test.pledged_baskets(prices(["A"]), history, volume_floor=0)
        self.assertEqual([d.month for d in baskets if d.year == 2019], [4, 5, 6])

    def test_old_filings_stop_counting(self):
        history = {"A": [record("2019-01-31", "2019-02-10", 100, 30)]}
        baskets = pledge_test.pledged_baskets(prices(["A"], days=400), history, volume_floor=0)
        self.assertTrue(baskets)
        self.assertLessEqual(max(baskets), pd.Timestamp("2020-01-31"))

    def test_skips_thin_stocks_and_no_promoter(self):
        history = {"A": [record("2019-03-31", "2019-04-20", 100, 30)],
                   "Z": [record("2019-03-31", "2019-04-20", 0, 0)]}
        self.assertEqual(pledge_test.pledged_baskets(prices(["A", "Z"], volume=1), history, volume_floor=1e6), {})


class TestRow(unittest.TestCase):
    def test_row_counts_basket_sizes_and_carries_a_note(self):
        history = {"A": [record("2019-03-31", "2019-04-20", 100, 30)], "B": [record("2019-03-31", "2019-04-20", 100, 5)]}
        stocks = prices(["A", "B"])
        nifty = prices(["N"])["N"]
        settings = backtest.Settings(volume_floor=0, lower_window=20, upper_window=50)
        average = backtest.AverageStock(stocks, 0)
        row = pledge_test.test(stocks, nifty, pd.Timestamp("2019-01-01"), pd.Timestamp("2019-12-31"),
                               settings, average, history)
        self.assertEqual(row["key"], pledge_test.KEY)
        self.assertGreater(row["summary"]["trades"], 0)
        self.assertEqual(row["summary"]["most_stocks"], 1)
        self.assertIn("25%", row["note"])
        self.assertEqual(row["summary"]["corrected_filings"], 0)
        self.assertIn("corrected", row["note"])
        self.assertIn("basket_worst_fall", row["summary"])
        self.assertIn("worst fall", row["note"])


class TestLowvolBaskets(unittest.TestCase):
    def test_basket_trades_uses_given_baskets(self):
        stocks = prices(["A", "B"])
        nifty = prices(["N"])["N"]
        settings = backtest.Settings(volume_floor=0, lower_window=20, upper_window=50)
        day = pd.Timestamp("2019-04-30")
        rows = lowvol.basket_trades(stocks, nifty, pd.Timestamp("2019-01-01"), pd.Timestamp("2019-12-31"),
                                    settings, baskets={day: ["B"]})
        self.assertEqual({r["symbol"] for r in rows}, {"B"})


if __name__ == "__main__":
    unittest.main()
