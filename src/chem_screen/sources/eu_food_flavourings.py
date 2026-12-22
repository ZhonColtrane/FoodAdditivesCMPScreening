"""European Commission Food and Feed Information Portal flavouring source."""

from __future__ import annotations

from urllib.parse import quote, urlencode

from chem_screen.models import (
    ChemicalInput,
    EUFoodFlavouringRecord,
    Finding,
    FindingStatus,
    SourceReference,
)
from chem_screen.sources.eu_food_additives import (
    EUFoodAdditiveAdapter,
    _normalize,
)


PORTAL_URL = (
    "https://ec.europa.eu/food/food-feed-portal/"
    "screen/food-flavourings/search"
)
API_URL = (
    "https://ec.europa.eu/food/food-feed-portal/backend/api/policy-items?"
    + urlencode({"foodDomain": "fin", "authorisationType": "ffl_auth"})
)


def _normalize_cas(cas_rn: str) -> str:
    parts = cas_rn.strip().split("-")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        return cas_rn.strip().casefold()
    first_part = parts[0].lstrip("0") or "0"
    return f"{first_part}-{parts[1]}-{parts[2]}"


class EUFoodFlavouringAdapter(EUFoodAdditiveAdapter):
    name = "European Commission FIP Food Flavourings"
    api_url = API_URL
    portal_url = PORTAL_URL
    register_label = "food flavouring"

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
                "eu_flavourings": Finding(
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
        chemical_cas = _normalize_cas(chemical.cas_rn)
        matches: list[EUFoodFlavouringRecord] = []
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
                cas_numbers = self._field_values(item, "casNumber")
                matched_cas = next(
                    (
                        cas_number
                        for cas_number in cas_numbers
                        if _normalize_cas(cas_number) == chemical_cas
                    ),
                    None,
                )
                item_types = self._field_values(item, "policyItemType")
                if (
                    (matched_name is None and matched_cas is None)
                    or (item_types and item_types[0].casefold() == "group")
                ):
                    continue
                record = self._record(item, matched_name, matched_cas)
                if record.policy_item_code not in seen_codes:
                    matches.append(record)
                    seen_codes.add(record.policy_item_code)
        except ValueError as error:
            return {
                "eu_flavourings": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=sources,
                    notes=(str(error),),
                )
            }

        if matches:
            return {
                "eu_flavourings": Finding(
                    status=FindingStatus.FOUND,
                    value=tuple(matches),
                    sources=sources,
                    notes=(
                        "Matched the chemical name or a reviewed synonym exactly, "
                        "or matched its CAS RN, against the FIP food flavourings "
                        "register. The FL number is supplied by FIP in its eNumber "
                        "field.",
                    ),
                )
            }

        return {
            "eu_flavourings": Finding(
                status=FindingStatus.NOT_FOUND,
                sources=sources,
                notes=(
                    "No exact chemical name, reviewed-synonym, or CAS RN match "
                    "was found in the FIP food flavourings register.",
                ),
            )
        }

    @classmethod
    def _record(
        cls,
        item: dict[str, object],
        matched_name: str | None,
        matched_cas: str | None,
    ) -> EUFoodFlavouringRecord:
        values = {
            identifier: cls._field_values(item, identifier)
            for identifier in (
                "displayName",
                "policyItemCode",
                "eNumber",
                "coeNumber",
                "jecfaNumber",
                "casNumber",
            )
        }
        name = values["displayName"][0] if values["displayName"] else ""
        code = values["policyItemCode"][0] if values["policyItemCode"] else ""
        if not name or not code:
            raise ValueError(
                "FIP returned a matching flavouring without a name or policy item code."
            )

        return EUFoodFlavouringRecord(
            name=name,
            policy_item_code=code,
            matched_name=matched_name,
            matched_cas_rn=matched_cas,
            url=f"{PORTAL_URL}/details/{quote(code, safe='')}",
            fl_number=values["eNumber"][0] if values["eNumber"] else None,
            coe_number=values["coeNumber"][0] if values["coeNumber"] else None,
            jecfa_number=values["jecfaNumber"][0] if values["jecfaNumber"] else None,
            cas_numbers=values["casNumber"],
        )
