import csv
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import ANY, patch

from chem_screen.cli import main
from chem_screen.models import Finding, FindingStatus


class CliOutputTests(unittest.TestCase):
    def test_defaults_to_overwriting_results_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "chemicals.csv").write_text(
                "cas_rn,name\n50-00-0,Formaldehyde\n",
                encoding="utf-8",
            )
            output_path = root / "results.csv"
            output_path.write_text("stale output", encoding="utf-8")

            previous_directory = Path.cwd()
            try:
                os.chdir(root)
                with patch(
                    "chem_screen.cli.PubChemAdapter.lookup",
                    return_value={
                        "alternate_names": Finding(
                            status=FindingStatus.FOUND,
                            value=("Formaldehyde", "Methanal"),
                        )
                    },
                ), patch(
                    "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                    return_value={
                        "permitted_food_additives": Finding(
                            status=FindingStatus.NOT_FOUND
                        )
                    },
                ) as canada_mock:
                    main(["chemicals.csv"])
            finally:
                os.chdir(previous_directory)

            with output_path.open("r", encoding="utf-8", newline="") as output:
                rows = list(csv.DictReader(output))

        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["cas_rn"], "50-00-0")
        self.assertEqual(rows[0]["name"], "Formaldehyde")
        self.assertEqual(rows[0]["alternate_names_status"], "found")
        self.assertEqual(
            json.loads(rows[0]["alternate_names_value"]),
            ["Formaldehyde", "Methanal"],
        )
        canada_mock.assert_called_once_with(
            ANY,
            alternate_names=("Formaldehyde", "Methanal"),
        )

    def test_json_output_remains_available(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chemicals.csv"
            output_path = root / "results.json"
            input_path.write_text(
                "cas_rn,name\n50-00-0,Formaldehyde\n",
                encoding="utf-8",
            )

            with patch(
                "chem_screen.cli.PubChemAdapter.lookup",
                return_value={
                    "alternate_names": Finding(status=FindingStatus.NOT_CHECKED)
                },
            ), patch(
                "chem_screen.cli.CanadaAdditiveAdapter.lookup",
                return_value={
                    "permitted_food_additives": Finding(
                        status=FindingStatus.NOT_CHECKED
                    )
                },
            ):
                main([str(input_path), "--output", str(output_path)])

            result = json.loads(output_path.read_text(encoding="utf-8"))

        self.assertEqual(result[0]["chemical"]["cas_rn"], "50-00-0")


if __name__ == "__main__":
    unittest.main()
