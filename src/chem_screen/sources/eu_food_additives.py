"""European Commission Food and Feed Information Portal food additive source."""

from __future__ import annotations

from datetime import date
from html import unescape
import json
import re
import ssl
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlencode
from urllib.request import Request, urlopen

import truststore

from chem_screen.models import (
    ChemicalInput,
    EUFoodAdditiveRecord,
    Finding,
    FindingStatus,
    SourceReference,
)


PORTAL_URL = (
    "https://ec.europa.eu/food/food-feed-portal/"
    "screen/food-additives/search"
)
API_URL = (
    "https://ec.europa.eu/food/food-feed-portal/backend/api/policy-items?"
    + urlencode({"foodDomain": "fin", "authorisationType": "fad_auth"})
)
USER_AGENT = "chemical-regulatory-screen/0.1"


def _normalize(value: str) -> str:
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value.casefold()).split())


def _clean_text(value: str) -> str:
    return " ".join(
        re.sub(r"<[^>]*>", " ", unescape(value)).split()
    )


class EUFoodAdditiveAdapter:
    name = "European Commission FIP"
    api_url = API_URL
    portal_url = PORTAL_URL
    register_label = "food additive"

    def __init__(self) -> None:
        self._ssl_context = truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
        self._loaded = False
        self._retrieved_at: str | None = None
        self._policy_items: list[dict[str, object]] = []
        self._load_error: str | None = None

    def _request(self, url: str) -> bytes:
        request = Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        with urlopen(request, timeout=30, context=self._ssl_context) as response:
            return response.read()

    def _load_policy_items(self) -> None:
        if self._loaded:
            return

        self._loaded = True
        self._retrieved_at = date.today().isoformat()
        try:
            payload = json.loads(self._request(self.api_url).decode("utf-8"))
            if not isinstance(payload, list) or not all(
                isinstance(item, dict) for item in payload
            ):
                raise ValueError(
                    f"FIP returned an unexpected {self.register_label} index."
                )
            self._policy_items = payload
        except (
            HTTPError,
            URLError,
            TimeoutError,
            UnicodeDecodeError,
            json.JSONDecodeError,
            ValueError,
        ) as error:
            self._load_error = f"FIP {self.register_label} search failed: {error}"

    @staticmethod
    def _nodes(item: dict[str, object]) -> list[dict[str, object]]:
        nodes: list[dict[str, object]] = []
        pending = [item]
        while pending:
            node = pending.pop()
            nodes.append(node)
            children = node.get("childrenValues")
            if isinstance(children, list):
                pending.extend(
                    child for child in children if isinstance(child, dict)
                )
        return nodes

    @classmethod
    def _field_values(
        cls,
        item: dict[str, object],
        identifier: str,
    ) -> tuple[str, ...]:
        values: list[str] = []
        seen: set[str] = set()
        for node in cls._nodes(item):
            if node.get("valueIdentifier") != identifier:
                continue
            value = node.get("value")
            if not isinstance(value, str):
                continue
            cleaned = _clean_text(value)
            if cleaned and cleaned not in seen:
                values.append(cleaned)
                seen.add(cleaned)
        return tuple(values)

    @classmethod
    def _record(
        cls,
        item: dict[str, object],
        matched_name: str,
    ) -> EUFoodAdditiveRecord:
        values = {
            identifier: cls._field_values(item, identifier)
            for identifier in (
                "displayName",
                "policyItemCode",
                "policyItemType",
                "policyItemStatus",
                "eNumber",
                "insNumber",
            )
        }
        name = values["displayName"][0] if values["displayName"] else ""
        code = values["policyItemCode"][0] if values["policyItemCode"] else ""
        if not name or not code:
            raise ValueError(
                "FIP returned a matching additive without a name or policy item code."
            )

        category_ids: list[str] = []
        legislation: list[str] = []
        for node in cls._nodes(item):
            identifier = node.get("valueIdentifier")
            if identifier == "foodCategoryRestriction":
                for category_id in cls._field_values(node, "foodCategoryId"):
                    if category_id not in category_ids:
                        category_ids.append(category_id)
            elif identifier == "legislation":
                text_values = cls._field_values(node, "legislationText")
                title_values = cls._field_values(node, "legislationTitle")
                citation = " — ".join(text_values + title_values)
                if citation and citation not in legislation:
                    legislation.append(citation)

        return EUFoodAdditiveRecord(
            name=name,
            policy_item_code=code,
            matched_name=matched_name,
            url=f"{PORTAL_URL}/details/{quote(code, safe='')}",
            e_number=values["eNumber"][0] if values["eNumber"] else None,
            ins_number=values["insNumber"][0] if values["insNumber"] else None,
            status=values["policyItemStatus"][0]
            if values["policyItemStatus"]
            else None,
            food_category_ids=tuple(category_ids),
            legislation=tuple(legislation),
        )

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        self._load_policy_items()
        retrieved_at = self._retrieved_at
        sources = (
            SourceReference(self.name, self.portal_url, retrieved_at),
            SourceReference(self.name, self.api_url, retrieved_at),
        )
        if self._load_error:
            return {
                "eu_regulation": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=sources,
                    notes=(self._load_error,),
                )
            }

        names = {
            normalized
            for name in (chemical.name, *alternate_names)
            if (normalized := _normalize(name))
        }
        matches: list[EUFoodAdditiveRecord] = []
        seen_codes: set[str] = set()
        try:
            for item in self._policy_items:
                item_names = self._field_values(item, "displayName") + (
                    self._field_values(item, "identifyingName")
                    + self._field_values(item, "synonyms")
                )
                matched_name = next(
                    (
                        name
                        for name in item_names
                        if _normalize(name) in names
                    ),
                    None,
                )
                item_types = self._field_values(item, "policyItemType")
                if (
                    matched_name is None
                    or (item_types and item_types[0].casefold() == "group")
                ):
                    continue
                record = self._record(item, matched_name)
                if record.policy_item_code not in seen_codes:
                    matches.append(record)
                    seen_codes.add(record.policy_item_code)
        except ValueError as error:
            return {
                "eu_regulation": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=sources,
                    notes=(str(error),),
                )
            }

        if matches:
            return {
                "eu_regulation": Finding(
                    status=FindingStatus.FOUND,
                    value=tuple(matches),
                    sources=sources,
                    notes=(
                        "Matched the chemical name or a reviewed synonym exactly "
                        "against the FIP food additive register. The register "
                        "does not provide CAS numbers; use-category IDs are "
                        "reported as supplied by FIP.",
                    ),
                )
            }

        return {
            "eu_regulation": Finding(
                status=FindingStatus.NOT_FOUND,
                sources=sources,
                notes=(
                    "No exact chemical name or reviewed-synonym match was found "
                    "in the FIP food additive register. FIP does not provide CAS "
                    "numbers in this search index.",
                ),
            )
        }
