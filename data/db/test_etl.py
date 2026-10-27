import unittest
from decimal import Decimal

from etl import canonical, convert, convert_json, digest, literal


class ValueTests(unittest.TestCase):
    def test_zero_is_not_null(self):
        self.assertEqual(convert("0", "numeric"), Decimal("0"))
        self.assertIsNone(convert("", "numeric"))
        self.assertIsNone(convert("  ", "numeric"))

    def test_exact_decimal(self):
        self.assertEqual(convert("118226.496", "numeric"), Decimal("118226.496"))

    def test_invalid_numeric_rejected(self):
        for value in ["NaN", "Infinity", "1,000", "bad"]:
            with self.assertRaises((ValueError, ArithmeticError)):
                convert(value, "numeric")

    def test_invalid_date_rejected(self):
        with self.assertRaises(ValueError):
            convert("2025-02-30", "date")

    def test_integer_not_truncated(self):
        with self.assertRaises(ValueError):
            convert("1.2", "integer")

    def test_raw_whitespace_preserved_in_hash(self):
        self.assertNotEqual(digest(canonical({"x": ""})), digest(canonical({"x": " "})))

    def test_sql_quotes(self):
        self.assertEqual(literal("a'b"), "'a''b'")
        self.assertEqual(literal(None), "NULL")


class JsonValueTests(unittest.TestCase):
    def test_json_numbers(self):
        self.assertEqual(convert_json(Decimal("6908.569"), "numeric"), Decimal("6908.569"))
        self.assertEqual(convert_json(0, "numeric"), Decimal("0"))
        self.assertIsNone(convert_json(None, "numeric"))

    def test_json_rejects_wrong_types(self):
        for value, kind in [
            (True, "numeric"),
            (True, "integer"),
            ("1", "numeric"),
            (Decimal("1.5"), "integer"),
            (1, "text"),
            ("2025-02-30", "date"),
        ]:
            with self.assertRaises(ValueError):
                convert_json(value, kind)


if __name__ == "__main__":
    unittest.main()
