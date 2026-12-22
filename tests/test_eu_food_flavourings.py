import json
import unittest
from unittest.mock import patch

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.eu_food_flavourings import (
    API_URL,
    EUFoodFlavouringAdapter,
    PORTAL_URL,
)


def _field(identifier: str, value: str | None) -> dict[str, object]:
    return {
        "valueIdentifier": identifier,
        "value": value,
        "childrenValues": [],
    }


def _flavouring_item() -> dict[str, object]:
    return {
        "childrenValues": [
            _field("displayName", "<p>Furfural</p>"),
            _field("identifyingName", "Furfural"),
            _field("policyItemCode", "POL-FFL-IMPORT-5462"),
            _field("eNumber", "13.018"),
            _field("coeNumber", "2014"),
            _field("jecfaNumber", "450"),
            _field("casNumber", "0000098-01-1"),
        ]
    }


class EUFoodFlavouringAdapterTests(unittest.TestCase):
    def test_matches_padded_cas_and_extracts_flavouring_identifiers(self) -> None:
        adapter = EUFoodFlavouringAdapter()
        payload = json.dumps([_flavouring_item()]).encode("utf-8")

        with patch.object(adapter, "_request", return_value=payload) as request:
            result = adapter.lookup(ChemicalInput("98-01-1", "Unrelated name"))

        finding = result["eu_flavourings"]
        record = finding.value[0]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(record.name, "Furfural")
        self.assertIsNone(record.matched_name)
        self.assertEqual(record.matched_cas_rn, "0000098-01-1")
        self.assertEqual(record.fl_number, "13.018")
        self.assertEqual(record.coe_number, "2014")
        self.assertEqual(record.jecfa_number, "450")
        self.assertEqual(record.cas_numbers, ("0000098-01-1",))
        self.assertEqual(
            record.url,
            f"{PORTAL_URL}/details/POL-FFL-IMPORT-5462",
        )
        request.assert_called_once_with(API_URL)

    def test_matches_reviewed_synonym_exactly_not_partial_names(self) -> None:
        adapter = EUFoodFlavouringAdapter()
        payload = json.dumps([_flavouring_item()]).encode("utf-8")

        with patch.object(adapter, "_request", return_value=payload):
            exact = adapter.lookup(
                ChemicalInput("50-00-0", "Other name"),
                alternate_names=("Furfural",),
            )
            partial = adapter.lookup(ChemicalInput("50-00-0", "Furfu"))

        self.assertEqual(exact["eu_flavourings"].status, FindingStatus.FOUND)
        self.assertEqual(
            exact["eu_flavourings"].value[0].matched_name,
            "Furfural",
        )
        self.assertEqual(
            partial["eu_flavourings"].status,
            FindingStatus.NOT_FOUND,
        )


if __name__ == "__main__":
    unittest.main()
