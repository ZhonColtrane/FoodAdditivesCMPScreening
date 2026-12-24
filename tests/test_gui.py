from pathlib import Path
import unittest
from unittest.mock import patch

from chem_screen.gui import run_workflow


class GuiWorkflowTests(unittest.TestCase):
    def test_dispatches_synonym_generation(self) -> None:
        input_path = Path("chemicals.csv")
        output_path = Path("chemicalsWithSynonyms.csv")

        with patch("chem_screen.gui.generate_synonyms") as generate, patch(
            "chem_screen.gui.run_screening"
        ) as screen:
            run_workflow("synonyms", input_path, output_path, progress=print)

        generate.assert_called_once_with(input_path, output_path, print)
        screen.assert_not_called()

    def test_dispatches_screening_with_optional_pdf(self) -> None:
        input_path = Path("chemicalsWithSynonyms.csv")
        output_path = Path("results.csv")
        pdf_path = Path("handbook.pdf")

        with patch("chem_screen.gui.generate_synonyms") as generate, patch(
            "chem_screen.gui.run_screening"
        ) as screen:
            run_workflow("screening", input_path, output_path, pdf_path, print)

        screen.assert_called_once_with(input_path, output_path, pdf_path, print)
        generate.assert_not_called()

    def test_rejects_unknown_workflow(self) -> None:
        with self.assertRaisesRegex(ValueError, "Unknown workflow"):
            run_workflow("unknown", Path("input.csv"), Path("output.csv"))


if __name__ == "__main__":
    unittest.main()
