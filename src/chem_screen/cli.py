"""Command-line entry point."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Sequence, TextIO

from chem_screen.input import load_chemicals
from chem_screen.models import ChemicalReport


def _write_reports(reports: list[ChemicalReport], output: TextIO) -> None:
    json.dump([report.to_dict() for report in reports], output, indent=2)
    output.write("\n")


def main(argv: Sequence[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        description="Validate chemical CSV input and generate an unchecked JSON report."
    )
    parser.add_argument("input", type=Path, help="CSV file with cas_rn and name columns")
    parser.add_argument(
        "--output",
        type=Path,
        help="JSON output file (defaults to standard output)",
    )
    args = parser.parse_args(argv)

    try:
        with args.input.open("r", encoding="utf-8-sig", newline="") as stream:
            chemicals = load_chemicals(stream)
        reports = [ChemicalReport.unchecked(chemical) for chemical in chemicals]

        if args.output is None:
            _write_reports(reports, sys.stdout)
        else:
            with args.output.open("w", encoding="utf-8", newline="") as output:
                _write_reports(reports, output)
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
