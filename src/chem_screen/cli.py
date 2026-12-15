"""Command-line entry point."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import fields, replace
from pathlib import Path
from typing import Sequence, TextIO

from chem_screen.input import load_chemicals
from chem_screen.models import ChemicalReport
from chem_screen.sources.pubchem import PubChemAdapter
from chem_screen.sources.canada import CanadaAdditiveAdapter

_FINDING_FIELDS = tuple(
    field.name for field in fields(ChemicalReport) if field.name != "chemical"
)


def _write_json_reports(reports: list[ChemicalReport], output: TextIO) -> None:
    json.dump([report.to_dict() for report in reports], output, indent=2)
    output.write("\n")


def _csv_cell(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, (dict, list)):
        return json.dumps(value, ensure_ascii=False)
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _write_csv_reports(reports: list[ChemicalReport], output: TextIO) -> None:
    fieldnames = ["cas_rn", "name"]
    for field in _FINDING_FIELDS:
        fieldnames.extend(
            (f"{field}_status", f"{field}_value", f"{field}_sources", f"{field}_notes")
        )

    writer = csv.DictWriter(output, fieldnames=fieldnames)
    writer.writeheader()
    for report in reports:
        serialized = report.to_dict()
        row: dict[str, str] = {
            "cas_rn": report.chemical.cas_rn,
            "name": report.chemical.name,
        }
        for field in _FINDING_FIELDS:
            finding = serialized[field]
            row[f"{field}_status"] = _csv_cell(finding["status"])
            row[f"{field}_value"] = _csv_cell(finding["value"])
            row[f"{field}_sources"] = _csv_cell(finding["sources"])
            row[f"{field}_notes"] = _csv_cell(finding["notes"])
        writer.writerow(row)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Validate chemical CSV input and write a screening report."
    )
    parser.add_argument("input", type=Path, help="CSV file with cas_rn and name columns")
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results.csv"),
        help="Output file (.csv or .json; defaults to results.csv in the current directory)",
    )
    args = parser.parse_args(argv)

    if args.output.suffix.lower() not in {".csv", ".json"}:
        parser.error("output file must have a .csv or .json extension")

    try:
        with args.input.open("r", encoding="utf-8-sig", newline="") as stream:
            chemicals = load_chemicals(stream)
        pubchem = PubChemAdapter()
        canada = CanadaAdditiveAdapter()
        reports: list[ChemicalReport] = []
        for chemical in chemicals:
            report = ChemicalReport.unchecked(chemical)
            findings = pubchem.lookup(chemical)
            alternate_names = findings["alternate_names"].value
            names = (
                tuple(alternate_names)
                if isinstance(alternate_names, tuple)
                else ()
            )
            findings.update(canada.lookup(chemical, alternate_names=names))
            reports.append(replace(report, **findings))

        with args.output.open("w", encoding="utf-8", newline="") as output:
            if args.output.suffix.lower() == ".json":
                _write_json_reports(reports, output)
            else:
                _write_csv_reports(reports, output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
