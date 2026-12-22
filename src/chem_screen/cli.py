"""Command-line entry point."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import fields, replace
from pathlib import Path
from typing import Sequence, TextIO

from chem_screen.input import load_chemicals_with_synonyms
from chem_screen.models import (
    ChemicalReport,
    Finding,
    SourceReference,
)
from chem_screen.sources.canada import CanadaAdditiveAdapter
from chem_screen.sources.eu_food_additives import EUFoodAdditiveAdapter
from chem_screen.sources.eu_food_flavourings import EUFoodFlavouringAdapter
from chem_screen.sources.fenaroli import FenaroliHandbookAdapter
from chem_screen.sources.fsanz import FSANZAdapter
from chem_screen.sources.jecfa import JecfaAdapter
from chem_screen.sources.us_regulation import USRegulationAdapter

_FINDING_FIELDS = tuple(
    field.name for field in fields(ChemicalReport) if field.name != "chemical"
)
_CSV_OMITTED_FIELDS = frozenset({"food_status", "codex_gsfa", "fda_review"})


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
        if field in _CSV_OMITTED_FIELDS:
            continue
        fieldnames.extend(
            (f"{field}_status", f"{field}_value", f"{field}_notes")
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
            if field in _CSV_OMITTED_FIELDS:
                continue
            finding = serialized[field]
            row[f"{field}_status"] = _csv_cell(finding["status"])
            row[f"{field}_value"] = _csv_cell(finding["value"])
            row[f"{field}_notes"] = _csv_cell(finding["notes"])
        writer.writerow(row)


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Screen chemicals from a user-reviewed synonyms CSV."
    )
    parser.add_argument(
        "input",
        type=Path,
        help="Reviewed CSV produced by chem-synonyms (including the synonyms column)",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("results.csv"),
        help="Output file (.csv or .json; defaults to results.csv in the current directory)",
    )
    parser.add_argument(
        "--fenaroli-pdf",
        type=Path,
        help=(
            "Optional locally available PDF of Fenaroli's Handbook; only "
            "matching PDF page numbers are recorded"
        ),
    )
    args = parser.parse_args(argv)

    if args.output.suffix.lower() not in {".csv", ".json"}:
        parser.error("output file must have a .csv or .json extension")

    try:
        with args.input.open("r", encoding="utf-8-sig", newline="") as stream:
            chemicals = load_chemicals_with_synonyms(stream)
        fenaroli_findings = (
            FenaroliHandbookAdapter(args.fenaroli_pdf).lookup_many(
                tuple(
                    (reviewed.chemical, reviewed.synonyms)
                    for reviewed in chemicals
                )
            )
            if args.fenaroli_pdf
            else {}
        )
        fsanz_findings = FSANZAdapter().lookup_many(
            tuple(
                (reviewed.chemical, reviewed.synonyms)
                for reviewed in chemicals
            )
        )
        canada = CanadaAdditiveAdapter()
        eu_food_additives = EUFoodAdditiveAdapter()
        eu_food_flavourings = EUFoodFlavouringAdapter()
        jecfa = JecfaAdapter()
        us_regulation = USRegulationAdapter()
        reports: list[ChemicalReport] = []
        for reviewed in chemicals:
            chemical = reviewed.chemical
            report = ChemicalReport.unchecked(chemical)
            source_refs = (
                (
                    SourceReference(
                        name="PubChem",
                        url=reviewed.pubchem_source_url,
                        retrieved_at=reviewed.pubchem_retrieved_at,
                    ),
                )
                if reviewed.pubchem_source_url
                else ()
            )
            findings = {
                "alternate_names": Finding(
                    status=reviewed.synonyms_status,
                    value=reviewed.synonyms,
                    sources=source_refs,
                    notes=reviewed.synonyms_notes
                    + ("Loaded from the user-reviewed synonyms CSV.",),
                )
            }
            findings.update(
                canada.lookup(chemical, alternate_names=reviewed.synonyms)
            )
            findings.update(
                jecfa.lookup(chemical, alternate_names=reviewed.synonyms)
            )
            findings.update(
                eu_food_additives.lookup(
                    chemical,
                    alternate_names=reviewed.synonyms,
                )
            )
            findings.update(
                eu_food_flavourings.lookup(
                    chemical,
                    alternate_names=reviewed.synonyms,
                )
            )
            findings.update(fenaroli_findings.get(chemical.cas_rn, {}))
            findings.update(fsanz_findings.get(chemical.cas_rn, {}))
            findings.update(
                us_regulation.lookup(chemical, alternate_names=reviewed.synonyms)
            )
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
