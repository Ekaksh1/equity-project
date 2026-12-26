"""The 0-5 bank health score from quarterly results filed with NSE (src/bank_health.py)."""

import json
import tempfile
import unittest
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

import pandas as pd

from src import bank_health, database, pipeline, store, views
from src.bank_health import BankResults
from src.config import F_SCORE_NOT_APPLICABLE
from src.pledges import NseRefused
from tests.helpers import use_temp_store

SEP, JUN, MAR, LAST_SEP = date(2026, 9, 30), date(2026, 6, 30), date(2026, 3, 31), date(2025, 9, 30)
TODAY = date(2026, 12, 26)


def context(name: str, start: str, end: str) -> str:
    return (f'<xbrli:context id="{name}"><xbrli:entity></xbrli:entity><xbrli:period><xbrli:startDate>{start}</xbrli:startDate>'
            f"<xbrli:endDate>{end}</xbrli:endDate></xbrli:period></xbrli:context>")


def fact(tag: str, ctx: str, value: object) -> str:
    return f'<in-capmkt:{tag} contextRef="{ctx}" decimals="INF" unitRef="pure">{value}</in-capmkt:{tag}>'


def filing_xml(gross="0.0111", net="0.0037", cet1="0.1887", gross_amount="300", net_amount="75", profit="85", assets="10000",
               quarter=("2026-07-01", "2026-09-30"), year_to_date=("2026-04-01", "2026-09-30")) -> str:
    xml = context("OneD", *quarter)
    for tag, value in (("PercentageOfGrossNpa", gross), ("PercentageOfNpa", net), ("CET1Ratio", cet1),
                       ("GrossNonPerformingAssets", gross_amount), ("NonPerformingAssets", net_amount)):
        if value is not None:
            xml += fact(tag, "OneD", value)
    if year_to_date:
        xml += context("FourD", *year_to_date) + fact("ProfitLossForThePeriod", "OneD", 40)
        xml += fact("ProfitLossForThePeriod", "FourD", profit)
    else:
        xml += fact("ProfitLossForThePeriod", "OneD", profit)
    if assets is not None:
        xml += fact("Assets", "OneI", assets)
    return xml


def results(quarter=SEP, gross=0.0111, net=0.0037, covered=0.75, cet1=0.1887, profit_on_assets=0.017) -> BankResults:
    return BankResults(quarter, gross, net, covered, cet1, profit_on_assets)


class ReadFilingTests(unittest.TestCase):
    def test_reads_every_figure(self):
        r = bank_health.read_filing(filing_xml(), SEP)
        self.assertEqual((r.quarter, r.gross_bad, r.net_bad, r.covered, r.cet1), (SEP, 0.0111, 0.0037, 0.75, 0.1887))
        self.assertAlmostEqual(r.profit_on_assets, 85 * 2 / 10000)  # six months, scaled to a year

    def test_six_months_labelled_as_the_quarter(self):  # J&K Bank
        r = bank_health.read_filing(filing_xml(quarter=("2026-04-01", "2026-09-30"), year_to_date=None), SEP)
        self.assertAlmostEqual(r.profit_on_assets, 0.017)

    def test_full_year_profit_is_not_scaled(self):
        r = bank_health.read_filing(filing_xml(quarter=("2026-01-01", "2026-03-31"), year_to_date=("2025-04-01", "2026-03-31")), MAR)
        self.assertAlmostEqual(r.profit_on_assets, 0.0085)

    def test_profit_for_three_months_only_is_not_used_in_september(self):
        self.assertIsNone(bank_health.read_filing(filing_xml(year_to_date=None), SEP).profit_on_assets)

    def test_no_balance_sheet_means_no_profit_on_assets(self):
        r = bank_health.read_filing(filing_xml(assets=None, quarter=("2026-04-01", "2026-06-30"), year_to_date=None), JUN)
        self.assertIsNone(r.profit_on_assets)
        self.assertEqual(r.gross_bad, 0.0111)

    def test_a_percentage_filed_as_a_whole_number_is_not_believed(self):
        r = bank_health.read_filing(filing_xml(gross="1.11", net="0.37", cet1="18.87"), SEP)
        self.assertEqual((r.gross_bad, r.net_bad, r.cet1), (None, None, None))

    def test_net_above_gross_is_not_believed(self):
        r = bank_health.read_filing(filing_xml(net="0.37", net_amount="400"), SEP)
        self.assertEqual((r.gross_bad, r.net_bad, r.covered), (0.0111, None, None))

    def test_figures_for_another_quarter_are_unreadable(self):
        self.assertIsNone(bank_health.read_filing(filing_xml(), JUN))

    def test_a_filing_without_bank_figures_is_unreadable(self):
        self.assertIsNone(bank_health.read_filing(filing_xml(gross=None, net=None, cet1=None, gross_amount=None, net_amount=None), SEP))


