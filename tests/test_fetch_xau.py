import datetime as dt
import unittest
from decimal import Decimal

from price_service import fetch_xau

from .support import SOURCES, FakeHttp

DAY = dt.date(2026, 12, 16)


class FetchXauTest(unittest.TestCase):
    def fixture_http(self) -> FakeHttp:
        http = FakeHttp()
        http.routes[fetch_xau.CDN_URL.format(date="2026-12-16", name="xau")] = (
            SOURCES / "xau_2026-12-16.json"
        ).read_bytes()
        http.routes[fetch_xau.CDN_URL.format(date="2026-12-16", name="usd")] = (
            SOURCES / "usd_2026-12-16.json"
        ).read_bytes()
        return http

    def test_reads_exact_decimals(self):
        result = fetch_xau.fetch_day(self.fixture_http(), DAY)
        self.assertEqual(result.xau_usd, Decimal("3656.78445047"))
        self.assertEqual(result.usd_try, Decimal("51.2760"))

    def test_falls_back_to_pages_dev(self):
        http = FakeHttp()
        http.add_xau(DAY, "3656.78445047", "51.2760", fallback_only=True)
        result = fetch_xau.fetch_day(http, DAY)
        self.assertEqual(result.xau_usd, Decimal("3656.78445047"))
        self.assertTrue(any("cdn.jsdelivr.net" in url for url in http.requests))
        self.assertTrue(any("currency-api.pages.dev" in url for url in http.requests))

    def test_unavailable_returns_none(self):
        self.assertIsNone(fetch_xau.fetch_day(FakeHttp(), DAY))

    def test_wrong_day_in_file_is_treated_as_unavailable(self):
        http = FakeHttp()
        http.add_xau(dt.date(2026, 12, 15), "3600.5", "51.2")
        http.routes[fetch_xau.CDN_URL.format(date="2026-12-16", name="xau")] = http.routes[
            fetch_xau.CDN_URL.format(date="2026-12-15", name="xau")
        ]
        self.assertIsNone(fetch_xau.fetch_day(http, DAY))

    def test_malformed_or_missing_numbers_return_none(self):
        http = FakeHttp()
        http.routes[fetch_xau.CDN_URL.format(date="2026-12-16", name="xau")] = b"{broken"
        http.routes[fetch_xau.CDN_URL.format(date="2026-12-16", name="usd")] = b'{"usd": {}}'
        self.assertIsNone(fetch_xau.fetch_day(http, DAY))


if __name__ == "__main__":
    unittest.main()
