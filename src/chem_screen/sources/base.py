"""Protocol for source-specific chemical data adapters."""

from __future__ import annotations

from typing import Protocol

from chem_screen.models import ChemicalInput, Finding


class SourceAdapter(Protocol):
    """A source adapter returns findings for the fields it has checked."""

    name: str

    def lookup(self, chemical: ChemicalInput) -> dict[str, Finding[object]]:
        """Look up one chemical and return source-backed findings by field."""
        ...
