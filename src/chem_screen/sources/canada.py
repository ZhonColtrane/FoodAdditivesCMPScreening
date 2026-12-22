"""Health Canada permitted food additive list adapter."""

from __future__ import annotations

from datetime import date
from html.parser import HTMLParser
import re
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from chem_screen.models import (
    AdditivePermission,
    ChemicalInput,
    Finding,
    FindingStatus,
    SourceReference,
)


LISTS = (
    ("1", "List of Permitted Anticaking Agents", "1-anticaking-agents.html"),
    ("2", "List of Permitted Flour Treatment Agents", "2-bleaching-maturing-dough-conditioning-agents.html"),
    ("3", "List of Permitted Food Colours", "3-colouring-agents.html"),
    ("4", "List of Permitted Emulsifying, Gelling, Stabilizing or Thickening Agents", "4-emulsifying-gelling-stabilizing-thickening-agents.html"),
    ("5", "List of Permitted Food Enzymes", "5-enzymes.html"),
    ("6", "List of Permitted Firming Agents", "6-firming-agents.html"),
    ("7", "List of Permitted Glazing Agents", "7-glazing-polishing-agents.html"),
    ("8", "List of Permitted Food Additives with Other Purposes of Use", "8-other-accepted-uses.html"),
    ("9", "List of Permitted Sweeteners", "9-sweeteners.html"),
    ("10", "List of Permitted Acidity Regulators and Acid-Reacting Materials", "10-adjusting-agents.html"),
    ("11", "List of Permitted Preservatives", "11-preservatives.html"),
    ("12", "List of Permitted Sequestering Agents", "12-sequestering-agents.html"),
    ("13", "List of Permitted Starch-Modifying Agents", "13-starch-modifying-agents.html"),
    ("14", "List of Permitted Yeast Foods", "14-yeast-foods.html"),
    ("15", "List of Permitted Solvents", "15-carrier-extraction-solvents.html"),
)

BASE_URL = (
    "https://www.canada.ca/en/health-canada/services/food-nutrition/"
    "food-safety/food-additives/lists-permitted/"
)


class _TableParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[list[str]] = []
        self._row: list[str] | None = None
        self._cell: list[str] | None = None

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag == "tr":
            self._row = []
        elif tag == "td" and self._row is not None:
            self._cell = []

    def handle_endtag(self, tag: str) -> None:
        if tag == "td" and self._row is not None and self._cell is not None:
            text = " ".join("".join(self._cell).split())
            self._row.append(text)
            self._cell = None
        elif tag == "tr" and self._row is not None:
            if self._row:
                self.rows.append(self._row)
            self._row = None

    def handle_data(self, data: str) -> None:
        if self._cell is not None:
            self._cell.append(data)


class CanadaAdditiveAdapter:
    name = "Health Canada"

    def __init__(self) -> None:
        self._list_rows: dict[str, tuple[tuple[str, ...], ...]] = {}
        self._list_errors: dict[str, str] = {}

    @staticmethod
    def _normalize(value: str) -> str:
        return " ".join(
            re.sub(r"[^a-z0-9]+", " ", value.casefold()).split()
        )

    @classmethod
    def _cell_matches_name(cls, cell: str, names: set[str]) -> str | None:
        normalized_cell = cls._normalize(cell)
        if normalized_cell in names:
            return normalized_cell

        for name in names:
            if len(name) >= 4 and re.search(
                rf"(?<![a-z0-9]){re.escape(name)}(?![a-z0-9])",
                normalized_cell,
            ):
                return name
        return None

    def lookup(
        self,
        chemical: ChemicalInput,
        alternate_names: tuple[str, ...] = (),
    ) -> dict[str, Finding[object]]:
        retrieved_at = date.today().isoformat()
        sources = tuple(
            SourceReference(self.name, BASE_URL + filename, retrieved_at)
            for _, _, filename in LISTS
        )
        names = {
            self._normalize(name)
            for name in (chemical.name, *alternate_names)
            if len(self._normalize(name)) >= 4
        }
        cas_rn = chemical.cas_rn.strip()

        matches: list[AdditivePermission] = []
        seen_matches: set[tuple[str, str | None]] = set()
        failures: list[str] = []

        for list_number, list_name, filename in LISTS:
            url = BASE_URL + filename
            if filename not in self._list_rows and filename not in self._list_errors:
                request = Request(url, headers={"Accept": "text/html"})
                try:
                    with urlopen(request, timeout=20) as response:
                        html = response.read().decode("utf-8", errors="replace")
                except HTTPError as error:
                    self._list_errors[filename] = (
                        f"List {list_number}: HTTP {error.code}"
                    )
                except (URLError, TimeoutError) as error:
                    self._list_errors[filename] = f"List {list_number}: {error}"
                else:
                    parser = _TableParser()
                    parser.feed(html)
                    self._list_rows[filename] = tuple(
                        tuple(row) for row in parser.rows
                    )

            if filename in self._list_errors:
                failures.append(self._list_errors[filename])
                continue

            for row in self._list_rows[filename]:
                if not row:
                    continue
                matched_name = None
                for cell in row:
                    cell_name = self._cell_matches_name(cell, names)
                    if cell_name is not None:
                        matched_name = cell_name
                        break
                if matched_name is None:
                    cas_match = cas_rn and cas_rn.casefold() in " ".join(row).casefold()
                    if cas_match:
                        matched_name = self._normalize(chemical.name)
                if matched_name is None:
                    continue

                item = None
                for cell in row[:3]:
                    if re.match(r"^[A-Z]\.\d+$", cell.strip()):
                        item = cell.strip()
                        break
                if item is None:
                    item = matched_name
                match_key = (list_name, item)
                if match_key in seen_matches:
                    continue
                seen_matches.add(match_key)

                if len(row) > 4 and row[3].strip().casefold() == "n/a":
                    permitted_food_index = 4
                    level_index = 6
                else:
                    permitted_food_index = 3
                    level_index = 5
                permitted_food_text = (
                    row[permitted_food_index].strip()
                    if permitted_food_index < len(row)
                    else ""
                )
                permitted_foods = (
                    tuple(part.strip() for part in permitted_food_text.split(";") if part.strip())
                    if permitted_food_text and permitted_food_text.casefold() != "n/a"
                    else ()
                )
                conditions = (
                    tuple(part.strip() for part in row[level_index].split(";") if part.strip())
                    if len(row) > level_index
                    else ()
                )
                maximum_level = (
                    row[level_index].strip()
                    if len(row) > level_index and row[level_index].strip()
                    else None
                )
                matches.append(
                    AdditivePermission(
                        list_name=list_name,
                        item=item,
                        permitted_foods=permitted_foods,
                        maximum_level=maximum_level,
                        conditions=conditions,
                        subsidiary_dye=None,
                    )
                )

        if failures:
            return {
                "permitted_food_additives": Finding(
                    status=FindingStatus.INCONCLUSIVE,
                    sources=sources,
                    notes=(
                        "Health Canada list checks incomplete: "
                        + "; ".join(failures),
                    ),
                )
            }

        if matches:
            return {
                "permitted_food_additives": Finding(
                    status=FindingStatus.FOUND,
                    value=tuple(matches),
                    sources=sources,
                    notes=("Matched the food additive name in Health Canada's permitted lists.",),
                )
            }

        return {
            "permitted_food_additives": Finding(
                status=FindingStatus.NOT_FOUND,
                sources=sources,
                notes=("No match for the chemical name was found in all 15 Health Canada permitted lists.",),
            )
        }
