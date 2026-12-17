import argparse
import inspect
import unittest
from unittest import mock
import urllib.error
import urllib.request

from price_service import build, http
from price_service.__main__ import _iso_date
from price_service.model import GOLD_OFFSET_DAYS


class AcceptChangeArgumentTest(unittest.TestCase):
    def test_only_strict_iso_dates_are_accepted(self):
        self.assertEqual(_iso_date("2026-12-15").isoformat(), "2026-12-15")
        for bad in ("2026-13-01", "15.12.2026", "2026-12-15; rm -rf /", "", "2026-1-5"):
            with self.subTest(bad=bad), self.assertRaises(argparse.ArgumentTypeError):
                _iso_date(bad)


class GoldOffsetTest(unittest.TestCase):
    def test_update_and_backfill_share_one_constant(self):
        for function in (build.update, build.backfill):
            default = inspect.signature(function).parameters["gold_offset_days"].default
            self.assertEqual(default, GOLD_OFFSET_DAYS)


class HttpTest(unittest.TestCase):
    def test_plain_http_is_refused(self):
        with self.assertRaises(http.SourceError):
            http.http_get("http://example.invalid/x")

    def test_redirect_to_non_https_is_refused(self):
        handler = http._HttpsOnlyRedirects()  # noqa: SLF001
        request = urllib.request.Request("https://example.invalid/a")
        with self.assertRaises(http.SourceError):
            handler.redirect_request(request, None, 302, "Found", {}, "http://example.invalid/b")

    def test_refused_redirect_is_not_retried(self):
        with (
            mock.patch.object(http._OPENER, "open", side_effect=http.SourceError("refused")) as opener,  # noqa: SLF001
            mock.patch.object(http.time, "sleep") as sleep,
            self.assertRaises(http.SourceError),
        ):
            http.http_get("https://example.invalid/x", attempts=3)
        self.assertEqual(opener.call_count, 1)
        sleep.assert_not_called()

    def test_network_errors_are_still_retried(self):
        with (
            mock.patch.object(http._OPENER, "open", side_effect=urllib.error.URLError("down")) as opener,  # noqa: SLF001
            mock.patch.object(http.time, "sleep"),
            self.assertRaises(http.SourceError),
        ):
            http.http_get("https://example.invalid/x", attempts=3)
        self.assertEqual(opener.call_count, 3)

    def test_redirect_to_https_is_followed(self):
        handler = http._HttpsOnlyRedirects()  # noqa: SLF001
        request = urllib.request.Request("https://example.invalid/a")
        followed = handler.redirect_request(request, None, 302, "Found", {}, "https://example.invalid/b")
        self.assertEqual(followed.full_url, "https://example.invalid/b")

    def test_read_limit_is_about_20_mb(self):
        self.assertEqual(http.MAX_RESPONSE_BYTES, 20 * 1024 * 1024)


if __name__ == "__main__":
    unittest.main()
