"""CSV input loading and CAS Registry Number validation."""

from __future__ import annotations

import csv
import re
from typing import TextIO

from chem_screen.models import ChemicalInput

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
