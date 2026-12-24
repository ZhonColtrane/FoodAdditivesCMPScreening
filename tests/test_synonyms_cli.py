import csv
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from chem_screen.models import Finding, FindingStatus, SourceReference
from chem_screen.synonyms_cli import generate_synonyms, main


class SynonymsCliTests(unittest.TestCase):
    def test_writes_synonyms_and_lookup_metadata_to_review_csv(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            input_path = root / "chemicals.csv"
            output_path = root / "chemicalsWithSynonyms.csv"
            input_path.write_text(
                "cas_rn,name\n50-00-0,Formaldehyde\n",
                encoding="utf-8",
            )
            finding = Finding(
                status=FindingStatus.FOUND,
                value=("Formaldehyde", "Methanal, formaldehyde"),
                sources=(
                    SourceReference(
                        "PubChem",
                        "https://pubchem.ncbi.nlm.nih.gov/example",
                        "2026-12-15",
                    ),
                ),
            )

            with patch(
                "chem_screen.synonyms_cli.PubChemAdapter.lookup",
                return_value={"alternate_names": finding},
            ):
                progress: list[str] = []
                generate_synonyms(input_path, output_path, progress.append)

            with output_path.open("r", encoding="utf-8", newline="") as stream:
                row = next(csv.DictReader(stream))

        self.assertEqual(row["cas_rn"], "50-00-0")
        self.assertEqual(row["synonyms_status"], "found")
        self.assertEqual(
            json.loads(row["synonyms"]),
            ["Formaldehyde", "Methanal, formaldehyde"],
        )
        self.assertEqual(
            row["pubchem_source_url"],
            "https://pubchem.ncbi.nlm.nih.gov/example",
        )
        self.assertEqual(row["pubchem_retrieved_at"], "2026-12-15")
        self.assertEqual(
            progress,
            [
                "Reading chemicals list...",
                "Fetching PubChem synonyms (1/1): Formaldehyde",
            ],
        )


if __name__ == "__main__":
    unittest.main()
