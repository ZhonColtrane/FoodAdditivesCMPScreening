"""Interfaces and implementations for external information sources."""

from chem_screen.sources.pubchem import PubChemAdapter
from chem_screen.sources.canada import CanadaAdditiveAdapter

__all__ = ["PubChemAdapter", "CanadaAdditiveAdapter"]
