import datetime as dt
import unittest
from decimal import Decimal

from price_service import derive, validate
from price_service.model import format_gold, format_rate, format_value
from price_service.validate import PublishAbort

D = dt.date(2026, 12, 16)


class DeriveTest(unittest.TestCase):
    def test_usd_try_cross_rate(self):
        self.assertEqual(derive.usd_try(Decimal("54.8929"), Decimal("1.0704")), Decimal("51.282605"))

    def test_gold_gram_from_ounce(self):
        self.assertEqual(derive.gold_gram_24k(Decimal("3656.78445047"), Decimal("51.282605")), Decimal("6029.21"))

    def test_gold_uses_half_even(self):
        # 31.1034768 x 2 = 62.2069536 -> published USD/TRY 1, XAU 62.2069536 gives exactly 2
        self.assertEqual(derive.gold_gram_24k(Decimal("62.2069536"), Decimal("1")), Decimal("2.00"))

    def test_formatting(self):
        self.assertEqual(format_rate(Decimal("54.892900")), "54.8929")
        self.assertEqual(format_rate(Decimal("35.000000")), "35")
        self.assertEqual(format_gold(Decimal("3000")), "3000.00")
        self.assertEqual(format_value("gold_gram_24k", Decimal("6029.2")), "6029.20")
        self.assertIsNone(format_value("usd_try", None))


class ChecksTest(unittest.TestCase):
    def test_c1_threshold_is_two_percent(self):
        ecb = Decimal("50")
        self.assertTrue(validate.c1_passes(Decimal("51"), ecb))  # exactly 2 %
        self.assertFalse(validate.c1_passes(Decimal("51.01"), ecb))
        self.assertTrue(validate.c1_passes(Decimal("49"), ecb))
        self.assertFalse(validate.c1_passes(Decimal("48.99"), ecb))
        self.assertFalse(validate.c1_passes(Decimal("0"), ecb))

    def test_c2_threshold_is_fifteen_percent(self):
        validate.check_change("x", Decimal("115"), Decimal("100"), D)  # exactly 15 %: fine
        validate.check_change("x", Decimal("85"), Decimal("100"), D)
        with self.assertRaises(PublishAbort):
            validate.check_change("x", Decimal("115.01"), Decimal("100"), D)
        with self.assertRaises(PublishAbort):
            validate.check_change("x", Decimal("84.9"), Decimal("100"), D)
        validate.check_change("x", Decimal("1000"), None, D)  # nothing to compare with

    def test_c3_rejects_missing_non_positive_and_out_of_range(self):
        validate.check_range("x", Decimal("50"), validate.RATE_RANGE, D)
        for bad in (None, Decimal("0"), Decimal("-1"), Decimal("0.05"), Decimal("1001"), Decimal("NaN")):
            with self.assertRaises(PublishAbort, msg=str(bad)):
                validate.check_range("x", bad, validate.RATE_RANGE, D)


class SchemaValidatorTest(unittest.TestCase):
    schema = {
        "type": "object",
        "required": ["a"],
        "properties": {
            "a": {"type": "integer", "minimum": 1},
            "b": {"type": ["string", "null"], "pattern": "^x"},
            "c": {"type": "array", "minItems": 1, "items": {"enum": [1, 2]}},
            "d": {"const": 1},
        },
    }

    def test_valid(self):
        self.assertEqual(validate.schema_errors({"a": 1, "b": None, "c": [1, 2], "d": 1}, self.schema), [])

    def test_violations(self):
        for bad in ({}, {"a": 0}, {"a": True}, {"a": 1, "b": "y"}, {"a": 1, "c": []}, {"a": 1, "c": [3]}, {"a": 1, "d": 2}):
            self.assertTrue(validate.schema_errors(bad, self.schema), msg=str(bad))


if __name__ == "__main__":
    unittest.main()
