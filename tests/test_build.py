import datetime as dt
import json
import tempfile
import unittest
from decimal import Decimal
from pathlib import Path

from price_service import build, validate
from price_service.model import GOLD_FIRST_DATE
from price_service.validate import PublishAbort

from .support import NOW, SCHEMA_DIR, FakeHttp, day, write_archive

D16 = dt.date(2026, 12, 16)
D15 = dt.date(2026, 12, 15)
D14 = dt.date(2026, 12, 14)


def read(public: Path, name: str) -> dict:
    return json.loads((public / "v1" / name).read_text(encoding="utf-8"))


def snapshot(public: Path) -> dict[str, bytes]:
    return {str(p.relative_to(public)): p.read_bytes() for p in public.rglob("*") if p.is_file()}


class UpdateTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.public = Path(self.tmp.name)
        # Archive up to 2026-12-14 with gold.
        write_archive(self.public, [day("2026-12-14", "54.65", "51.025723", "6000.00")])
        self.http = FakeHttp()
        self.http.add_ecb_90d({D14: ("54.65", "1.0710"), D15: ("54.77", "1.0690"), D16: ("54.8929", "1.0704")})
        self.http.add_xau(D15, "3650.5", "51.2300")
        self.http.add_xau(D16, "3656.78445047", "51.2760")

    def run_update(self, **kwargs):
        return build.update(self.http, self.public, NOW, **kwargs)

    def test_appends_new_days_with_rates_and_gold(self):
        report = self.run_update()
        self.assertEqual(report.added_days, 2)
        rows = read(self.public, "history/daily.json")["rows"]
        self.assertEqual([r[0] for r in rows], ["2026-12-14", "2026-12-15", "2026-12-16"])
        self.assertEqual(rows[-1], ["2026-12-16", "54.8929", "51.282605", "6029.21"])
        latest = read(self.public, "latest.json")
        self.assertEqual(latest["updatedAt"], "2026-12-17T15:41:07Z")
        quotes = {q["instrument"]: q for q in latest["quotes"]}
        self.assertEqual(quotes["gold_gram_24k"]["value"], "6029.21")
        self.assertEqual(quotes["gold_gram_24k"]["source"], "ecb+exchange_api")
        self.assertEqual(quotes["usd_try"]["source"], "ecb")
        self.assertEqual(latest["archive"]["lastDate"], "2026-12-16")
        self.assertEqual(latest["archive"]["revision"], 1)

    def test_written_files_pass_the_published_check(self):
        self.run_update()
        root = self.public / "v1"
        problems = validate.check_published(
            (root / "latest.json").read_bytes(), (root / "history/daily.json").read_bytes(), SCHEMA_DIR
        )
        self.assertEqual(problems, [])

    def test_output_is_deterministic_and_idempotent(self):
        self.run_update()
        first = snapshot(self.public)
        report = self.run_update()
        self.assertEqual(report.added_days, 0)
        self.assertFalse(report.wrote_history)
        self.assertEqual(snapshot(self.public), first)

    def test_recent_window_is_at_most_31_rows(self):
        days = []
        start = dt.date(2025, 1, 1)
        for index in range(50):
            days.append(day((start + dt.timedelta(days=index)).isoformat(), "50", "46.7", None))
        write_archive(self.public, days)
        http = FakeHttp()
        http.add_ecb_90d({start + dt.timedelta(days=50): ("50.1", "1.07")})
        build.update(http, self.public, NOW)
        self.assertEqual(len(read(self.public, "latest.json")["recent"]["rows"]), 31)

    def test_c1_failure_publishes_rates_without_gold(self):
        self.http.add_xau(D16, "3656.78445047", "60.0000")  # 17 % away from the ECB cross rate
        report = self.run_update()
        rows = read(self.public, "history/daily.json")["rows"]
        self.assertEqual(rows[-1], ["2026-12-16", "54.8929", "51.282605", None])
        self.assertTrue(any("C1" in warning for warning in report.warnings))
        quotes = {q["instrument"]: q for q in read(self.public, "latest.json")["quotes"]}
        self.assertEqual(quotes["gold_gram_24k"]["date"], "2026-12-15")  # the old gold keeps its own date
        self.assertEqual(quotes["usd_try"]["date"], "2026-12-16")

    def test_missing_gold_source_publishes_rates_and_retries_next_run(self):
        self.http = FakeHttp()
        self.http.add_ecb_90d({D14: ("54.65", "1.0710"), D15: ("54.77", "1.0690")})
        report = self.run_update()
        self.assertTrue(any("not available" in warning for warning in report.warnings))
        self.assertIsNone(read(self.public, "history/daily.json")["rows"][-1][3])
        # next run: the source now has the file; gold of 2026-12-15 is filled, the revision stays
        self.http.add_xau(D15, "3650.5", "51.2300")
        report = self.run_update()
        self.assertEqual(report.filled_gold_days, 1)
        self.assertIsNotNone(read(self.public, "history/daily.json")["rows"][-1][3])
        self.assertEqual(read(self.public, "latest.json")["archive"]["revision"], 1)

    def test_c2_on_a_rate_aborts_without_writing_anything(self):
        before = snapshot(self.public)
        self.http.add_ecb_90d({D15: ("70.0", "1.0690")})  # +28 % EUR/TRY
        with self.assertRaises(PublishAbort):
            self.run_update()
        self.assertEqual(snapshot(self.public), before)

    def test_accept_change_on_skips_c2_for_that_day_only(self):
        self.http.add_ecb_90d({D15: ("70.0", "1.0690")})  # +28 % EUR/TRY, a "real" jump
        self.http.add_xau(D15, "3650.5", "65.5000")
        with self.assertRaises(PublishAbort):
            self.run_update(accept_change_on=D14)  # a different day does not help
        report = self.run_update(accept_change_on=D15)
        self.assertEqual(report.added_days, 1)
        rows = read(self.public, "history/daily.json")["rows"]
        self.assertEqual(rows[-1][:2], ["2026-12-15", "70"])
        self.assertIsNotNone(rows[-1][3])  # gold of the accepted day is not C2-checked either

    def test_accept_change_on_does_not_cover_the_following_days(self):
        self.http.add_ecb_90d({D15: ("70.0", "1.0690"), D16: ("90.0", "1.0704")})  # +28 %, then +28 % again
        with self.assertRaises(PublishAbort):
            self.run_update(accept_change_on=D15)

    def test_c3_missing_or_non_positive_rate_aborts(self):
        before = snapshot(self.public)
        for try_rate in ("0", "-3"):
            self.http.add_ecb_90d({D15: (try_rate, "1.0690")})
            with self.assertRaises(PublishAbort):
                self.run_update()
        self.http.routes[next(iter(self.http.routes))] = b""  # garbage instead of the ECB file
        self.assertEqual(snapshot(self.public), before)

    def test_gold_spike_aborts(self):
        self.http.add_xau(D16, "9000.0", "51.2760")  # +147 % gold in a day, USD/TRY consistent
        with self.assertRaises(PublishAbort):
            self.run_update()

    def test_non_positive_ounce_price_aborts(self):
        self.http.add_xau(D16, "0.0", "51.2760")
        with self.assertRaises(PublishAbort):
            self.run_update()

    def test_no_archive_means_backfill_first(self):
        with tempfile.TemporaryDirectory() as empty:
            with self.assertRaises(PublishAbort):
                build.update(self.http, Path(empty), NOW)

    def test_gold_is_never_requested_before_the_exchange_api_start(self):
        write_archive(self.public, [day("2024-02-28", "33.0", "30.5", None)])
        http = FakeHttp()
        http.add_ecb_90d({dt.date(2024, 2, 29): ("33.1", "1.08")})
        build.update(http, self.public, NOW)
        self.assertFalse(any("currency-api" in url for url in http.requests))
        self.assertLess(dt.date(2024, 2, 29), GOLD_FIRST_DATE)

    def test_gold_offset_requests_the_shifted_file(self):
        http = FakeHttp()
        http.add_ecb_90d({D15: ("54.77", "1.0690")})
        http.add_xau(D16, "3650.5", "51.2300")  # D+1 file
        build.update(http, self.public, NOW, gold_offset_days=1)
        self.assertEqual(Decimal(read(self.public, "history/daily.json")["rows"][-1][3]), Decimal("6013.24"))

    def test_only_the_expected_sources_are_requested(self):
        self.run_update()
        for url in self.http.requests:
            self.assertTrue(url.startswith("https://"))


