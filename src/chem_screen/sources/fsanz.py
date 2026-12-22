"""Australian and New Zealand Food Standards Code schedule lookup."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from html.parser import HTMLParser
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import urljoin
from urllib.request import Request, urlopen

import truststore

from chem_screen.models import (
    ChemicalInput,
    Finding,
    FindingStatus,
    FSANZScheduleMatch,
    RegulatoryInfo,
    SourceReference,
)


USER_AGENT = "chemical-regulatory-screen/0.1"
MAX_TEXT_URL_PART = "/text/original/epub/OEBPS/document_1/document_1.html"
SCHEDULES = (
    (
        15,
        "F2015L00439",
        "Substances that may be used as food additives",
        "https://www.legislation.gov.au/F2015L00439/latest/text",
    ),
    (
        16,
        "F2015L00442",
        "Types of substances that may be used as food additives",
        "https://www.legislation.gov.au/F2015L00442/latest/text",
    ),
    (
        18,
        "F2015L00452",
        "Processing aids",
        "https://www.legislation.gov.au/F2015L00452/latest/text",
    ),
)


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


class _DocumentLinkParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag != "a":
            return
        href = dict(attrs).get("href")
        if href and MAX_TEXT_URL_PART in href:
            self.links.append(href)


class _TextParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self._ignored_depth = 0

    def handle_starttag(
        self,
        tag: str,
        attrs: list[tuple[str, str | None]],
    ) -> None:
        if tag in {"script", "style"}:
            self._ignored_depth += 1
        elif tag in {
            "br",
            "div",
            "h1",
            "h2",
            "h3",
            "h4",
            "li",
            "p",
            "td",
            "th",
            "tr",
        }:
            self.parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        if tag in {"script", "style"} and self._ignored_depth:
            self._ignored_depth -= 1
        elif tag in {"div", "h1", "h2", "h3", "h4", "li", "p", "td", "th", "tr"}:
            self.parts.append(" ")

    def handle_data(self, data: str) -> None:
        if not self._ignored_depth:
            self.parts.append(data)


class FSANZAdapter:
    name = "Australia New Zealand Food Standards Code"

    def __init__(self) -> None:
        self._ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self._loaded = False
        self._schedule_texts: dict[int, str] = {}
        self._errors: dict[int, str] = {}
        self._retrieved_at: str | None = None

    def _request(self, url: str) -> bytes:
        request = Request(
            url,
            headers={
                "Accept": "text/html, application/xhtml+xml",
                "User-Agent": USER_AGENT,
            },
        )
        with urlopen(request, timeout=30, context=self._ssl_context) as response:
            return response.read()

    def _load_schedules(self) -> None:
        if self._loaded:
            return

        self._loaded = True
        self._retrieved_at = date.today().isoformat()
        for schedule_number, schedule_id, title, url in SCHEDULES:
            try:
                latest_page = self._request(url).decode("utf-8")
                link_parser = _DocumentLinkParser()
                link_parser.feed(latest_page)
                if not link_parser.links:
                    raise ValueError(
                        f"Latest text page for Schedule {schedule_number} "
                        "did not link to its source document."
                    )

                document_url = urljoin(url, link_parser.links[0])
                document = self._request(document_url).decode("utf-8")
                text_parser = _TextParser()
                text_parser.feed(document)
                text = _normalize(" ".join(text_parser.parts))
                if not text:
                    raise ValueError(
                        f"Schedule {schedule_number} source document was empty."
                    )
                self._schedule_texts[schedule_number] = text
            except (
                HTTPError,
                URLError,
                TimeoutError,
                UnicodeDecodeError,
                ValueError,
            ) as error:
                self._errors[schedule_number] = (
                    f"Schedule {schedule_number} ({schedule_id}) failed: {error}"
                )

    def lookup_many(
        self,
        chemicals: tuple[tuple[ChemicalInput, tuple[str, ...]], ...],
    ) -> dict[str, dict[str, Finding[object]]]:
        if not chemicals:
            return {}

        self._load_schedules()
        retrieved_at = self._retrieved_at
        sources = tuple(
            SourceReference(
                name=f"FSANZ Schedule {schedule_number}",
                url=url,
                retrieved_at=retrieved_at,
            )
            for schedule_number, _, _, url in SCHEDULES
        )

        terms_to_chemicals: dict[str, dict[str, tuple[str, str]]] = {}
        for chemical, alternate_names in chemicals:
            for term, matched_by in (
                (chemical.name, "chemical name"),
                *((name, "reviewed synonym") for name in alternate_names),
                (chemical.cas_rn, "CAS RN"),
            ):
                normalized = _normalize(term)
                if normalized:
                    terms_to_chemicals.setdefault(normalized, {}).setdefault(
                        chemical.cas_rn,
                        (term, matched_by),
                    )

        alternatives = "|".join(
            re.escape(term)
            for term in sorted(terms_to_chemicals, key=len, reverse=True)
        )
        matcher = re.compile(
            rf"(?=((?<![a-z0-9])({alternatives})(?![a-z0-9])))"
        )
        matches_by_cas: dict[str, dict[tuple[int, str], FSANZScheduleMatch]] = {
            chemical.cas_rn: {} for chemical, _ in chemicals
        }
        for schedule_number, schedule_id, title, url in SCHEDULES:
            schedule_text = self._schedule_texts.get(schedule_number)
            if schedule_text is None:
                continue
            for match in matcher.finditer(schedule_text):
                matched_term = match.group(2)
                for cas_rn, (query_term, matched_by) in terms_to_chemicals[
                    matched_term
                ].items():
                    matches_by_cas[cas_rn].setdefault(
                        (schedule_number, matched_term),
                        FSANZScheduleMatch(
                            schedule_number=schedule_number,
                            schedule_id=schedule_id,
                            title=title,
                            matched_term=query_term,
                            matched_by=matched_by,
                            url=url,
                        ),
                    )

        results: dict[str, dict[str, Finding[object]]] = {}
        for chemical, _ in chemicals:
            matches = tuple(
                matches_by_cas[chemical.cas_rn][key]
                for key in sorted(matches_by_cas[chemical.cas_rn])
            )
            failures = tuple(self._errors.values())
            if matches:
                schedule_numbers = sorted(
                    {match.schedule_number for match in matches}
                )
                status_text = "matched in " + ", ".join(
                    f"Schedule {number}" for number in schedule_numbers
                )
                details = "; ".join(failures) if failures else None
                notes = [
                    "An exact chemical name, reviewed synonym, or CAS RN matched "
                    "the full text of a specified schedule. A match does not by "
                    "itself establish that a particular use is permitted; check "
                    "all applicable conditions and limits."
                ]
                if failures:
                    notes.append(
                        "Some schedule documents could not be searched: "
                        + "; ".join(failures)
                    )
                status = FindingStatus.FOUND
            elif failures:
                status_text = "inconclusive"
                details = "; ".join(failures)
                notes = [
                    "No match was found in the schedules that loaded, but one or "
                    "more schedule searches failed: " + details
                ]
                status = FindingStatus.INCONCLUSIVE
            else:
                status_text = "no matching entry found"
                details = None
                notes = [
                    "No exact chemical name, reviewed-synonym, or CAS RN match "
                    "was found in Schedules 15, 16, or 18."
                ]
                status = FindingStatus.NOT_FOUND

            results[chemical.cas_rn] = {
                "fsanz_regulation": Finding(
                    status=status,
                    value=RegulatoryInfo(
                        regulatory_status=status_text,
                        details=details,
                        schedule_matches=matches,
                    ),
                    sources=sources,
                    notes=tuple(notes),
                )
            }
        return results

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        return self.lookup_many(((chemical, alternate_names),))[chemical.cas_rn]
