import unittest
from unittest.mock import patch

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.canada import CanadaAdditiveAdapter, _TableParser


class CanadaAdditiveAdapterTests(unittest.TestCase):
    def test_extracts_ethanol_row(self) -> None:
        html = """
        <table><tr>
        <td></td><td>E.1</td><td>Ethanol</td><td>n/a</td>
        <td>(a) Caffeine extracts</td><td>(a) Extraction solvent</td>
        <td>(a) Good Manufacturing Practice</td><td>n/a</td>
        </tr></table>
        """
        parser = _TableParser()
        parser.feed(html)

        with patch(
            "chem_screen.sources.canada.urlopen",
            side_effect=lambda request, timeout: _Response(html),
        ):
            result = CanadaAdditiveAdapter().lookup(
                ChemicalInput("64-17-5", "Ethanol")
            )

        finding = result["permitted_food_additives"]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(len(finding.sources), 15)

    def test_matches_normalized_synonym(self) -> None:
        html = """
        <table><tr>
        <td>E.1</td><td>Ethyl Alcohol</td><td>n/a</td>
        <td>Caffeine extracts</td><td>Extraction solvent</td>
        <td>Good Manufacturing Practice</td>
        </tr></table>
        """

        with patch(
            "chem_screen.sources.canada.urlopen",
            side_effect=lambda request, timeout: _Response(html),
        ):
            result = CanadaAdditiveAdapter().lookup(
                ChemicalInput("64-17-5", "Ethanol"),
                alternate_names=("Ethyl Alcohol",),
            )

        finding = result["permitted_food_additives"]
        self.assertEqual(finding.status, FindingStatus.FOUND)

    def test_reuses_list_responses_between_chemical_lookups(self) -> None:
        html = """
        <table><tr>
        <td>E.1</td><td>Ethanol</td><td>n/a</td>
        <td>Caffeine extracts</td><td>Extraction solvent</td>
        <td>Good Manufacturing Practice</td>
        </tr></table>
        """
        adapter = CanadaAdditiveAdapter()

        with patch(
            "chem_screen.sources.canada.urlopen",
            side_effect=lambda request, timeout: _Response(html),
        ) as request:
            adapter.lookup(ChemicalInput("64-17-5", "Ethanol"))
            adapter.lookup(ChemicalInput("64-17-5", "Ethanol"))

        self.assertEqual(request.call_count, 15)


class _Response:
    def __init__(self, html: str) -> None:
        self._payload = html.encode("utf-8")

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None:
        pass

    def read(self) -> bytes:
        return self._payload


if __name__ == "__main__":
    unittest.main()