class ScoreTests(unittest.TestCase):
    def outcome(self, *rows, today=TODAY):
        return bank_health.assess(list(rows), today)

    def checks(self, *rows):
        return [result for _, result, _ in self.outcome(*rows).checks]

    def test_a_healthy_bank_passes_all_five(self):
        health = self.outcome(results(), results(LAST_SEP, gross=0.0124))
        self.assertEqual((health.score, health.quarter), (5, SEP))
        self.assertEqual([name for name, _, _ in health.checks], [
            "Falling bad loans", "Low bad loans after provisions", "Bad loans provided for", "Profit on assets", "Core capital"])
        self.assertEqual(health.checks[0][2], "1.11% of loans, was 1.24% a year ago")

    def test_cutoffs_are_inclusive(self):
        self.assertEqual(self.checks(results(net=0.005, covered=0.7, profit_on_assets=0.01, cet1=0.12), results(LAST_SEP, gross=0.02)), ["pass"] * 5)

    def test_just_outside_the_cutoffs_fails(self):
        self.assertEqual(self.checks(results(net=0.0051, covered=0.699, profit_on_assets=0.0099, cet1=0.1199), results(LAST_SEP, gross=0.0111)),
                         ["fail"] * 5)

    def test_no_year_ago_quarter_is_not_known_rather_than_a_fail(self):
        health = self.outcome(results(), results(JUN, gross=0.02))
        self.assertEqual(health.checks[0][1], "unknown")
        self.assertEqual(health.score, 4)

    def test_june_results_use_the_march_profit_on_assets(self):
        health = self.outcome(results(JUN, profit_on_assets=None), results(MAR, profit_on_assets=0.0169))
        self.assertEqual(health.checks[3], ("Profit on assets", "pass", "1.69% a year (Mar 2026)"))

    def test_too_few_known_checks_give_no_score(self):
        health = self.outcome(results(cet1=None))  # and no year-ago quarter: three known
        self.assertIsNone(health.score)
        self.assertEqual(len(health.checks), 5)

    def test_old_results_or_none_give_nothing(self):
        self.assertIsNone(self.outcome(results(date(2025, 9, 30))))
        self.assertIsNone(self.outcome())


def row(quarter: str, published: str, revised: str | None = None, kind: str = "Standalone", url: str = "") -> dict:
    return {"qe_Date": quarter, "consolidated": kind, "xbrl": url or f"{quarter}|{revised or published}.xml",
            "broadcast_Date": None if revised else published, "revised_Date": revised, "creation_Date": published}


ROWS = [row("30-SEP-2026", "17-Oct-2026 17:46:30"), row("30-JUN-2026", "18-Jul-2026 17:00:00"),
        row("31-MAR-2026", "18-Apr-2026 17:00:00"), row("30-SEP-2025", "18-Oct-2025 17:00:00")]


class FakeNse:
    def __init__(self, rows=None, lists=None, texts=None):
        self.rows, self.lists, self.texts = ROWS if rows is None else rows, lists or {}, texts or {}
        self.asked, self.read = [], []

    def filings(self, symbol):
        self.asked.append(symbol)
        answer = self.lists.get(symbol, self.rows)
        if isinstance(answer, Exception):
            raise answer
        return answer

    def text(self, url):
        self.read.append(url)
        answer = self.texts.get("*", self.texts.get(url))
        if isinstance(answer, Exception):
            raise answer
        if answer is not None:
            return answer
        end = datetime.strptime(url.split("|")[0], "%d-%b-%Y").date()
        start = date(end.year if end.month > 3 else end.year - 1, 4, 1)
        return filing_xml(quarter=(start.isoformat(), end.isoformat()), year_to_date=None,
                          assets="10000" if end.month in (3, 9) else None)


class RefreshTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.db = Path(tmp.name) / "history.db"
        p = patch.object(bank_health, "_pause", lambda: None)
        p.start()
        self.addCleanup(p.stop)

    def refresh(self, nse, symbols=("A.NS",), today=TODAY):
        return bank_health.refresh(list(symbols), today, session=nse, db_path=self.db)

    def quarters(self, symbol="A.NS"):
        return [r.quarter for r in database.bank_results(self.db).get(symbol, [])]

    def test_reads_the_newest_quarter_and_the_year_ago_one(self):
        self.assertEqual(self.refresh(FakeNse())["read"], 2)
        self.assertEqual(self.quarters(), [SEP, LAST_SEP])
        self.assertEqual(database.bank_results(self.db)["A.NS"][0], bank_health.read_filing(FakeNse().text("30-SEP-2026|"), SEP))

    def test_june_results_also_read_the_march_balance_sheet(self):
        self.refresh(FakeNse(ROWS[1:]), today=date(2026, 8, 1))
        self.assertEqual(self.quarters(), [JUN, MAR])

    def test_not_asked_again_until_due_then_weekly(self):
        self.refresh(FakeNse())
        for today, asked in ((date(2026, 12, 28), []), (date(2027, 1, 10), ["A"]), (date(2027, 1, 12), []), (date(2027, 1, 18), ["A"])):
            nse = FakeNse()
            self.refresh(nse, today=today)
            self.assertEqual(nse.asked, asked, today)
            self.assertEqual(nse.read, [])  # nothing new to read

    def test_a_revision_is_read_again_but_an_unchanged_filing_is_not(self):
        self.refresh(FakeNse())
        nse = FakeNse([row("30-SEP-2026", "01-Jan-2099 10:00:00", revised="01-JAN-2099 10:00:00"), *ROWS])
        self.refresh(nse, today=date(2027, 1, 30))
        self.assertEqual(nse.read, ["30-SEP-2026|01-JAN-2099 10:00:00.xml"])

    def test_the_newest_revision_is_the_one_read(self):
        nse = FakeNse([*ROWS, row("30-SEP-2026", "04-Dec-2026 16:05:25", revised="04-DEC-2026 16:05:24")])
        self.refresh(nse)
        self.assertEqual(nse.read[0], "30-SEP-2026|04-DEC-2026 16:05:24.xml")

    def test_consolidated_rows_and_rows_without_a_file_are_left_out(self):
        nse = FakeNse([row("30-SEP-2026", "17-Oct-2026 17:46:30", kind="Consolidated"),
                       row("30-SEP-2026", "17-Oct-2026 17:46:30", url="https://nsearchives.nseindia.in/null"), *ROWS[1:]])
        self.refresh(nse)
        self.assertEqual(self.quarters(), [JUN, MAR])

    def test_three_refusals_in_a_row_stop(self):
        nse = FakeNse(lists={s: NseRefused("down") for s in "ABCD"})
        result = self.refresh(nse, ["A.NS", "B.NS", "C.NS", "D.NS"])
        self.assertTrue(result["stopped"])
        self.assertEqual(nse.asked, ["A", "B", "C"])

    def test_a_dead_file_server_also_stops(self):
        nse = FakeNse(texts={"*": NseRefused("down")})
        self.assertTrue(self.refresh(nse, ["A.NS", "B.NS", "C.NS", "D.NS"])["stopped"])
        self.assertEqual((len(nse.asked), len(nse.read)), (3, 3))

    def test_a_refused_or_empty_answer_is_asked_again_next_run(self):
        for answer in (NseRefused("down"), []):
            self.refresh(FakeNse(lists={"A": answer}))
            nse = FakeNse(lists={"A": answer})
            self.refresh(nse)
            self.assertEqual(nse.asked, ["A"])

    def test_an_unreadable_filing_is_reported_and_waits_a_week(self):
        result = self.refresh(FakeNse(texts={"*": "<in-capmkt:X/>"}))
        self.assertIn("A.NS", result["failed"])
        nse = FakeNse()
        self.refresh(nse)
        self.assertEqual(nse.asked, [])
        self.refresh(nse, today=date(2027, 1, 3))
        self.assertEqual(self.quarters(), [SEP, LAST_SEP])

    def test_only_nse_symbols(self):
        nse = FakeNse()
        self.refresh(nse, ["A.BO", "J&KBANK.NS"])
        self.assertEqual(nse.asked, ["J&KBANK"])


class SessionTests(unittest.TestCase):
    def session(self, body: bytes) -> bank_health.ResultsSession:
        s = bank_health.ResultsSession.__new__(bank_health.ResultsSession)
        s._get = lambda url: body
        return s

    def test_address_encodes_the_symbol(self):
        self.assertIn("symbol=J%26KBANK", bank_health.ResultsSession.filings_url("J&KBANK"))

    def test_reads_the_rows(self):
        self.assertEqual(self.session(b'{"data": [{"a": 1}]}').filings("A"), [{"a": 1}])

    def test_pages_and_errors_are_refusals(self):
        for body in (b"<html>blocked</html>", b'{"error": 1}', b"[]"):
            with self.assertRaises(NseRefused):
                self.session(body).filings("A")
        with self.assertRaises(NseRefused):
            self.session(b"<html>blocked</html>").text("x")


class ScanTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        use_temp_store(self, Path(tmp.name))
        store.write_stocks(pd.DataFrame({
            "symbol": ["HDFCBANK.NS", "BAJFINANCE.NS", "TCS.NS"],
            "industry": ["Banks - Regional", "Credit Services", "IT Services"], "current_price": [1.0, 2.0, 3.0]}))

    def scan(self, side_effect):
        with patch.object(bank_health, "refresh", side_effect=side_effect) as refresh:
            count = pipeline.scan_bank_health()
        return count, refresh

    def test_only_banks_are_asked_about_and_scored(self):
        recent = pd.Timestamp.today().date().replace(day=1)

        def read(symbols, today, **kwargs):
            database.save_bank_results("HDFCBANK.NS", results(recent))
            return {"read": 1, "failed": {}, "stopped": False}
        count, refresh = self.scan(read)
        self.assertEqual((count, refresh.call_args.args[0]), (1, ["HDFCBANK.NS"]))
        df = store.read_stocks().set_index("symbol")
        self.assertEqual(df.loc["HDFCBANK.NS", "Bank health"], 4)
        self.assertEqual(len(json.loads(df.loc["HDFCBANK.NS", "Bank Details"])), 5)
        self.assertTrue(pd.isna(df.loc["BAJFINANCE.NS", "Bank health"]))

    def test_nse_trouble_never_fails_the_run(self):
        count, _ = self.scan(RuntimeError("no network"))
        self.assertEqual(count, 0)
        self.assertIn("Bank health", store.read_stocks().columns)

    def test_clearing_results_keeps_the_filings(self):
        database.save_bank_results("HDFCBANK.NS", results())
        store.clear()
        self.assertIn("HDFCBANK.NS", database.bank_results())


class WordingTests(unittest.TestCase):
    def bank(self, score=4.0, **extra) -> pd.Series:
        checks = [["Falling bad loans", "pass", "1.11% of loans, was 1.24% a year ago"], ["Low bad loans after provisions", "pass", "0.37% of loans"],
                  ["Bad loans provided for", "fail", "66.9% of bad loans"], ["Profit on assets", "pass", "1.69% a year"], ["Core capital", "pass", "18.9%"]]
        return pd.Series({"symbol": "HDFCBANK.NS", "industry": "Banks - Regional", "F-Score": None, "F-Score Status": F_SCORE_NOT_APPLICABLE,
                          "Bank health": score, "Bank results quarter": "2026-09-30", "Bank Details": json.dumps(checks), "breakout": False, **extra})

    def test_table_and_verdict(self):
        self.assertEqual(views.table_label(self.bank()), "Bank health 4/5")
        self.assertEqual(views.verdict(self.bank()), "Bank health: 4 of 5 checks pass (Sep 2026 results). No breakout.")

    def test_unknown_checks_are_mentioned(self):
        checks = json.loads(self.bank()["Bank Details"])
        checks[0][1] = "unknown"
        self.assertEqual(views.verdict(self.bank(3.0, **{"Bank Details": json.dumps(checks)})),
                         "Bank health: 3 of 5 checks pass, 1 not known (Sep 2026 results). No breakout.")

    def test_without_a_score_the_old_words_stay(self):
        for stock in (self.bank(None), self.bank().drop(["Bank health", "Bank results quarter", "Bank Details"])):
            self.assertEqual(views.table_label(stock), "Not scored (bank, insurer or lender)")
            self.assertEqual(views.verdict(stock), "Bank, insurer or lender: F-Score not used.")

    def test_checks_for_the_panel(self):
        self.assertEqual(views.bank_rows(self.bank())[2], ("Bad loans provided for", "fail", "66.9% of bad loans"))
        self.assertEqual(views.bank_rows(pd.Series({"Bank Details": "not json"})), [])
        self.assertEqual(views.bank_rows(pd.Series({"symbol": "TCS.NS"})), [])

    def test_a_bank_is_never_a_main_pick(self):
        self.assertFalse(views.main_pick(self.bank(5.0, value=True, near_high=True).to_frame().T).iloc[0])


if __name__ == "__main__":
    unittest.main()
