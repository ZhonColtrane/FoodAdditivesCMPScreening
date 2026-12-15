"""CSV input loading and CAS Registry Number validation."""

from __future__ import annotations

import csv
import json
import re
from typing import TextIO

from chem_screen.models import ChemicalInput, ChemicalWithSynonyms, FindingStatus

_CAS_RN_PATTERN = re.compile(r"^\d{2,7}-\d{2}-\d$")


def is_valid_cas_rn(cas_rn: str) -> bool:
    if not _CAS_RN_PATTERN.fullmatch(cas_rn):
        return False

    digits = cas_rn.replace("-", "")
    check_digit = int(digits[-1])
    weighted_sum = sum(
        int(digit) * weight
        for weight, digit in enumerate(reversed(digits[:-1]), start=1)
    )
    return weighted_sum % 10 == check_digit


def load_chemicals(stream: TextIO) -> list[ChemicalInput]:
    reader = csv.DictReader(stream)
    required_columns = {"cas_rn", "name"}
    columns = set(reader.fieldnames or ())
    missing_columns = required_columns - columns
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"CSV is missing required column(s): {missing}")

    chemicals: list[ChemicalInput] = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise ValueError(f"CSV line {line_number} has more values than headers")

        cas_rn = (row.get("cas_rn") or "").strip()
        name = (row.get("name") or "").strip()
        if not cas_rn:
            raise ValueError(f"CSV line {line_number} has an empty cas_rn")
        if not is_valid_cas_rn(cas_rn):
            raise ValueError(f"CSV line {line_number} has an invalid CAS RN: {cas_rn}")
        if not name:
            raise ValueError(f"CSV line {line_number} has an empty name")

        chemicals.append(ChemicalInput(cas_rn=cas_rn, name=name))

    return chemicals


def load_chemicals_with_synonyms(
    stream: TextIO,
) -> list[ChemicalWithSynonyms]:
    reader = csv.DictReader(stream)
    required_columns = {
        "cas_rn",
        "name",
        "synonyms",
        "synonyms_status",
        "synonyms_notes",
        "pubchem_source_url",
        "pubchem_retrieved_at",
    }
    columns = set(reader.fieldnames or ())
    missing_columns = required_columns - columns
    if missing_columns:
        missing = ", ".join(sorted(missing_columns))
        raise ValueError(f"CSV is missing required column(s): {missing}")

    chemicals: list[ChemicalWithSynonyms] = []
    for line_number, row in enumerate(reader, start=2):
        if None in row:
            raise ValueError(f"CSV line {line_number} has more values than headers")

        cas_rn = (row.get("cas_rn") or "").strip()
        name = (row.get("name") or "").strip()
        if not cas_rn:
            raise ValueError(f"CSV line {line_number} has an empty cas_rn")
        if not is_valid_cas_rn(cas_rn):
            raise ValueError(f"CSV line {line_number} has an invalid CAS RN: {cas_rn}")
        if not name:
            raise ValueError(f"CSV line {line_number} has an empty name")

        raw_synonyms = (row.get("synonyms") or "").strip()
        try:
            parsed_synonyms = json.loads(raw_synonyms)
        except json.JSONDecodeError as error:
            raise ValueError(
                f"CSV line {line_number} has invalid JSON in synonyms"
            ) from error
        if not isinstance(parsed_synonyms, list) or not all(
            isinstance(synonym, str) for synonym in parsed_synonyms
        ):
            raise ValueError(
                f"CSV line {line_number} synonyms must be a JSON array of strings"
            )
        synonyms: list[str] = []
        seen_synonyms: set[str] = set()
        for synonym in parsed_synonyms:
            cleaned = synonym.strip()
            key = cleaned.casefold()
            if cleaned and key not in seen_synonyms:
                synonyms.append(cleaned)
                seen_synonyms.add(key)

        try:
            synonyms_status = FindingStatus(
                (row.get("synonyms_status") or "").strip()
            )
        except ValueError as error:
            raise ValueError(
                f"CSV line {line_number} has an invalid synonyms_status"
            ) from error

        try:
            notes_value = json.loads(row.get("synonyms_notes") or "[]")
        except json.JSONDecodeError as error:
            raise ValueError(
                f"CSV line {line_number} has invalid JSON in synonyms_notes"
            ) from error
        if not isinstance(notes_value, list) or not all(
            isinstance(note, str) for note in notes_value
        ):
            raise ValueError(
                f"CSV line {line_number} synonyms_notes must be a JSON array of strings"
            )

        chemicals.append(
            ChemicalWithSynonyms(
                chemical=ChemicalInput(cas_rn=cas_rn, name=name),
                synonyms=tuple(synonyms),
                synonyms_status=synonyms_status,
                synonyms_notes=tuple(notes_value),
                pubchem_source_url=(row.get("pubchem_source_url") or "").strip()
                or None,
                pubchem_retrieved_at=(row.get("pubchem_retrieved_at") or "").strip()
                or None,
            )
        )

    return chemicals
