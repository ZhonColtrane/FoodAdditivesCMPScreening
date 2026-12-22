import unittest
from unittest.mock import patch
from urllib.error import URLError

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.fsanz import FSANZAdapter, SCHEDULES


def _document_url(schedule_id: str) -> str:
    return (
        f"https://www.legislation.gov.au/{schedule_id}/"
        "2026-01-01/2026-01-01/text/original/epub/"
        "OEBPS/document_1/document_1.html"
    )


class FSANZAdapterTests(unittest.TestCase):
    def test_batch_searches_names_and_cas_across_all_schedules(self) -> None:
        adapter = FSANZAdapter()
        document_text = {
            15: "<html><p>Citric acid is listed.</p></html>",
            16: "<html><p>Types include citric acid.</p></html>",
            18: "<html><p>Processing aid CAS 1322-98-1.</p></html>",
        }

        def request(url: str) -> bytes:
            for number, schedule_id, _, latest_url in SCHEDULES:
                document_url = _document_url(schedule_id)
                if url == latest_url:
                    return (
                        f'<a href="{document_url}">Text</a>'.encode("utf-8")
                    )
                if url == document_url:
                    return document_text[number].encode("utf-8")
            raise AssertionError(f"Unexpected URL: {url}")

        chemicals = (
            (
                ChemicalInput("77-92-9", "Citric acid anhydrous"),
                ("Citric acid",),
            ),
            (ChemicalInput("1322-98-1", "Other substance"), ()),
            (ChemicalInput("50-00-0", "No matching substance"), ()),
        )
        with patch.object(adapter, "_request", side_effect=request) as request_mock:
            results = adapter.lookup_many(chemicals)

        citric = results["77-92-9"]["fsanz_regulation"]
        cas_match = results["1322-98-1"]["fsanz_regulation"]
        no_match = results["50-00-0"]["fsanz_regulation"]
        self.assertEqual(citric.status, FindingStatus.FOUND)
        self.assertEqual(
            {match.schedule_number for match in citric.value.schedule_matches},
            {15, 16},
        )
        self.assertEqual(
            {match.matched_by for match in citric.value.schedule_matches},
            {"reviewed synonym"},
        )
        self.assertEqual(cas_match.status, FindingStatus.FOUND)
        self.assertEqual(
            cas_match.value.schedule_matches[0].matched_by,
            "CAS RN",
        )
        self.assertEqual(no_match.status, FindingStatus.NOT_FOUND)
        self.assertEqual(request_mock.call_count, 6)

    def test_reports_inconclusive_if_a_schedule_cannot_be_loaded(self) -> None:
        adapter = FSANZAdapter()
        schedule_16_url = SCHEDULES[1][3]

        def request(url: str) -> bytes:
            if url == schedule_16_url:
                raise URLError("offline")
            for _, schedule_id, _, latest_url in SCHEDULES:
                if url == latest_url:
                    return (
                        f'<a href="{_document_url(schedule_id)}">Text</a>'
                    ).encode("utf-8")
            return b"<html><p>No relevant matches.</p></html>"

        with patch.object(adapter, "_request", side_effect=request):
            result = adapter.lookup(
                ChemicalInput("50-00-0", "Absent substance")
            )["fsanz_regulation"]

        self.assertEqual(result.status, FindingStatus.INCONCLUSIVE)
        self.assertIn("Schedule 16", result.value.details)
        self.assertEqual(len(result.sources), 3)


if __name__ == "__main__":
    unittest.main()
