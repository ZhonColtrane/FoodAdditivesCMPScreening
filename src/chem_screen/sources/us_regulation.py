"""U.S. FDA inventory and eCFR source adapter."""

from __future__ import annotations

from datetime import date
from html import unescape
from html.parser import HTMLParser
import json
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode, urljoin
from urllib.request import Request, urlopen

import truststore

from chem_screen.models import (
    CFRReference,
    ChemicalInput,
    FDAInventoryEntry,
    FDAInventorySearch,
    Finding,
    FindingStatus,
    SourceReference,
    USRegulatoryInfo,
)


ECFR_API_URL = "https://www.ecfr.gov/api/search/v1/results"
ECFR_SECTION_URL = "https://www.ecfr.gov/current/title-21/section/"
FDA_BASE_URL = "https://www.hfpappexternal.fda.gov/scripts/fdcc/"
FDA_INVENTORY_URL = FDA_BASE_URL + "index.cfm?set=FoodSubstances"
FDA_DATASET = "FoodSubstances"
FDA_DATASETS = (
    ("CEDI", "Cumulative Estimated Daily Intake"),
    ("FinalRules", "Final Rules and Final Orders"),
    ("FAP-CAP", "Food Additive and Color Additive Petitions"),
    ("FCN-no-longer-effective", "Food Contact Substance Notifications No Longer Effective"),
    ("GRASNotices", "GRAS Notices"),
    ("AnimalCellCultureFoods", "Human Food Made with Cultured Animal Cells"),
    ("FCN", "Effective Food Contact Substance Notifications"),
    ("ENV-FCN", "Environmental Impact Decisions for FCNs"),
    ("IndirectAdditives", "Food Contact Substances Listed in 21 CFR"),
    ("NewPlantVarietyConsultations", "New Plant Variety Consultations"),
    ("NewProteinConsultations", "New Protein Consultations"),
    ("Postmarket", "Post-market Not GRAS Determinations"),
    ("GenomeEditedPlants", "Premarket Genome-Edited Plant Meetings"),
    ("ColorAdditives", "Regulatory Status of Color Additives"),
    ("SCOGS", "SCOGS"),
    ("RecycledPlastics", "Post-Consumer Recycled Plastics"),
    (FDA_DATASET, "Substances Added to Food"),
    ("TOR", "Threshold of Regulation Exemptions"),
)
USER_AGENT = "chemical-regulatory-screen/0.1"


class _FDAInvalidSearchTerm(ValueError):
    """The FDA search endpoint rejected a term and returned an HTML warning."""


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _matches_name(text: str, names: tuple[str, ...]) -> bool:
    normalized_text = _normalize(text)
    return any(
        (normalized_name := _normalize(name))
        and re.search(
            rf"(?<![a-z0-9]){re.escape(normalized_name)}(?![a-z0-9])",
            normalized_text,
        )
        for name in names
    )


class _FDAInventoryParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.rows: list[list[tuple[str, tuple[tuple[str, str], ...]]]] = []
        self._row: list[tuple[str, tuple[tuple[str, str], ...]]] | None = None
        self._cell_parts: list[str] | None = None
        self._cell_links: list[tuple[str, str]] = []
        self._anchor_href: str | None = None
        self._anchor_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell_parts = []
            self._cell_links = []
        elif tag == "a" and self._cell_parts is not None:
            self._anchor_href = attributes.get("href")
            self._anchor_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "a" and self._anchor_href:
            label = " ".join("".join(self._anchor_parts).split())
            self._cell_links.append((label, self._anchor_href))
            self._anchor_href = None
            self._anchor_parts = []
        elif tag == "td" and self._row is not None and self._cell_parts is not None:
            text = " ".join("".join(self._cell_parts).split())
            self._row.append((text, tuple(self._cell_links)))
            self._cell_parts = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell_parts is not None:
            self._cell_parts.append(data)
        if self._anchor_href is not None:
            self._anchor_parts.append(data)


