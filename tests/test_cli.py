import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import ANY, patch

from chem_screen.cli import _csv_finding_value, main, run_screening
from chem_screen.models import Finding, FindingStatus


class CliOutputTests(unittest.TestCase):
    @staticmethod
    def write_reviewed_csv(path: Path) -> None:
        with path.open("w", encoding="utf-8", newline="") as output:
            writer = csv.DictWriter(
                output,
                fieldnames=(
                    "cas_rn",
                    "name",
                    "synonyms",
                    "synonyms_status",
                    "synonyms_notes",
                    "pubchem_source_url",
                    "pubchem_retrieved_at",
                ),
            )
            writer.writeheader()
            writer.writerow(
                {
                    "cas_rn": "50-00-0",
                    "name": "Formaldehyde",
                    "synonyms": json.dumps(["Formaldehyde", "Methanal"]),
                    "synonyms_status": "found",
                    "synonyms_notes": "[]",
                    "pubchem_source_url": "https://pubchem.ncbi.nlm.nih.gov/example",
                    "pubchem_retrieved_at": "2026-12-15",
                }
            )

    def test_defaults_to_overwriting_results_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            self.write_reviewed_csv(root / "chemicalsWithSynonyms.csv")
            output_path = root / "results.csv"
            output_path.write_text("stale output", encoding="utf-8")

            previous_directory = Path.cwd()
            try:
                os.chdir(root)
                with patch(
                    "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                    return_value={
                        "permitted_food_additives": Finding(
                            status=FindingStatus.NOT_FOUND
                        )
                    },
                ) as canada_mock, patch(
                    "chem_screen.cli.EUFoodAdditiveAdapter.lookup",
                    return_value={
                        "eu_regulation": Finding(
                            status=FindingStatus.NOT_FOUND
                        )
                    },
                ) as eu_food_additives_mock, patch(
                    "chem_screen.cli.EUFoodFlavouringAdapter.lookup",
                    return_value={
                        "eu_flavourings": Finding(
                            status=FindingStatus.NOT_FOUND
                        )
                    },
                ) as eu_food_flavourings_mock, patch(
                    "chem_screen.cli.FSANZAdapter.lookup_many",
                    return_value={
                        "50-00-0": {
                            "fsanz_regulation": Finding(
                                status=FindingStatus.NOT_FOUND
                            )
                        }
                    },
                ) as fsanz_mock, patch(
                    "chem_screen.cli.JecfaAdapter.lookup",
                    return_value={
                        "jecfa_adi": Finding(status=FindingStatus.NOT_FOUND)
                    },
                ), patch(
                    "chem_screen.cli.USRegulationAdapter.lookup",
                    return_value={
                        "us_regulation": Finding(status=FindingStatus.NOT_FOUND)
                    },
                ) as us_regulation_mock:
                    main(["chemicalsWithSynonyms.csv"])
            finally:
                os.chdir(previous_directory)

            with output_path.open("r", encoding="utf-8", newline="") as output:
                rows = list(csv.DictReader(output))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cas_rn"], "50-00-0")
        self.assertEqual(rows[0]["name"], "Formaldehyde")
        self.assertEqual(
            json.loads(rows[0]["alternate_names_value"]),
            ["Formaldehyde", "Methanal"],
        )
        self.assertEqual(rows[0]["permitted_food_additives_value"], "No")
        self.assertEqual(rows[0]["eu_flavourings_value"], "No")
        self.assertEqual(rows[0]["fenarolis_handbook_value"], "Not checked")
        self.assertEqual(rows[0]["fsanz_regulation_value"], "No")
        self.assertNotIn("alternate_names_status", rows[0])
        self.assertNotIn("alternate_names_notes", rows[0])
        self.assertNotIn("permitted_food_additives_status", rows[0])
        self.assertNotIn("permitted_food_additives_notes", rows[0])
        self.assertNotIn("fenarolis_handbook_status", rows[0])
        self.assertNotIn("fenarolis_handbook_notes", rows[0])
        self.assertFalse(any(column.endswith("_status") for column in rows[0]))
        self.assertFalse(any(column.endswith("_notes") for column in rows[0]))
        self.assertNotIn("alternate_names_sources", rows[0])
        self.assertNotIn("food_status_status", rows[0])
        self.assertNotIn("food_status_value", rows[0])
        self.assertNotIn("food_status_notes", rows[0])
        self.assertNotIn("codex_gsfa_status", rows[0])
        self.assertNotIn("codex_gsfa_value", rows[0])
        self.assertNotIn("codex_gsfa_notes", rows[0])
        self.assertNotIn("fda_review_status", rows[0])
        self.assertNotIn("fda_review_value", rows[0])
        self.assertNotIn("fda_review_notes", rows[0])
        self.assertEqual(
            _csv_finding_value(FindingStatus.INCONCLUSIVE, None),
            "Inconclusive",
        )
        self.assertEqual(
            _csv_finding_value(FindingStatus.NOT_APPLICABLE, None),
            "Not applicable",
        )
        canada_mock.assert_called_once_with(
            ANY,
            alternate_names=("Formaldehyde", "Methanal"),
        )
        eu_food_additives_mock.assert_called_once_with(
            ANY,
            alternate_names=("Formaldehyde", "Methanal"),
        )
        eu_food_flavourings_mock.assert_called_once_with(
            ANY,
            alternate_names=("Formaldehyde", "Methanal"),
        )
        fsanz_mock.assert_called_once_with(((ANY, ("Formaldehyde", "Methanal")),))
        us_regulation_mock.assert_called_once_with(
            ANY,
            alternate_names=("Formaldehyde", "Methanal"),
        )

    def test_json_output_remains_available(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chemicalsWithSynonyms.csv"
            output_path = root / "results.json"
            self.write_reviewed_csv(input_path)

            with patch(
                "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                return_value={
                    "permitted_food_additives": Finding(
                        status=FindingStatus.NOT_CHECKED
                    )
                },
            ), patch(
                "chem_screen.cli.EUFoodAdditiveAdapter.lookup",
                return_value={
                    "eu_regulation": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ), patch(
                "chem_screen.cli.EUFoodFlavouringAdapter.lookup",
                return_value={
                    "eu_flavourings": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ), patch(
                "chem_screen.cli.FSANZAdapter.lookup_many",
                return_value={
                    "50-00-0": {
                        "fsanz_regulation": Finding(
                            status=FindingStatus.NOT_CHECKED
                        )
                    }
                },
            ), patch(
                "chem_screen.cli.JecfaAdapter.lookup",
                return_value={"jecfa_adi": Finding(status=FindingStatus.NOT_CHECKED)},
            ), patch(
                "chem_screen.cli.USRegulationAdapter.lookup",
                return_value={"us_regulation": Finding(status=FindingStatus.NOT_CHECKED)},
            ):
                main([str(input_path), "--output", str(output_path)])

            result = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(result[0]["chemical"]["cas_rn"], "50-00-0")
        self.assertIn("sources", result[0]["alternate_names"])
        self.assertIn("food_status", result[0])
        self.assertIn("codex_gsfa", result[0])
        self.assertIn("eu_flavourings", result[0])
        self.assertIn("fda_review", result[0])
        self.assertIn("value", result[0]["fda_review"])
        self.assertIn("notes", result[0]["fda_review"])

    def test_searches_fenaroli_when_pdf_is_provided(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chemicalsWithSynonyms.csv"
            output_path = root / "results.json"
            pdf_path = root / "handbook.pdf"
            self.write_reviewed_csv(input_path)
            fenaroli_finding = Finding(
                status=FindingStatus.FOUND,
                value={"listed": True, "edition": "6th edition", "entry": "PDF page(s): 1"},
            )

            with patch(
                "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                return_value={
                    "permitted_food_additives": Finding(
                        status=FindingStatus.NOT_CHECKED
                    )
                },
            ), patch(
                "chem_screen.cli.EUFoodAdditiveAdapter.lookup",
                return_value={
                    "eu_regulation": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ), patch(
                "chem_screen.cli.EUFoodFlavouringAdapter.lookup",
                return_value={
                    "eu_flavourings": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ), patch(
                "chem_screen.cli.FSANZAdapter.lookup_many",
                return_value={
                    "50-00-0": {
                        "fsanz_regulation": Finding(
                            status=FindingStatus.NOT_CHECKED
                        )
                    }
                },
            ), patch(
                "chem_screen.cli.FenaroliHandbookAdapter.lookup_many",
                return_value={
                    "50-00-0": {"fenarolis_handbook": fenaroli_finding}
                },
            ) as fenaroli_mock, patch(
                "chem_screen.cli.JecfaAdapter.lookup",
                return_value={"jecfa_adi": Finding(status=FindingStatus.NOT_CHECKED)},
            ), patch(
                "chem_screen.cli.USRegulationAdapter.lookup",
                return_value={
                    "us_regulation": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ):
                main(
                    [
                        str(input_path),
                        "--output",
                        str(output_path),
                        "--fenaroli-pdf",
                        str(pdf_path),
                    ]
                )

            result = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(result[0]["fenarolis_handbook"]["status"], "found")
        self.assertEqual(
            result[0]["fenarolis_handbook"]["value"]["entry"],
            "PDF page(s): 1",
        )
        fenaroli_mock.assert_called_once_with(
            ((ANY, ("Formaldehyde", "Methanal")),)
        )

    def test_reports_progress_through_screening_sources(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chemicalsWithSynonyms.csv"
            output_path = root / "results.csv"
            self.write_reviewed_csv(input_path)
            progress: list[str] = []

            with patch(
                "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                return_value={},
            ), patch(
                "chem_screen.cli.EUFoodAdditiveAdapter.lookup",
                return_value={},
            ), patch(
                "chem_screen.cli.EUFoodFlavouringAdapter.lookup",
                return_value={},
            ), patch(
                "chem_screen.cli.FSANZAdapter.lookup_many",
                return_value={},
            ), patch(
                "chem_screen.cli.JecfaAdapter.lookup",
                return_value={},
            ), patch(
                "chem_screen.cli.USRegulationAdapter.lookup",
                return_value={},
            ):
                run_screening(input_path, output_path, progress=progress.append)

        self.assertEqual(progress[0], "Reading reviewed chemicals...")
        self.assertIn("Loaded 1 chemicals.", progress)
        self.assertIn(
            "Checking FSANZ schedules for all chemicals...",
            progress,
        )
        self.assertIn(
            "Screening 1/1: Health Canada - Formaldehyde",
            progress,
        )
        self.assertIn(
            "Screening 1/1: U.S. FDA and eCFR - Formaldehyde",
            progress,
        )


if __name__ == "__main__":
    unittest.main()
