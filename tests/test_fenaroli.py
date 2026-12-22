import unittest
from pathlib import Path
from unittest.mock import patch

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.fenaroli import FenaroliHandbookAdapter


class _Page:
    def __init__(self, text: str | None, *, has_xobject: bool = False) -> None:
        self._text = text
        self._resources = {"/XObject": {"image": object()}} if has_xobject else {}

    def extract_text(self) -> str | None:
        return self._text

    def get(self, key: str) -> dict[str, object] | None:
        return self._resources if key == "/Resources" else None


class _Reader:
    is_encrypted = False

    def __init__(self, _: str, *, strict: bool) -> None:
        self.pages = (
            _Page("An exact entry for Alpha Chemical, CAS 50-00-0."),
            _Page("An exact entry for Beta alias."),
            _Page(None, has_xobject=True),
            _Page(None),
        )


class _TextOnlyReader:
    is_encrypted = False

    def __init__(self, _: str, *, strict: bool) -> None:
        self.pages = (_Page("No relevant entry on this page."), _Page(None))


class FenaroliHandbookAdapterTests(unittest.TestCase):
    def test_batch_search_records_only_page_numbers(self) -> None:
        adapter = FenaroliHandbookAdapter(Path("handbook.pdf"))
        chemicals = (
            (
                ChemicalInput("50-00-0", "Alpha compound"),
                ("Alpha Chemical",),
            ),
            (
                ChemicalInput("51-00-1", "Beta compound"),
                ("Beta alias",),
            ),
            (ChemicalInput("52-00-2", "No match"), ()),
        )

        with patch(
            "chem_screen.sources.fenaroli.PdfReader",
            side_effect=_Reader,
        ) as reader:
            results = adapter.lookup_many(chemicals)

        alpha = results["50-00-0"]["fenarolis_handbook"]
        beta = results["51-00-1"]["fenarolis_handbook"]
        unmatched = results["52-00-2"]["fenarolis_handbook"]
        self.assertEqual(alpha.status, FindingStatus.FOUND)
        self.assertEqual(alpha.value.entry, "PDF page(s): 1")
        self.assertEqual(beta.status, FindingStatus.FOUND)
        self.assertEqual(beta.value.entry, "PDF page(s): 2")
        self.assertEqual(unmatched.status, FindingStatus.INCONCLUSIVE)
        self.assertIsNone(unmatched.value)
        reader.assert_called_once_with("handbook.pdf", strict=False)

    def test_blank_pages_do_not_make_negative_search_inconclusive(self) -> None:
        adapter = FenaroliHandbookAdapter(Path("handbook.pdf"))

        with patch(
            "chem_screen.sources.fenaroli.PdfReader",
            side_effect=_TextOnlyReader,
        ):
            result = adapter.lookup(ChemicalInput("50-00-0", "No match"))

        finding = result["fenarolis_handbook"]
        self.assertEqual(finding.status, FindingStatus.NOT_FOUND)
        self.assertFalse(finding.value.listed)

    def test_reports_read_errors_as_inconclusive(self) -> None:
        adapter = FenaroliHandbookAdapter(Path("missing.pdf"))
        chemical = ChemicalInput("50-00-0", "Alpha compound")

        with patch(
            "chem_screen.sources.fenaroli.PdfReader",
            side_effect=FileNotFoundError("missing PDF"),
        ):
            result = adapter.lookup(chemical)

        finding = result["fenarolis_handbook"]
        self.assertEqual(finding.status, FindingStatus.INCONCLUSIVE)
        self.assertIn("FileNotFoundError", finding.notes[0])


if __name__ == "__main__":
    unittest.main()
