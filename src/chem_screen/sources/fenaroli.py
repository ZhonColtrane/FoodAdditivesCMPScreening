"""Local, page-reference-only search for Fenaroli's Handbook."""

from __future__ import annotations

from datetime import date
from pathlib import Path
import re
from typing import Sequence

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from chem_screen.models import (
    ChemicalInput,
    Finding,
    FindingStatus,
    HandbookListing,
    SourceReference,
)


BOOK_URL = (
    "https://www.taylorfrancis.com/books/mono/"
    "10.1201/9781439847503/fenaroli-handbook-flavor-ingredients-george-burdock"
)
EDITION = "6th edition"
MAX_PAGE_REFERENCES = 20


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


class FenaroliHandbookAdapter:
    name = "Fenaroli's Handbook of Flavor Ingredients"

    def __init__(self, pdf_path: Path) -> None:
        self._pdf_path = pdf_path
        self._loaded = False
        self._pages: tuple[str, ...] = ()
        self._unsearchable_pages = 0
        self._load_error: str | None = None

    def _load_pages(self) -> None:
        if self._loaded:
            return

        self._loaded = True
        try:
            reader = PdfReader(str(self._pdf_path), strict=False)
            if reader.is_encrypted:
                raise ValueError("The supplied PDF is encrypted.")
            if not reader.pages:
                raise ValueError("The supplied PDF contains no pages.")

            pages: list[str] = []
            page_count = len(reader.pages)
            for page_number, page in enumerate(reader.pages, start=1):
                text = page.extract_text() or ""
                normalized = _normalize(text)
                if (
                    not normalized
                    and page_number not in {1, page_count}
                    and self._has_xobjects(page)
                ):
                    self._unsearchable_pages += 1
                pages.append(normalized)
            self._pages = tuple(pages)
        except (OSError, PdfReadError, ValueError) as error:
            self._load_error = (
                f"Could not search the supplied Fenaroli PDF: "
                f"{type(error).__name__}: {error}"
            )

    @staticmethod
    def _has_xobjects(page: object) -> bool:
        resources = page.get("/Resources")
        if hasattr(resources, "get_object"):
            resources = resources.get_object()
        if not hasattr(resources, "get"):
            return False
        xobjects = resources.get("/XObject")
        if hasattr(xobjects, "get_object"):
            xobjects = xobjects.get_object()
        return bool(xobjects)

    def lookup_many(
        self,
        chemicals: Sequence[tuple[ChemicalInput, tuple[str, ...]]],
    ) -> dict[str, dict[str, Finding[object]]]:
        if not chemicals:
            return {}

        self._load_pages()
        retrieved_at = date.today().isoformat()
        source = SourceReference(self.name, BOOK_URL, retrieved_at)
        if self._load_error:
            return {
                chemical.cas_rn: {
                    "fenarolis_handbook": Finding(
                        status=FindingStatus.INCONCLUSIVE,
                        sources=(source,),
                        notes=(self._load_error,),
                    )
                }
                for chemical, _ in chemicals
            }

        terms_to_cas: dict[str, set[str]] = {}
        for chemical, alternate_names in chemicals:
            for name in (chemical.cas_rn, chemical.name, *alternate_names):
                term = _normalize(name)
                if term:
                    terms_to_cas.setdefault(term, set()).add(chemical.cas_rn)

        alternatives = "|".join(
            re.escape(term)
            for term in sorted(terms_to_cas, key=len, reverse=True)
        )
        matcher = re.compile(
            rf"(?=((?<![a-z0-9])({alternatives})(?![a-z0-9])))"
        )
        matched_pages: dict[str, set[int]] = {
            chemical.cas_rn: set() for chemical, _ in chemicals
        }
        for page_number, text in enumerate(self._pages, start=1):
            for match in matcher.finditer(text):
                term = match.group(2)
                for cas_rn in terms_to_cas[term]:
                    matched_pages[cas_rn].add(page_number)

        results: dict[str, dict[str, Finding[object]]] = {}
        for chemical, _ in chemicals:
            pages = sorted(matched_pages[chemical.cas_rn])
            if pages:
                displayed_pages = pages[:MAX_PAGE_REFERENCES]
                page_list = ", ".join(str(page) for page in displayed_pages)
                if len(pages) > MAX_PAGE_REFERENCES:
                    page_list += f", and {len(pages) - MAX_PAGE_REFERENCES} more"
                finding = Finding(
                    status=FindingStatus.FOUND,
                    value=HandbookListing(
                        listed=True,
                        edition=EDITION,
                        entry=f"PDF page(s): {page_list}",
                    ),
                    sources=(source,),
                    notes=(
                        "An exact chemical name, reviewed synonym, or CAS RN "
                        "was found in extractable PDF text. The entry contains "
                        "PDF page references only; verify the page to confirm "
                        "the context of the match.",
                    ),
                )
            elif self._unsearchable_pages:
                finding = Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=(source,),
                    notes=(
                        "No exact match was found in extractable PDF text, but "
                        f"{self._unsearchable_pages} page(s) had no searchable "
                        "text and may require manual review.",
                    ),
                )
            else:
                finding = Finding(
                    status=FindingStatus.NOT_FOUND,
                    value=HandbookListing(
                        listed=False,
                        edition=EDITION,
                        entry=None,
                    ),
                    sources=(source,),
                    notes=(
                        "No exact chemical name, reviewed-synonym, or CAS RN "
                        "match was found in the searchable PDF text.",
                    ),
                )
            results[chemical.cas_rn] = {"fenarolis_handbook": finding}
        return results

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        return self.lookup_many(((chemical, alternate_names),))[chemical.cas_rn]
