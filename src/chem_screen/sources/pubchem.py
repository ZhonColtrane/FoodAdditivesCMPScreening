"""PubChem PUG REST source adapter."""

from __future__ import annotations

from datetime import date
import json
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen

from chem_screen.models import (
    ChemicalInput,
    Finding,
    FindingStatus,
    SourceReference,
)


class PubChemAdapter:
    name = "PubChem"

    def lookup(self, chemical: ChemicalInput) -> dict[str, Finding[object]]:
        cas_rn = chemical.cas_rn.strip()
        api_url = (
            "https://pubchem.ncbi.nlm.nih.gov/rest/pug/compound/name/"
            f"{quote(cas_rn, safe='')}/synonyms/JSON"
        )
        request = Request(api_url, headers={"Accept": "application/json"})
        retrieved_at = date.today().isoformat()

        try:
            with urlopen(request, timeout=15) as response:
                payload = json.loads(response.read().decode("utf-8"))
        except HTTPError as error:
            if error.code == 404:
                return {
                    "alternate_names": Finding(
                        status=FindingStatus.NOT_FOUND,
                        sources=(SourceReference(self.name, api_url, retrieved_at),),
                        notes=("PubChem returned no compound for this CAS RN.",),
                    )
                }
            return {
                "alternate_names": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=(SourceReference(self.name, api_url, retrieved_at),),
                    notes=(f"PubChem request failed with HTTP status {error.code}.",),
                )
            }
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            return {
                "alternate_names": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=(SourceReference(self.name, api_url, retrieved_at),),
                    notes=(f"PubChem request failed: {error}.",),
                )
            }

        records = (
            payload.get("InformationList", {}).get("Information", [])
            if isinstance(payload, dict)
            else []
        )
        synonyms: list[str] = []
        seen: set[str] = set()
        for record in records:
            if not isinstance(record, dict):
                continue
            for synonym in record.get("Synonym", []):
                if not isinstance(synonym, str):
                    continue
                cleaned = synonym.strip()
                key = cleaned.casefold()
                if cleaned and key not in seen:
                    seen.add(key)
                    synonyms.append(cleaned)

        if not synonyms:
            return {
                "alternate_names": Finding(
                    status=FindingStatus.NOT_FOUND,
                    sources=(SourceReference(self.name, api_url, retrieved_at),),
                    notes=("PubChem returned no synonyms for this CAS RN.",),
                )
            }

        return {
            "alternate_names": Finding(
                status=FindingStatus.FOUND,
                value=tuple(synonyms),
                sources=(SourceReference(self.name, api_url, retrieved_at),),
                notes=(),
            )
        }
