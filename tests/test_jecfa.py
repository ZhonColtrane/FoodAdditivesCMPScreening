import unittest
from io import BytesIO
from unittest.mock import patch

from pypdf import PdfWriter

from chem_screen.models import ChemicalInput, FindingStatus
from chem_screen.sources.jecfa import (
    JecfaAdapter,
    _extract_per_capita_intake,
)


class JecfaAdapterTests(unittest.TestCase):
    def test_finds_ethanol_evaluation(self) -> None:
        search = [
            {
                "Id": 2026,
                "Name": "ETHYL ALCOHOL",
                "JECFA_NO": "41",
                "ADI": "LIMITED BY GMP (use as solvent, 1970)",
            }
        ]
        detail = """
        <html><body>
        <h1>ETHYL ALCOHOL</h1>
        <div class="detail"><div class="label">JECFA number</div><div class="value">41</div></div>
        <div class="detail"><div class="label">Functional Class</div><div class="value">Flavouring Agent<br/>FLAVOURING_AGENT<br/>Food Additives<br/>CARRIER_SOLVENT<br/>EXTRACTION_SOLVENT</div></div>
        <h4>Evaluation year: 1970</h4>
        <div class="row"><div>Comments:</div><div>No safety concern at current levels of intake when used as a flavouring agent.</div></div>
        <div class="row"><div>Report:</div><a href="https://apps.who.int/iris/bitstream/TRS_462.pdf">NMRS 48/TRS 462-JECFA 14/20</a></div>
        <div class="row"><div>Tox Monograph:</div><a href="https://www.inchem.org/documents/jecfa/jecmono/v48aje18.htm">FAS 70.39/NMRS 48A</a></div>
        </body></html>
        """

        with patch.object(JecfaAdapter, "_get_json", return_value=search), patch.object(
            JecfaAdapter,
            "_request",
            return_value=(detail.encode("utf-8"), "text/html"),
        ), patch.object(
            JecfaAdapter,
            "_get_document_text",
            return_value="Per capita intake was estimated at 0.1 mg/person/day.",
        ):
            result = JecfaAdapter().lookup(
                ChemicalInput("64-17-5", "Ethanol"),
                alternate_names=("ethyl alcohol",),
            )

        finding = result["jecfa_adi"]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(finding.value.jecfa_number, "41")
        self.assertEqual(finding.value.review_year, "1970")
        self.assertIn("LIMITED BY GMP", finding.value.value)
        self.assertIn("TRS_462", finding.value.evaluation_report_url)
        self.assertEqual(
            finding.value.functional_class,
            "Flavouring Agent; Carrier Solvent; Extraction Solvent",
        )
        self.assertEqual(finding.value.per_capita_intake, "estimated at 0.1 mg/person/day")
        self.assertIn("inchem.org", finding.value.toxicology_monograph_url)

    def test_extracts_unicode_adi_and_reports_missing_jecfa_number(self) -> None:
        search = [{"Id": 1098, "Name": "SODIUM BENZOATE", "ADI": "0–20 mg/kg bw"}]
        detail = """
        <html><body><h1>SODIUM BENZOATE</h1>
        <div class="detail"><div class="label">Functional Class</div><div class="value">Food Additives<br/>PRESERVATIVE</div></div>
        <h4>Evaluation year: 2021</h4>
        <div class="row"><div>Comments:</div><div>Group ADI established in 2021.</div></div>
        <div class="row"><div>Report:</div><a href="https://www.who.int/publications/i/item/9789240054646">TRS 1037 JECFA 92/5</a></div>
        <div class="row"><div>Tox Monograph:</div><a href="https://www.who.int/publications/i/item/9789240048379">FAS 83-JECFA 92/5</a></div>
        </body></html>
        """

        with patch.object(JecfaAdapter, "_get_json", return_value=search), patch.object(
            JecfaAdapter, "_request", return_value=(detail.encode("utf-8"), "text/html")
        ), patch.object(
            JecfaAdapter, "_get_document_text", return_value="No intake estimate in this excerpt."
        ):
            result = JecfaAdapter().lookup(
                ChemicalInput("532-32-1", "Sodium benzoate")
            )

        finding = result["jecfa_adi"]
        self.assertEqual(finding.status, FindingStatus.FOUND)
        self.assertEqual(finding.value.value, "0–20 mg/kg bw")
        self.assertIsNone(finding.value.jecfa_number)
        self.assertEqual(finding.value.functional_class, "Preservative")
        self.assertEqual(finding.value.review_year, "2021")
        self.assertEqual(
            finding.value.evaluation_report_url,
            "https://www.who.int/publications/i/item/9789240054646",
        )
        self.assertIn("does not list a JECFA number", " ".join(finding.notes))
        self.assertIsNone(finding.value.per_capita_intake)

    def test_extracts_per_capita_intake_from_tox_text(self) -> None:
        self.assertEqual(
            _extract_per_capita_intake(
                "Estimated per capita intake: 0.3 mg/kg bw per day in adults."
            ),
            "0.3 mg/kg bw per day in adults",
        )

    def test_reads_pdf_download_link_from_tox_landing_page(self) -> None:
        writer = PdfWriter()
        writer.add_blank_page(width=72, height=72)
        pdf = BytesIO()
        writer.write(pdf)
        landing_page = b"""
        <html><body>
        <a href="https://example.org/report.pdf">Download (2 MB)</a>
        </body></html>
        """

        with patch.object(
            JecfaAdapter,
            "_request",
            side_effect=[
                (landing_page, "text/html"),
                (pdf.getvalue(), "application/pdf"),
            ],
        ) as request:
            text = JecfaAdapter()._get_document_text(
                "https://example.org/report"
            )

        self.assertEqual(text, "")
        self.assertEqual(request.call_count, 2)
        self.assertEqual(
            request.call_args_list[1].args[0],
            "https://example.org/report.pdf",
        )

    def test_returns_not_found_when_cas_has_no_record(self) -> None:
        with patch.object(JecfaAdapter, "_get_json", return_value=[]):
            result = JecfaAdapter().lookup(
                ChemicalInput("50-00-0", "Formaldehyde"),
                alternate_names=("methanal",),
            )

        finding = result["jecfa_adi"]
        self.assertEqual(finding.status, FindingStatus.NOT_FOUND)


if __name__ == "__main__":
    unittest.main()
