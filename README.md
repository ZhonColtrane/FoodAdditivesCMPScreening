# Chemical Regulatory Screen

A Python CLI scaffold for collecting source-backed information about chemicals
identified by CAS Registry Number (CAS RN) and name. The initial version
validates CSV input and produces a JSON report whose findings are marked
`not_checked`. It does not yet query external websites or make regulatory
determinations.

## Requirements

- Python 3.11 or newer

## Install

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -e .
```

## Input and output

Create a UTF-8 CSV with the exact headers `cas_rn,name`:

```csv
cas_rn,name
50-00-0,Formaldehyde
64-17-5,Ethanol
```

Run the screen and write JSON to a file:

```powershell
chem-screen chemicals.csv --output results.json
```

Omit `--output` to print the JSON report to standard output. Each chemical
report has structured fields for:

- Alternate names and food status
- Permitted food additive entries, including list/item, permitted foods,
  maximum level, conditions, and subsidiary-dye status
- Codex GSFA provisions and JECFA ADI
- Fenaroli's Handbook listing and FEMA number
- FDA review, FSANZ regulation, and EU regulation

Every finding has a status, a value when known, source references, and notes.
`not_checked` means no configured source has checked that field; it must not be
interpreted as a negative result. Future source adapters should record the
specific page/API URL and retrieval date for each finding. Prefer official
regulatory databases and documented APIs where available, and respect their
terms of use and rate limits.

## Development

Run the standard-library test suite:

```powershell
py -m unittest discover -s tests -v
```

Source adapters are defined by the `SourceAdapter` protocol in
`src/chem_screen/sources/base.py`. Implementations should be added and tested
individually before being wired into the CLI.
