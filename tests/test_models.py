import unittest

from chem_screen.models import ChemicalInput, ChemicalReport


class ChemicalReportTests(unittest.TestCase):
    def test_unchecked_report_has_all_requested_fields(self) -> None:
        report = ChemicalReport.unchecked(ChemicalInput("50-00-0", "Formaldehyde"))
        result = report.to_dict()

        expected_fields = {
            "alternate_names",
            "food_status",
            "permitted_food_additives",
            "codex_gsfa",
            "jecfa_adi",
            "fenarolis_handbook",
            "fema_numbers",
            "fda_review",
            "fsanz_regulation",
            "eu_regulation",
            "eu_flavourings",
            "us_regulation",
        }
        self.assertEqual(
            {key for key in result if key != "chemical"},
            expected_fields,
        )
        self.assertEqual(result["permitted_food_additives"]["status"], "not_checked")
        self.assertIsNone(result["permitted_food_additives"]["value"])
        self.assertEqual(result["eu_flavourings"]["status"], "not_checked")
        self.assertEqual(result["us_regulation"]["status"], "not_checked")


if __name__ == "__main__":
    unittest.main()
