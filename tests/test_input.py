from io import StringIO
import unittest

from chem_screen.input import is_valid_cas_rn, load_chemicals
from chem_screen.models import ChemicalInput


class CasRnTests(unittest.TestCase):
    def test_validates_format_and_checksum(self) -> None:
        self.assertTrue(is_valid_cas_rn("50-00-0"))
        self.assertTrue(is_valid_cas_rn("64-17-5"))
        self.assertFalse(is_valid_cas_rn("50-00-1"))
        self.assertFalse(is_valid_cas_rn("5-00-0"))


class CsvInputTests(unittest.TestCase):
    def test_loads_trimmed_rows(self) -> None:
        chemicals = load_chemicals(
            StringIO("cas_rn,name\n50-00-0, Formaldehyde \n")
        )
        self.assertEqual(chemicals, [ChemicalInput("50-00-0", "Formaldehyde")])

    def test_rejects_missing_columns(self) -> None:
        with self.assertRaisesRegex(ValueError, "missing required column"):
            load_chemicals(StringIO("cas_rn\n50-00-0\n"))

    def test_rejects_bad_cas_with_line_number(self) -> None:
        with self.assertRaisesRegex(ValueError, r"line 2 has an invalid CAS RN"):
            load_chemicals(StringIO("cas_rn,name\n50-00-1,Example\n"))

    def test_rejects_extra_csv_values(self) -> None:
        with self.assertRaisesRegex(ValueError, r"line 2 has more values"):
            load_chemicals(StringIO("cas_rn,name\n50-00-0,Example,Unexpected\n"))


if __name__ == "__main__":
    unittest.main()
