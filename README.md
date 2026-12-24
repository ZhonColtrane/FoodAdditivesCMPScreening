# Chemical Regulatory Screen

A Python app and CLI for collecting source-backed information about chemicals
identified by CAS Registry Number (CAS RN) and name. It validates CSV input
and records findings from configured public data sources; a finding is not
itself a regulatory determination.

## Requirements

- Python 3.11 or newer

## Desktop app (Windows)

Build the standalone GUI executable from the repository folder in Command
Prompt:

```text
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e ".[build]"
.venv\Scripts\pyinstaller.exe --noconfirm --onefile --windowed --name ChemicalRegulatoryScreen --distpath . --workpath build\pyinstaller --specpath build run_gui.py
```

Double-click `ChemicalRegulatoryScreen.exe` to open the app. Choose whether to
fetch synonyms from `chemicals.csv` or screen the reviewed
`chemicalsWithSynonyms.csv`. The app asks before replacing files and supports
an optional local Fenaroli handbook PDF for screening. A progress indicator
shows the current chemical and data source during lookups. Review the generated
synonyms CSV before running the screening workflow. Keep the executable beside
the CSV files, or browse to the files in the app.

## Install

```text
py -m venv .venv
.venv\Scripts\python.exe -m pip install -e .
```

## Input and output

Create a UTF-8 CSV with the exact headers `cas_rn,name`:

```csv
cas_rn,name
24634-61-5,Potassium sorbate
532-32-1,Sodium benzoate
```

First fetch PubChem synonyms into the review file:

```text
.venv\Scripts\chem-synonyms.exe chemicals.csv
```

This creates `chemicalsWithSynonyms.csv`, with one row per chemical and a
JSON-array `synonyms` cell. Review that column, remove incorrect names, and add
any missing names before continuing. The PubChem status, notes, source URL, and
retrieval date columns are retained as lookup metadata.

Run the separate screening command only after reviewing the synonym file:

```text
.venv\Scripts\chem-screen.exe chemicalsWithSynonyms.csv
```

It writes `results.csv` by default; choose another CSV path or JSON output with:

```text
.venv\Scripts\chem-screen.exe chemicalsWithSynonyms.csv --output screening-results.json
```

The screening CSV has one row per chemical and a value column for each
included finding. Confirmed no-match results are written as `No`; unchecked
and inconclusive results are labeled explicitly. Structured values are
JSON-encoded within their cells. The CSV omits `food_status`, `codex_gsfa`,
and `fda_review` entirely. JSON output retains statuses, notes, source
references, and all findings. The report covers:

- Alternate names and food status
- Permitted food additive entries, including list/item, permitted foods,
  maximum level, conditions, and subsidiary-dye status
- Codex GSFA provisions and JECFA ADI
- Fenaroli's Handbook listing and FEMA number
- U.S. CFR sections and FDA inventory entries, FDA review, FSANZ regulation,
  and EU regulation

Every finding has a status, a value when known, source references, and notes.
`not_checked` means no configured source has checked that field; it must not be
interpreted as a negative result. Future source adapters should record the
specific page/API URL and retrieval date for each finding. Prefer official
regulatory databases and documented APIs where available, and respect their
terms of use and rate limits.

## Development

Run the standard-library test suite:

```text
.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Source adapters are defined by the `SourceAdapter` protocol in
`src/chem_screen/sources/base.py`. Implementations should be added and tested
individually before being wired into the CLI.

`chem-synonyms` uses the PubChem PUG REST synonyms endpoint. Network or lookup
failures are recorded in the review CSV; the later screening command uses the
synonym list as reviewed and does not query PubChem again.

The CLI also checks the chemical name against all 15 Health Canada Lists of
Permitted Food Additives for the `permitted_food_additives` finding.

The CLI searches the European Commission Food and Feed Information Portal
food additive register for an exact match to the chemical name or a reviewed
synonym. `eu_regulation` contains the FIP record link, E/INS numbers,
use-category IDs, and associated legislation for each match. The FIP search
index does not provide CAS numbers, so a missing name match is not a
CAS-based determination. This register reports additive authorisations and
uses, not pending application dossiers.

The CLI also searches the FIP food flavourings register by exact chemical
name, reviewed synonym, or CAS RN. `eu_flavourings` contains matching record
links and FL, CoE, JECFA, and CAS identifiers when FIP supplies them. The
register's FL number is returned by its API in the `eNumber` field.

To search a locally available, authorized PDF of Fenaroli's Handbook, pass it
with `--fenaroli-pdf`. The `fenarolis_handbook` finding records the edition
and PDF page numbers for exact name, reviewed-synonym, or CAS matches; it does
not copy book text into the results. Without this option, the finding remains
`not_checked`. The PDF is not included in the repository.

The CLI searches the latest Federal Register of Legislation text for FSANZ
Food Standards Code Schedules 15, 16, and 18. `fsanz_regulation` records exact
name, reviewed-synonym, and CAS matches with schedule links. A match does not
establish that a particular use is permitted; check any applicable conditions
and limits in the legislation.

The CLI checks JECFA by CAS RN and the complete PubChem synonym set. JECFA
findings include monograph name, JECFA number, functional class, ADI, review
status and year, per-capita intake when explicitly reported in the linked
toxicology monograph, and evaluation report links. If JECFA does not provide
a number or intake value, the value remains empty and the finding notes the
limitation rather than inferring one.

The U.S. finding searches Title 21 of the eCFR and the FDA Food Ingredient and
Packaging Inventories. It reports matching FDA datasets and identified CFR
sections with links. FDA notes that its Substances Added to Food inventory is
partial and that inclusion alone does not mean FDA approval or evaluation.
