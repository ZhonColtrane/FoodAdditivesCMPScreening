import json
import unittest
from io import BytesIO
from unittest.mock import patch

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.pubchem import PubChemAdapter


class _Response(BytesIO):
    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


class PubChemAdapterTests(unittest.TestCase):
    def test_returns_deduplicated_synonyms(self) -> None:
        payload = {
            "InformationList": {
                "Information": [
                    {
                        "CID": 712,
                        "Synonym": ["formaldehyde", "Formaldehyde", "methanal", ""],
                    }
                ]
            }
        }
        response = _Response(json.dumps(payload).encode("utf-8"))

        with patch("chem_screen.sources.pubchem.urlopen", return_value=response):
            result = PubChemAdapter().lookup(
                ChemicalInput("50-00-0", "Formaldehyde")
            )

        finding = result["alternate_names"]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(finding.value, ("formaldehyde", "methanal"))
        self.assertEqual(finding.sources[0].name, "PubChem")
        self.assertIn("50-00-0", finding.sources[0].url)


if __name__ == "__main__":
    unittest.main()
