"""WHO/FAO JECFA additive database source adapter."""

from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
from io import BytesIO
import json
import re
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urljoin
from urllib.request import Request, urlopen

from pypdf import PdfReader
from pypdf.errors import PdfReadError

from chem_screen.models import (
    ChemicalInput,
    Finding,
    FindingStatus,
    JecfaADI,
    SourceReference,
)


BASE_URL = "https://apps.who.int/food-additives-contaminants-jecfa-database/"
SEARCH_URL = BASE_URL + "api/SearchChemical/ByPartialName/"
DATABASE_URL = BASE_URL
USER_AGENT = "chemical-regulatory-screen/0.1"


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _extract_labeled_value(
    text: str,
    label: str,
    next_labels: tuple[str, ...],
) -> str | None:
    following = "|".join(re.escape(next_label) for next_label in next_labels)
    pattern = rf"(?:^|\n)\s*{re.escape(label)}\s*:?\s*\n?\s*(.+?)(?=\n\s*(?:{following})\s*:?\s*(?:\n|$)|\Z)"
    match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    value = " ".join(match.group(1).split())
    return value or None


class _JecfaPageParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.text_parts: list[str] = []
        self.headings: list[str] = []
        self.details: dict[str, str] = {}
        self.links: list[tuple[str, str]] = []
        self._active_detail: dict[str, list[str]] | None = None
        self._capture_kind: str | None = None
        self._capture_depth = 0
        self._capture_parts: list[str] = []
        self._heading_parts: list[str] | None = None
        self._anchor_href: str | None = None
        self._anchor_parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        attributes = dict(attrs)
        classes = set((attributes.get("class") or "").split())
        if tag == "h1":
            self._heading_parts = []
        elif tag == "div" and "detail" in classes:
            self._active_detail = {}
        elif tag == "div" and self._active_detail is not None:
            if "label" in classes:
                self._capture_kind = "label"
                self._capture_depth = 1
                self._capture_parts = []
            elif "value" in classes:
                self._capture_kind = "value"
                self._capture_depth = 1
                self._capture_parts = []
            elif self._capture_kind is not None:
                self._capture_depth += 1
        elif self._capture_kind is not None and tag == "br":
            self._capture_parts.append("\n")

        if tag == "a":
            href = attributes.get("href")
            self._anchor_href = href
            self._anchor_parts = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "h1" and self._heading_parts is not None:
            heading = " ".join("".join(self._heading_parts).split())
            if heading:
                self.headings.append(heading)
            self._heading_parts = None
        elif tag == "div" and self._capture_kind is not None:
            self._capture_depth -= 1
            if self._capture_depth == 0:
                value = "\n".join(
                    " ".join(part.split())
                    for part in "".join(self._capture_parts).splitlines()
                    if part.strip()
                )
                if self._active_detail is not None:
                    self._active_detail[self._capture_kind] = [value]
                self._capture_kind = None
                self._capture_parts = []
        elif tag == "div" and self._active_detail is not None:
            label = " ".join(self._active_detail.get("label", [])).strip()
            value = " ".join(self._active_detail.get("value", [])).strip()
            if label and value:
                self.details[label] = value
            self._active_detail = None

        if tag == "a" and self._anchor_href:
            label = " ".join("".join(self._anchor_parts).split())
            self.links.append((label, self._anchor_href))
            self._anchor_href = None
            self._anchor_parts = []

    def handle_data(self, data: str) -> None:
        text = " ".join(data.split())
        if not text:
            return
        self.text_parts.append(text)
        if self._heading_parts is not None:
            self._heading_parts.append(data)
        if self._capture_kind is not None:
            self._capture_parts.append(data)
        if self._anchor_href is not None:
            self._anchor_parts.append(data)


def _functional_classes(value: str | None) -> str | None:
    if not value:
        return None
    classes: list[str] = []
    seen: set[str] = set()
    for part in re.split(r"[\n;]+", value):
        cleaned = " ".join(part.split())
        if not cleaned or cleaned.casefold() == "food additives":
            continue
        cleaned = re.sub(r"_+", " ", cleaned)
        cleaned = " ".join(cleaned.split()).title()
        key = cleaned.casefold()
        if key not in seen:
            seen.add(key)
            classes.append(cleaned)
    return "; ".join(classes) or None


