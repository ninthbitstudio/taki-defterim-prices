import datetime as dt
import unittest
from decimal import Decimal

from price_service import fetch_ecb
from price_service.fetch_ecb import EcbFormatError

from .support import SOURCES, FakeHttp, zip_bytes


class ParseXmlTest(unittest.TestCase):
    def test_parses_days_ascending_with_try_and_usd_only(self):
        days = fetch_ecb.parse_xml((SOURCES / "ecb_hist_90d_sample.xml").read_bytes())
        self.assertEqual([d.date for d in days], [dt.date(2026, 12, 14), dt.date(2026, 12, 15), dt.date(2026, 12, 16)])
        self.assertEqual(days[-1].eur_try, Decimal("54.8929"))
        self.assertEqual(days[-1].eur_usd, Decimal("1.0704"))

    def test_rejects_dtd_and_garbage(self):
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_xml(b'<!DOCTYPE x [<!ENTITY a "b">]><x/>')
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_xml(b"not xml")
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_xml(b"<root/>")

    def test_missing_currency_is_none(self):
        xml = (
            b'<Cube><Cube time="2026-12-16"><Cube currency="USD" rate="1.07"/></Cube></Cube>'
        )
        day = fetch_ecb.parse_xml(xml)[0]
        self.assertIsNone(day.eur_try)
        self.assertEqual(day.eur_usd, Decimal("1.07"))


class ParseHistoryTest(unittest.TestCase):
    def setUp(self):
        self.csv_text = (SOURCES / "ecb_hist_sample.csv").read_text(encoding="utf-8")
        self.days = {d.date: d for d in fetch_ecb.parse_hist_zip(zip_bytes(self.csv_text))}

    def test_old_lira_is_converted_to_new_lira(self):
        self.assertEqual(self.days[dt.date(2004, 12, 31)].eur_try, Decimal("1.8362"))
        self.assertEqual(self.days[dt.date(1999, 1, 4)].eur_try, Decimal("0.33"))

    def test_try_column_wins_after_2005(self):
        self.assertEqual(self.days[dt.date(2005, 1, 3)].eur_try, Decimal("1.8294"))
        self.assertEqual(self.days[dt.date(2026, 12, 16)].eur_try, Decimal("54.8929"))

    def test_sorted_ascending_and_na_is_none(self):
        self.assertEqual(list(self.days), sorted(self.days))
        days = fetch_ecb.parse_hist_zip(zip_bytes("Date,USD,TRY,\n2026-01-02,N/A,50,\n"))
        self.assertIsNone(days[0].eur_usd)

    def test_bad_inputs(self):
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_hist_zip(b"not a zip")
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_hist_zip(zip_bytes("Foo,Bar\n1,2\n"))
        with self.assertRaises(EcbFormatError):
            fetch_ecb.parse_hist_zip(zip_bytes("Date,USD,TRY\nnot-a-date,1,2\n"))


class FetchTest(unittest.TestCase):
    def test_recent_falls_back_to_daily_file(self):
        http = FakeHttp()
        http.routes[fetch_ecb.ECB_DAILY_URL] = (SOURCES / "ecb_hist_90d_sample.xml").read_bytes()
        days = fetch_ecb.fetch_recent(http)
        self.assertEqual(len(days), 3)
        self.assertEqual(http.requests, [fetch_ecb.ECB_90D_URL, fetch_ecb.ECB_DAILY_URL])

    def test_urls_are_https_ecb(self):
        for url in (fetch_ecb.ECB_DAILY_URL, fetch_ecb.ECB_90D_URL, fetch_ecb.ECB_HIST_ZIP_URL):
            self.assertTrue(url.startswith("https://www.ecb.europa.eu/"))


if __name__ == "__main__":
    unittest.main()