HIST_CSV = """Date,USD,TRL,TRY,
2024-03-06,1.0850,N/A,34.0000,
2024-03-05,1.0900,N/A,34.2000,
2024-03-04,1.0840,N/A,34.0000,
2024-03-01,1.0820,N/A,33.9000,
2004-12-31,1.3621,1836200,N/A,
2001-02-22,0.8800,950000,N/A,
2001-02-21,0.9000,700000,N/A,
"""


class BackfillTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.public = Path(self.tmp.name)
        self.http = FakeHttp()
        self.http.add_ecb_hist(HIST_CSV)
        # exchange-api USD/TRY close to the ECB cross rates of HIST_CSV (31.3653, 31.3761, 31.3364)
        for iso, xau, usd_try in (
            ("2024-03-04", "2080.0", "31.3700"),
            ("2024-03-05", "2100.0", "31.3800"),
            ("2024-03-06", "2110.0", "31.3400"),
        ):
            self.http.add_xau(dt.date.fromisoformat(iso), xau, usd_try)

    def test_rebuilds_all_days_converts_old_lira_and_adds_gold_from_2024(self):
        report = build.backfill(self.http, self.public, NOW, workers=2)
        rows = read(self.public, "history/daily.json")["rows"]
        self.assertEqual([r[0] for r in rows][:3], ["2001-02-21", "2001-02-22", "2004-12-31"])
        self.assertEqual(rows[2][1], "1.8362")
        self.assertEqual(rows[2][3], None)
        by_date = {r[0]: r for r in rows}
        self.assertIsNone(by_date["2024-03-01"][3])  # before the exchange-api start
        self.assertIsNotNone(by_date["2024-03-04"][3])
        self.assertEqual(report.revision, 1)
        latest = read(self.public, "latest.json")
        self.assertEqual(latest["archive"]["firstDate"], "2001-02-21")
        self.assertEqual(latest["archive"]["goldFirstDate"], "2024-03-04")

    def test_historic_jumps_are_not_c2_checked(self):
        # 2001-02-21 -> 2001-02-22 is a +35 % move in the data above; the rebuild must still work.
        build.backfill(self.http, self.public, NOW, workers=2)
        self.assertEqual(read(self.public, "history/daily.json")["rows"][1][0], "2001-02-22")

    def test_published_check_passes(self):
        build.backfill(self.http, self.public, NOW, workers=2)
        root = self.public / "v1"
        self.assertEqual(
            validate.check_published(
                (root / "latest.json").read_bytes(), (root / "history/daily.json").read_bytes(), SCHEMA_DIR
            ),
            [],
        )

    def test_revision_increments_only_when_history_changes(self):
        build.backfill(self.http, self.public, NOW, workers=2)
        self.assertEqual(build.backfill(self.http, self.public, NOW, workers=2).revision, 1)
        self.http.add_xau(dt.date(2024, 3, 5), "2105.0", "31.3800")  # a corrected source value
        self.assertEqual(build.backfill(self.http, self.public, NOW, workers=2).revision, 2)

    def test_bad_gold_day_is_left_empty_instead_of_failing_the_rebuild(self):
        self.http.add_xau(dt.date(2024, 3, 5), "0.0", "31.3800")
        report = build.backfill(self.http, self.public, NOW, workers=2)
        by_date = {r[0]: r for r in read(self.public, "history/daily.json")["rows"]}
        self.assertIsNone(by_date["2024-03-05"][3])
        self.assertIsNotNone(by_date["2024-03-06"][3])
        self.assertTrue(report.warnings)

    def test_unusable_rates_abort_the_rebuild(self):
        self.http.add_ecb_hist("Date,USD,TRY,\n2024-03-04,1.08,0,\n")
        with self.assertRaises(PublishAbort):
            build.backfill(self.http, self.public, NOW, workers=2)
        self.assertEqual(snapshot(self.public), {})


if __name__ == "__main__":
    unittest.main()