class USRegulationAdapter:
    name = "U.S. FDA/eCFR"

    def __init__(self) -> None:
        self._ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)

    def _request(self, url: str) -> bytes:
        request = Request(
            url,
            headers={
                "Accept": "application/json, text/html",
                "User-Agent": USER_AGENT,
            },
        )
        with urlopen(request, timeout=20, context=self._ssl_context) as response:
            return response.read()

    def _search_ecfr(self, name: str) -> list[dict[str, object]]:
        url = ECFR_API_URL + "?" + urlencode(
            {"query": name, "per_page": 100, "page": 1}
        )
        payload = json.loads(self._request(url).decode("utf-8"))
        results = payload.get("results") if isinstance(payload, dict) else None
        if not isinstance(results, list):
            return []
        return [result for result in results if isinstance(result, dict)]

    def _search_fda_dataset(
        self,
        dataset: str,
        term: str,
    ) -> tuple[int, str]:
        params = {
            "method": "searchDatasets",
            "dataset": dataset,
            "search": term,
            "type": "basic",
            "returnFormat": "json",
        }
        url = FDA_BASE_URL + "cfc/XMLService.cfc?" + urlencode(params)
        body = self._request(url).decode("utf-8")
        try:
            payload = json.loads(body)
        except json.JSONDecodeError as error:
            if "Invalid (url) search." in body:
                raise _FDAInvalidSearchTerm(
                    "FDA rejected the search term as invalid."
                ) from error
            raise
        count = payload.get("COUNT") if isinstance(payload, dict) else None
        try:
            return int(count), url
        except (TypeError, ValueError) as error:
            raise ValueError(f"FDA returned an invalid result count for {dataset}") from error

    @staticmethod
    def _parse_fda_inventory(
        html: str,
        chemical: ChemicalInput,
        names: tuple[str, ...],
    ) -> tuple[FDAInventoryEntry, ...]:
        parser = _FDAInventoryParser()
        parser.feed(html)
        entries: list[FDAInventoryEntry] = []
        seen: set[tuple[str, str | None]] = set()
        for row in parser.rows:
            if len(row) < 4:
                continue
            cas_rn = row[0][0].strip() or None
            name = row[1][0].strip()
            if not name or not (
                (cas_rn and cas_rn == chemical.cas_rn.strip())
                or _matches_name(name, names)
            ):
                continue
            key = (_normalize(name), cas_rn)
            if key in seen:
                continue
            seen.add(key)
            cfr_sections: list[str] = []
            record_url = None
            for label, href in row[1][1]:
                record_url = urljoin(FDA_BASE_URL, href)
            for cell_text, links in row[3:]:
                for label, href in links:
                    section_match = re.fullmatch(r"\d+\.\d+", label.strip())
                    if section_match:
                        cfr_sections.append(label.strip())
            technical_effects = row[2][0].strip() or None
            entries.append(
                FDAInventoryEntry(
                    inventory="Substances Added to Food (formerly EAFUS)",
                    substance_name=name,
                    cas_rn=cas_rn,
                    technical_effects=technical_effects,
                    cfr_sections=tuple(dict.fromkeys(cfr_sections)),
                    url=record_url or FDA_INVENTORY_URL,
                )
            )
        return tuple(entries)

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        retrieved_at = date.today().isoformat()
        names = tuple(
            dict.fromkeys(
                name.strip()
                for name in (chemical.name, *alternate_names)
                if name.strip()
            )
        )
        sources = [
            SourceReference(self.name, ECFR_API_URL, retrieved_at),
            SourceReference(
                self.name,
                "https://www.hfpappexternal.fda.gov/scripts/fdcc/index.cfm?cat=FoodIngredientsPackaging",
                retrieved_at,
            ),
        ]
        notes = [
            "FDA states that the Substances Added to Food inventory is partial; inclusion alone does not mean FDA approval or evaluation."
        ]
        failures: list[str] = []
        used_reviewed_synonym = False

        inventory_searches: list[FDAInventorySearch] = []
        for dataset, label in FDA_DATASETS:
            result_count: int | None = None
            search_term = chemical.name
            search_terms = tuple(
                dict.fromkeys(
                    term.strip()
                    for term in (chemical.name, *alternate_names)
                    if term.strip()
                )
            )
            for term_index, term in enumerate(search_terms):
                try:
                    result_count, service_url = self._search_fda_dataset(
                        dataset,
                        term,
                    )
                except _FDAInvalidSearchTerm as error:
                    if term_index == len(search_terms) - 1:
                        failures.append(
                            f"FDA search in {label} failed for the chemical name "
                            f"and reviewed synonyms: {error}"
                        )
                    continue
                except (
                    HTTPError,
                    URLError,
                    TimeoutError,
                    UnicodeDecodeError,
                    json.JSONDecodeError,
                    ValueError,
                ) as error:
                    failures.append(f"FDA search in {label} failed: {error}")
                    break
                search_term = term
                if term != chemical.name:
                    used_reviewed_synonym = True
                sources.append(SourceReference(self.name, service_url, retrieved_at))
                break

            if result_count is None:
                continue
            if result_count:
                result_url = FDA_BASE_URL + "index.cfm?" + urlencode(
                    {
                        "set": dataset,
                        "type": "basic",
                        "search": search_term,
                    }
                )
                inventory_searches.append(
                    FDAInventorySearch(
                        dataset=label,
                        result_count=result_count,
                        url=result_url,
                    )
                )

        if used_reviewed_synonym:
            notes.append(
                "The FDA dataset search rejected the primary chemical name for "
                "some queries; a reviewed synonym was used instead."
            )

        inventory_entries: tuple[FDAInventoryEntry, ...] = ()
        search_terms = tuple(dict.fromkeys((chemical.cas_rn, *names)))
        for term in search_terms:
            query = urlencode(
                {
                    "set": FDA_DATASET,
                    "type": "basic",
                    "search": term,
                }
            )
            url = FDA_BASE_URL + "index.cfm?" + query
            sources.append(SourceReference(self.name, url, retrieved_at))
            try:
                html = self._request(url).decode("utf-8", errors="replace")
            except (HTTPError, URLError, TimeoutError) as error:
                failures.append(f"FDA inventory search for {term!r} failed: {error}")
                continue
            matches = self._parse_fda_inventory(html, chemical, names)
            if matches:
                inventory_entries = matches
                break

        sections: dict[str, CFRReference] = {}
        ecfr_search_terms = tuple(dict.fromkeys(names))
        for term in ecfr_search_terms:
            url = ECFR_API_URL + "?" + urlencode(
                {"query": term, "per_page": 100, "page": 1}
            )
            sources.append(SourceReference(self.name, url, retrieved_at))
            try:
                results = self._search_ecfr(term)
            except (
                HTTPError,
                URLError,
                TimeoutError,
                UnicodeDecodeError,
                json.JSONDecodeError,
                ValueError,
            ) as error:
                failures.append(f"eCFR search for {term!r} failed: {error}")
                break
            for result in results:
                hierarchy = result.get("hierarchy")
                headings = result.get("headings")
                if not isinstance(hierarchy, dict) or not isinstance(headings, dict):
                    continue
                if (
                    hierarchy.get("title") != "21"
                    or not isinstance(hierarchy.get("section"), str)
                    or result.get("ends_on") is not None
                    or result.get("removed") is True
                ):
                    continue
                heading = unescape(
                    re.sub(
                        r"<[^>]*>",
                        "",
                        str(headings.get("section") or ""),
                    )
                ).strip()
                excerpt = unescape(
                    re.sub(
                        r"<[^>]*>",
                        "",
                        str(result.get("full_text_excerpt") or ""),
                    )
                ).strip()
                if not _matches_name(f"{heading} {excerpt}", (term,)):
                    continue
                section = str(hierarchy["section"])
                sections.setdefault(
                    section,
                    CFRReference(
                        section=section,
                        heading=heading or None,
                        url=ECFR_SECTION_URL + quote(section, safe="."),
                        excerpt=excerpt or None,
                    ),
                )
            if sections:
                break

        for entry in inventory_entries:
            for section in entry.cfr_sections:
                sections.setdefault(
                    section,
                    CFRReference(
                        section=section,
                        heading=None,
                        url=ECFR_SECTION_URL + quote(section, safe="."),
                    ),
                )

        if failures:
            notes.append("Some U.S. source queries could not be completed: " + "; ".join(failures))
        if not sections and not inventory_entries and not failures:
            notes.append(
                "No matching Title 21 CFR sections or FDA Substances Added to Food entries were identified."
            )

        status = (
            FindingStatus.INCONCLUSIVE
            if failures
            else FindingStatus.FOUND
            if sections or inventory_entries or inventory_searches
            else FindingStatus.NOT_FOUND
        )
        value = (
            USRegulatoryInfo(
                cfr_sections=tuple(
                    sections[key] for key in sorted(sections)
                ),
                fda_inventory_entries=inventory_entries,
                fda_inventory_searches=tuple(inventory_searches),
            )
            if sections or inventory_entries or inventory_searches
            else None
        )
        return {
            "us_regulation": Finding(
                status=status,
                value=value,
                sources=tuple(dict.fromkeys(sources)),
                notes=tuple(notes),
            )
        }
