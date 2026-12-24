"""Command-line entry point."""

from __future__ import annotations

import argparse
import csv
import json
from collections.abc import Callable
from dataclasses import fields, replace
from pathlib import Path
from typing import Sequence, TextIO

from chem_screen.input import load_chemicals_with_synonyms
from chem_screen.models import (
    ChemicalReport,
    Finding,
    FindingStatus,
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


def run_screening(
    input_path: Path,
    output_path: Path,
    fenaroli_pdf: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> None:
    if output_path.suffix.lower() not in {".csv", ".json"}:
        raise ValueError("output file must have a .csv or .json extension")

    if progress is not None:
        progress("Reading reviewed chemicals...")
    with input_path.open("r", encoding="utf-8-sig", newline="") as stream:
        chemicals = load_chemicals_with_synonyms(stream)
    if progress is not None:
        progress(f"Loaded {len(chemicals)} chemicals.")
    if progress is not None and fenaroli_pdf:
        progress("Searching the supplied handbook PDF...")
    fenaroli_findings = (
        FenaroliHandbookAdapter(fenaroli_pdf).lookup_many(
            tuple(
                (reviewed.chemical, reviewed.synonyms)
                for reviewed in chemicals
            )
        )
        if fenaroli_pdf
        else {}
    )
    if progress is not None:
        progress("Checking FSANZ schedules for all chemicals...")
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
    for index, reviewed in enumerate(chemicals, start=1):
        chemical = reviewed.chemical
        chemical_progress = f"Screening {index}/{len(chemicals)}"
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
        if progress is not None:
            progress(f"{chemical_progress}: Health Canada - {chemical.name}")
        findings.update(
            canada.lookup(chemical, alternate_names=reviewed.synonyms)
        )
        if progress is not None:
            progress(f"{chemical_progress}: JECFA - {chemical.name}")
        findings.update(
            jecfa.lookup(chemical, alternate_names=reviewed.synonyms)
        )
        if progress is not None:
            progress(f"{chemical_progress}: EU food additives - {chemical.name}")
        findings.update(
            eu_food_additives.lookup(
                chemical,
                alternate_names=reviewed.synonyms,
            )
        )
        if progress is not None:
            progress(f"{chemical_progress}: EU food flavourings - {chemical.name}")
        findings.update(
            eu_food_flavourings.lookup(
                chemical,
                alternate_names=reviewed.synonyms,
            )
        )
        findings.update(fenaroli_findings.get(chemical.cas_rn, {}))
        findings.update(fsanz_findings.get(chemical.cas_rn, {}))
        if progress is not None:
            progress(f"{chemical_progress}: U.S. FDA and eCFR - {chemical.name}")
        findings.update(
            us_regulation.lookup(chemical, alternate_names=reviewed.synonyms)
        )
        reports.append(replace(report, **findings))

    with output_path.open("w", encoding="utf-8", newline="") as output:
        if output_path.suffix.lower() == ".json":
            _write_json_reports(reports, output)
        else:
            _write_csv_reports(reports, output)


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


def _csv_finding_value(status: FindingStatus, value: object) -> str:
    if status is FindingStatus.NOT_FOUND:
        return "No"
    if status is FindingStatus.NOT_CHECKED:
        return "Not checked"
    if status is FindingStatus.INCONCLUSIVE:
        return "Inconclusive"
    if status is FindingStatus.NOT_APPLICABLE:
        return "Not applicable"
    return _csv_cell(value)


def _write_csv_reports(reports: list[ChemicalReport], output: TextIO) -> None:
    fieldnames = ["cas_rn", "name"]
    for field in _FINDING_FIELDS:
        if field in _CSV_OMITTED_FIELDS:
            continue
        fieldnames.append(f"{field}_value")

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
            row[f"{field}_value"] = _csv_finding_value(
                FindingStatus(finding["status"]),
                finding["value"],
            )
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

    try:
        run_screening(args.input, args.output, args.fenaroli_pdf)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
