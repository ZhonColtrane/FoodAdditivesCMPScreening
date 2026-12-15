"""Generate a user-reviewable CSV of PubChem synonyms."""

from __future__ import annotations

import argparse
import csv
import json
from pathlib import Path
from typing import Sequence

from chem_screen.input import load_chemicals
from chem_screen.sources.pubchem import PubChemAdapter


DEFAULT_OUTPUT = Path("chemicalsWithSynonyms.csv")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Fetch PubChem synonyms into a reviewable CSV."
    )
    parser.add_argument("input", type=Path, help="CSV file with cas_rn and name columns")
    parser.add_argument(
        "--output",
        type=Path,
        default=DEFAULT_OUTPUT,
        help=f"Output CSV (defaults to {DEFAULT_OUTPUT})",
    )
    args = parser.parse_args(argv)
    if args.input.resolve() == args.output.resolve():
        parser.error("input and output CSV paths must be different")

    try:
        with args.input.open("r", encoding="utf-8-sig", newline="") as stream:
            chemicals = load_chemicals(stream)
        adapter = PubChemAdapter()
        with args.output.open("w", encoding="utf-8", newline="") as output:
            columns = (
                "cas_rn",
                "name",
                "synonyms",
                "synonyms_status",
                "synonyms_notes",
                "pubchem_source_url",
                "pubchem_retrieved_at",
            )
            writer = csv.DictWriter(output, fieldnames=columns)
            writer.writeheader()
            for chemical in chemicals:
                finding = adapter.lookup(chemical)["alternate_names"]
                synonyms = finding.value if isinstance(finding.value, tuple) else ()
                source = finding.sources[0] if finding.sources else None
                writer.writerow(
                    {
                        "cas_rn": chemical.cas_rn,
                        "name": chemical.name,
                        "synonyms": json.dumps(synonyms, ensure_ascii=False),
                        "synonyms_status": finding.status.value,
                        "synonyms_notes": json.dumps(
                            finding.notes,
                            ensure_ascii=False,
                        ),
                        "pubchem_source_url": source.url if source else "",
                        "pubchem_retrieved_at": source.retrieved_at if source else "",
                    }
                )
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
