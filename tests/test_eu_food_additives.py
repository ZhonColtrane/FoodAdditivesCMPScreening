import json
import unittest
from unittest.mock import patch
from urllib.error import URLError

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.eu_food_additives import (
    API_URL,
    EUFoodAdditiveAdapter,
)


def _field(identifier: str, value: str | None, *children: dict[str, object]) -> dict[str, object]:
    return {
        "valueIdentifier": identifier,
        "value": value,
        "childrenValues": list(children),
    }


def _policy_item() -> dict[str, object]:
    return {
        "childrenValues": [
            _field("policyItemCode", "POL-FAD-IMPORT-100"),
            _field("policyItemType", "substance"),
            _field("policyItemStatus", "PUBLISHED"),
            _field("displayName", "Citric acid"),
            _field("identifyingName", "Citric acid"),
            _field("eNumber", "E 330"),
            _field("insNumber", "330"),
            _field(
                "foodCategoryRestriction",
                None,
                _field("foodCategoryId", "12345"),
                _field(
                    "restriction",
                    None,
                    _field("restrictionType", "FAD_RT_ML"),
                    _field("restrictionValue", "3"),
                    _field("restrictionUnit", "g/kg"),
                ),
            ),
            _field(
                "legislation",
                None,
                _field("legislationText", "(EU) No 1129/2011"),
                _field("legislationTitle", "Union list of food additives"),
            ),
        ]
    }


class EUFoodAdditiveAdapterTests(unittest.TestCase):
    def test_matches_reviewed_name_and_extracts_register_details(self) -> None:
        payload = json.dumps([_policy_item()]).encode("utf-8")
        adapter = EUFoodAdditiveAdapter()

        with patch.object(adapter, "_request", return_value=payload) as request:
            result = adapter.lookup(
                ChemicalInput("77-92-9", "citric acid anhydrous"),
                alternate_names=("Citric acid",),
            )
            again = adapter.lookup(ChemicalInput("77-92-9", "Citric acid"))

        finding = result["eu_regulation"]
        record = finding.value[0]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(record.matched_name, "Citric acid")
        self.assertEqual(record.e_number, "E 330")
        self.assertEqual(record.ins_number, "330")
        self.assertEqual(record.food_category_ids, ("12345",))
        self.assertIn("(EU) No 1129/2011", record.legislation[0])
        self.assertEqual(again["eu_regulation"].status, FindingStatus.FOUND)
        request.assert_called_once_with(API_URL)

    def test_does_not_treat_partial_name_as_a_match(self) -> None:
        adapter = EUFoodAdditiveAdapter()
        with patch.object(
            adapter,
            "_request",
            return_value=json.dumps([_policy_item()]).encode("utf-8"),
        ):
            result = adapter.lookup(ChemicalInput("77-92-9", "acid"))

        self.assertEqual(
            result["eu_regulation"].status,
            FindingStatus.NOT_FOUND,
        )

    def test_reports_failed_search_as_inconclusive_and_caches_failure(self) -> None:
        adapter = EUFoodAdditiveAdapter()
        with patch.object(
            adapter,
            "_request",
            side_effect=URLError("offline"),
        ) as request:
            first = adapter.lookup(ChemicalInput("77-92-9", "Citric acid"))
            second = adapter.lookup(ChemicalInput("77-92-9", "Citric acid"))

        self.assertEqual(first["eu_regulation"].status, FindingStatus.INCONCLUSIVE)
        self.assertEqual(second["eu_regulation"].status, FindingStatus.INCONCLUSIVE)
        request.assert_called_once_with(API_URL)


if __name__ == "__main__":
    unittest.main()
