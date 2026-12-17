import json
import tempfile
import unittest
from pathlib import Path

from price_service import validate

from . import regenerate_fixtures
from .support import FIXTURES, SCHEMA_DIR


class ServiceFixturesTest(unittest.TestCase):
    def test_committed_fixtures_equal_the_generator_output(self):
        with tempfile.TemporaryDirectory() as tmp:
            regenerate_fixtures.build_all(Path(tmp))
            generated = {p.name: p.read_bytes() for p in Path(tmp).iterdir()}
        self.assertTrue(generated)
        for name, content in generated.items():
            self.assertEqual((FIXTURES / name).read_bytes(), content, f"{name} is stale: regenerate the fixtures")

    def test_valid_pair_passes_the_published_check(self):
        problems = validate.check_published(
            (FIXTURES / "latest_valid.json").read_bytes(),
            (FIXTURES / "history_daily_valid.json").read_bytes(),
            SCHEMA_DIR,
        )
        self.assertEqual(problems, [])

    def test_wrong_sha_fixture_is_detected(self):
        problems = validate.check_published(
            (FIXTURES / "latest_wrong_archive_sha.json").read_bytes(),
            (FIXTURES / "history_daily_valid.json").read_bytes(),
            SCHEMA_DIR,
        )
        self.assertIn("archive.sha256 does not match history/daily.json", problems)

    def test_schema_v2_and_bad_values_are_schema_errors(self):
        schema = validate.load_schema(SCHEMA_DIR, "latest.schema.json")
        for name in ("latest_schema_v2.json", "latest_missing_updated_at.json", "latest_bad_updated_at.json"):
            instance = json.loads((FIXTURES / name).read_text(encoding="utf-8"))
            self.assertTrue(validate.schema_errors(instance, schema), name)

    def test_test_archive_has_the_kk_5_5_shape(self):
        rows = json.loads((FIXTURES / "history_daily_valid.json").read_text(encoding="utf-8"))["rows"]
        dates = [r[0] for r in rows]
        self.assertIn("2018-06-14", dates)
        self.assertFalse([d for d in dates if "2018-06-14" < d < "2018-06-26"])


if __name__ == "__main__":
    unittest.main()