def _extract_per_capita_intake(text: str) -> str | None:
    patterns = (
        r"\b(?:estimated\s+)?per[-\s]capita\s+(?:daily\s+)?(?:intake|consumption)\b"
        r"\s*(?::|was|is|of|estimated at)?\s*([^\n;]{1,240})",
        r"\baverage\s+daily\s+intake\s+per\s+capita\b"
        r"\s*(?::|was|is|of)?\s*([^\n;]{1,240})",
        r"\bestimated\s+daily\s+intake\s+per\s+capita\b"
        r"\s*(?::|was|is|of)?\s*([^\n;]{1,240})",
    )
    for pattern in patterns:
        match = re.search(pattern, text, re.IGNORECASE)
        if match:
            result = " ".join(match.group(1).split()).strip(" :,-")
            if result.endswith("."):
                result = result[:-1].rstrip()
            if result:
                return result
    return None


class JecfaAdapter:
    name = "JECFA"

    def _request(self, url: str) -> tuple[bytes, str | None]:
        request = Request(
            url,
            headers={
                "Accept": "application/json, text/html, application/pdf",
                "User-Agent": USER_AGENT,
            },
        )
        with urlopen(request, timeout=20) as response:
            return response.read(), response.headers.get("Content-Type")

    def _get_json(self, url: str) -> object:
        payload, _ = self._request(url)
        return json.loads(payload.decode("utf-8"))

    def _get_document_text(self, url: str, follow_download: bool = True) -> str:
        payload, content_type = self._request(url)
        if "pdf" in (content_type or "").casefold() or payload.startswith(b"%PDF"):
            reader = PdfReader(BytesIO(payload))
            return "\n".join(page.extract_text() or "" for page in reader.pages)

        parser = _JecfaPageParser()
        parser.feed(payload.decode("utf-8", errors="replace"))
        if follow_download:
            download_link = next(
                (
                    href
                    for label, href in parser.links
                    if label.casefold().startswith("download")
                ),
                None,
            )
            if download_link:
                return self._get_document_text(
                    urljoin(url, download_link),
                    follow_download=False,
                )
        return "\n".join(parser.text_parts)

    def _search_records(self, url: str) -> list[dict[str, object]]:
        payload = self._get_json(url)
        if not isinstance(payload, list):
            return []
        return [record for record in payload if isinstance(record, dict)]

    def _find_records(
        self,
        chemical: ChemicalInput,
        names: tuple[str, ...],
    ) -> tuple[list[dict[str, object]], list[str]]:
        errors: list[str] = []
        search_url = SEARCH_URL + quote(chemical.cas_rn.strip(), safe="")
        try:
            records = self._search_records(search_url)
            matches = [
                record
                for record in records
                if isinstance(record.get("Id"), int) and record["Id"] != 0
            ]
            if matches:
                return matches, errors
        except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
            errors.append(f"CAS lookup failed: {error}")

        normalized_names: list[str] = []
        for name in names:
            normalized = _normalize(name)
            if len(normalized) >= 3 and normalized not in normalized_names:
                normalized_names.append(normalized)

        for name in normalized_names:
            url = SEARCH_URL + quote(name, safe="")
            try:
                records = self._search_records(url)
            except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
                errors.append(f"Name lookup for {name!r} failed: {error}")
                continue
            matches = [
                record
                for record in records
                if isinstance(record.get("Id"), int)
                and record["Id"] != 0
                and isinstance(record.get("Name"), str)
                and _normalize(record["Name"]) in {_normalize(candidate) for candidate in names}
            ]
            if matches:
                return matches, errors
        return [], errors

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        retrieved_at = date.today().isoformat()
        names = tuple(dict.fromkeys((chemical.name, *alternate_names)))
        search_url = SEARCH_URL + quote(chemical.cas_rn.strip(), safe="")
        source_refs = [
            SourceReference(self.name, search_url, retrieved_at),
            SourceReference(self.name, DATABASE_URL, retrieved_at),
        ]

        records, search_errors = self._find_records(chemical, names)
        if not records:
            status = FindingStatus.INCONCLUSIVE if search_errors else FindingStatus.NOT_FOUND
            note = (
                "; ".join(search_errors)
                if search_errors
                else "No JECFA evaluation matched the CAS RN or supplied names."
            )
            return {
                "jecfa_adi": Finding(
                    status=status,
                    sources=tuple(source_refs),
                    notes=(note,),
                )
            }

        evaluations: list[JecfaADI] = []
        notes: list[str] = list(search_errors)
        for record in records:
            record_id = record.get("Id")
            if not isinstance(record_id, int):
                continue
            detail_url = urljoin(BASE_URL, f"Home/Chemical/{record_id}")
            try:
                html, _ = self._request(detail_url)
            except (HTTPError, URLError, TimeoutError) as error:
                notes.append(f"JECFA detail lookup failed for record {record_id}: {error}")
                continue

            parser = _JecfaPageParser()
            parser.feed(html.decode("utf-8", errors="replace"))
            page_text = "\n".join(parser.text_parts)
            source_refs.append(SourceReference(self.name, detail_url, retrieved_at))

            evaluation_year = re.search(r"Evaluation year:\s*(\d{4})", page_text)
            adi_text = str(record.get("ADI") or "").strip()
            if not adi_text:
                adi_text = _extract_labeled_value(
                    page_text,
                    "ADI",
                    ("Comments", "Intake", "Meeting", "Specs Code", "Report"),
                ) or "Not reported"

            comments = _extract_labeled_value(
                page_text,
                "Comments",
                ("Intake", "Meeting", "Specs Code", "Report", "Tox Monograph"),
            )
            tox_link = next(
                (
                    (label, href)
                    for label, href in parser.links
                    if "FAS" in label.upper() or "/jecmono/" in href.casefold()
                ),
                None,
            )
            report_link = next(
                (
                    (label, href)
                    for label, href in parser.links
                    if re.match(r"^(?:TRS|NMRS)\b", label, re.IGNORECASE)
                ),
                None,
            )
            tox_url = urljoin(detail_url, tox_link[1]) if tox_link else None
            report_url = urljoin(detail_url, report_link[1]) if report_link else None
            if tox_url and tox_url.startswith("http://"):
                tox_url = "https://" + tox_url[len("http://") :]
            if report_url and report_url.startswith("http://"):
                report_url = "https://" + report_url[len("http://") :]
            if tox_url:
                source_refs.append(SourceReference(self.name, tox_url, retrieved_at))

            per_capita_intake = None
            if tox_url:
                try:
                    tox_text = self._get_document_text(tox_url)
                    per_capita_intake = _extract_per_capita_intake(tox_text)
                    if per_capita_intake is None:
                        notes.append(
                            f"No explicit per-capita intake was found in the linked Tox monograph: {tox_url}"
                        )
                except (
                    HTTPError,
                    URLError,
                    TimeoutError,
                    ValueError,
                    PdfReadError,
                ) as error:
                    notes.append(
                        f"Could not read the linked Tox monograph for per-capita intake: {error}"
                    )
            else:
                notes.append("JECFA did not provide a linked toxicology monograph.")

            monograph_name = parser.headings[0] if parser.headings else str(record.get("Name") or chemical.name)
            jecfa_number = parser.details.get("JECFA number") or record.get("JECFA_NO")
            if jecfa_number is not None:
                jecfa_number = str(jecfa_number).strip() or None
            functional_class = _functional_classes(parser.details.get("Functional Class"))
            if jecfa_number is None:
                notes.append(
                    f"JECFA record {record_id} does not list a JECFA number."
                )

            unit_match = re.search(r"\b(?:mg|µg|μg|g)/kg\s*bw\b", adi_text, re.IGNORECASE)
            evaluations.append(
                JecfaADI(
                    value=adi_text,
                    unit=unit_match.group(0) if unit_match else None,
                    group=comments,
                    monograph_name=monograph_name,
                    jecfa_number=jecfa_number,
                    functional_class=functional_class,
                    review_status=comments or f"ADI: {adi_text}",
                    review_year=evaluation_year.group(1) if evaluation_year else None,
                    per_capita_intake=per_capita_intake,
                    toxicology_monograph_url=tox_url,
                    per_capita_intake_source_url=tox_url if per_capita_intake else None,
                    evaluation_report_url=report_url,
                )
            )

        if not evaluations:
            return {
                "jecfa_adi": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=tuple(source_refs),
                    notes=tuple(notes or ["No JECFA detail page could be read."]),
                )
            }

        value: JecfaADI | tuple[JecfaADI, ...]
        value = evaluations[0] if len(evaluations) == 1 else tuple(evaluations)
        return {
            "jecfa_adi": Finding(
                status=FindingStatus.FOUND,
                value=value,
                sources=tuple(source_refs),
                notes=tuple(notes)
                or ("Matched JECFA by CAS RN or an exact supplied name.",),
            )
        }
