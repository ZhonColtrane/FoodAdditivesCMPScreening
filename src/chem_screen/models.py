"""Data models for chemical screening input and findings."""

from __future__ import annotations

from dataclasses import dataclass, fields, is_dataclass
from enum import Enum
from typing import Generic, TypeVar


class FindingStatus(str, Enum):
    NOT_CHECKED = "not_checked"
    FOUND = "found"
    NOT_FOUND = "not_found"
    NOT_APPLICABLE = "not_applicable"
    INCONCLUSIVE = "inconclusive"


T = TypeVar("T")


@dataclass(frozen=True)
class ChemicalInput:
    cas_rn: str
    name: str


@dataclass(frozen=True)
class ChemicalWithSynonyms:
    chemical: ChemicalInput
    synonyms: tuple[str, ...]
    synonyms_status: FindingStatus
    synonyms_notes: tuple[str, ...] = ()
    pubchem_source_url: str | None = None
    pubchem_retrieved_at: str | None = None


@dataclass(frozen=True)
class SourceReference:
    name: str
    url: str
    retrieved_at: str | None = None


@dataclass(frozen=True)
class Finding(Generic[T]):
    status: FindingStatus = FindingStatus.NOT_CHECKED
    value: T | None = None
    sources: tuple[SourceReference, ...] = ()
    notes: tuple[str, ...] = ()


@dataclass(frozen=True)
class FoodStatusInfo:
    classification: str
    details: str | None = None


@dataclass(frozen=True)
class AdditivePermission:
    list_name: str
    item: str | None = None
    permitted_foods: tuple[str, ...] = ()
    maximum_level: str | None = None
    conditions: tuple[str, ...] = ()
    subsidiary_dye: bool | None = None


@dataclass(frozen=True)
class CodexProvision:
    food_category: str
    provision: str | None = None
    maximum_level: str | None = None
    notes: str | None = None


@dataclass(frozen=True)
class JecfaADI:
    value: str
    unit: str | None = None
    qualifier: str | None = None
    group: str | None = None
    monograph_name: str | None = None
    jecfa_number: str | None = None
    functional_class: str | None = None
    review_status: str | None = None
    review_year: str | None = None
    per_capita_intake: str | None = None
    toxicology_monograph_url: str | None = None
    per_capita_intake_source_url: str | None = None
    evaluation_report_url: str | None = None


@dataclass(frozen=True)
class HandbookListing:
    listed: bool
    edition: str | None = None
    entry: str | None = None


@dataclass(frozen=True)
class FDAReview:
    program: str
    identifier: str | None = None
    outcome: str | None = None
    date: str | None = None
    details: str | None = None


@dataclass(frozen=True)
class FSANZScheduleMatch:
    schedule_number: int
    schedule_id: str
    title: str
    matched_term: str
    matched_by: str
    url: str


@dataclass(frozen=True)
class RegulatoryInfo:
    regulatory_status: str
    details: str | None = None
    schedule_matches: tuple[FSANZScheduleMatch, ...] = ()


@dataclass(frozen=True)
class EUFoodAdditiveRecord:
    name: str
    policy_item_code: str
    matched_name: str
    url: str
    e_number: str | None = None
    ins_number: str | None = None
    status: str | None = None
    food_category_ids: tuple[str, ...] = ()
    legislation: tuple[str, ...] = ()


@dataclass(frozen=True)
class EUFoodFlavouringRecord:
    name: str
    policy_item_code: str
    matched_name: str | None
    matched_cas_rn: str | None
    url: str
    fl_number: str | None = None
    coe_number: str | None = None
    jecfa_number: str | None = None
    cas_numbers: tuple[str, ...] = ()


@dataclass(frozen=True)
class CFRReference:
    section: str
    heading: str | None
    url: str
    excerpt: str | None = None


@dataclass(frozen=True)
class FDAInventoryEntry:
    inventory: str
    substance_name: str
    cas_rn: str | None = None
    technical_effects: str | None = None
    cfr_sections: tuple[str, ...] = ()
    url: str | None = None


@dataclass(frozen=True)
class FDAInventorySearch:
    dataset: str
    result_count: int
    url: str


@dataclass(frozen=True)
class USRegulatoryInfo:
    cfr_sections: tuple[CFRReference, ...] = ()
    fda_inventory_entries: tuple[FDAInventoryEntry, ...] = ()
    fda_inventory_searches: tuple[FDAInventorySearch, ...] = ()


@dataclass(frozen=True)
class ChemicalReport:
    chemical: ChemicalInput
    alternate_names: Finding[tuple[str, ...]]
    food_status: Finding[FoodStatusInfo]
    permitted_food_additives: Finding[tuple[AdditivePermission, ...]]
    codex_gsfa: Finding[tuple[CodexProvision, ...]]
    jecfa_adi: Finding[JecfaADI]
    fenarolis_handbook: Finding[HandbookListing]
    fema_numbers: Finding[tuple[int, ...]]
    fda_review: Finding[tuple[FDAReview, ...]]
    fsanz_regulation: Finding[RegulatoryInfo]
    eu_regulation: Finding[tuple[EUFoodAdditiveRecord, ...]]
    eu_flavourings: Finding[tuple[EUFoodFlavouringRecord, ...]]
    us_regulation: Finding[USRegulatoryInfo]

    @classmethod
    def unchecked(cls, chemical: ChemicalInput) -> ChemicalReport:
        return cls(
            chemical=chemical,
            alternate_names=Finding(),
            food_status=Finding(),
            permitted_food_additives=Finding(),
            codex_gsfa=Finding(),
            jecfa_adi=Finding(),
            fenarolis_handbook=Finding(),
            fema_numbers=Finding(),
            fda_review=Finding(),
            fsanz_regulation=Finding(),
            eu_regulation=Finding(),
            eu_flavourings=Finding(),
            us_regulation=Finding(),
        )

    def to_dict(self) -> dict[str, object]:
        return _serialize(self)


def _serialize(value: object) -> object:
    if isinstance(value, Enum):
        return value.value
    if is_dataclass(value) and not isinstance(value, type):
        return {
            field.name: _serialize(getattr(value, field.name))
            for field in fields(value)
        }
    if isinstance(value, (tuple, list)):
        return [_serialize(item) for item in value]
    if isinstance(value, dict):
        return {key: _serialize(item) for key, item in value.items()}
    return value
