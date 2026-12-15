import json
import unittest
from unittest.mock import patch

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.us_regulation import USRegulationAdapter


class USRegulationAdapterTests(unittest.TestCase):
    def test_extracts_current_title_21_sections_and_fda_citations(self) -> None:
        fda_html = """
        <table><tr>
          <td>24634-61-5</td>
          <td><a href="?set=FoodSubstances&amp;id=POTASSIUMSORBATE">POTASSIUM SORBATE</a></td>
          <td>ANTIMICROBIAL AGENT</td>
          <td><a href="https://www.ecfr.gov/current/title-21/section-182.3640">182.3640</a></td>
          <td><a href="https://www.ecfr.gov/current/title-21/section-182.90">182.90</a></td>
        </tr></table>
        """
        ecfr_results = [
            {
                "hierarchy": {"title": "21", "section": "182.3640"},
                "headings": {"section": "Potassium sorbate."},
                "full_text_excerpt": "(a) Product. Potassium sorbate.",
                "ends_on": None,
                "removed": False,
            },
            {
                "hierarchy": {"title": "40", "section": "180.1233"},
                "headings": {"section": "Potassium sorbate"},
                "full_text_excerpt": "Potassium sorbate",
                "ends_on": None,
                "removed": False,
            },
            {
                "hierarchy": {"title": "21", "section": "199.1"},
                "headings": {"section": "Potassium sorbate"},
                "full_text_excerpt": "Potassium sorbate",
                "ends_on": "2020-01-01",
                "removed": False,
            },
        ]

        def search_dataset(dataset: str, term: str) -> tuple[int, str]:
            return (
                (1 if dataset == "FoodSubstances" else 0),
                f"https://example.org/{dataset}?q={term}",
            )

        with patch.object(
            USRegulationAdapter,
            "_search_fda_dataset",
            side_effect=search_dataset,
        ), patch.object(
            USRegulationAdapter,
            "_request",
            side_effect=[
                fda_html.encode("utf-8"),
                json.dumps({"results": ecfr_results}).encode("utf-8"),
            ],
        ):
            result = USRegulationAdapter().lookup(
                ChemicalInput("24634-61-5", "Potassium sorbate")
            )

        finding = result["us_regulation"]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(
            {section.section for section in finding.value.cfr_sections},
            {"182.3640", "182.90"},
        )
        self.assertEqual(
            finding.value.fda_inventory_entries[0].technical_effects,
            "ANTIMICROBIAL AGENT",
        )
        self.assertEqual(
            finding.value.fda_inventory_searches[0].dataset,
            "Substances Added to Food",
        )
        self.assertIn("FDA states that the Substances Added to Food inventory is partial", finding.notes[0])

    def test_reports_inconclusive_when_both_sources_fail(self) -> None:
        from urllib.error import URLError

        with patch.object(
            USRegulationAdapter,
            "_request",
            side_effect=URLError("offline"),
        ):
            result = USRegulationAdapter().lookup(
                ChemicalInput("50-00-0", "Formaldehyde")
            )

        self.assertEqual(
            result["us_regulation"].status,
            FindingStatus.INCONCLUSIVE,
        )


if __name__ == "__main__":
    unittest.main()
