"""Interfaces and implementations for external information sources."""

from chem_screen.sources.pubchem import PubChemAdapter
from chem_screen.sources.canada import CanadaAdditiveAdapter
from chem_screen.sources.jecfa import JecfaAdapter
from chem_screen.sources.eu_food_additives import EUFoodAdditiveAdapter
from chem_screen.sources.eu_food_flavourings import EUFoodFlavouringAdapter
from chem_screen.sources.fenaroli import FenaroliHandbookAdapter
from chem_screen.sources.fsanz import FSANZAdapter
from chem_screen.sources.us_regulation import USRegulationAdapter

__all__ = [
    "PubChemAdapter",
    "CanadaAdditiveAdapter",
    "JecfaAdapter",
    "EUFoodAdditiveAdapter",
    "EUFoodFlavouringAdapter",
    "FenaroliHandbookAdapter",
    "FSANZAdapter",
    "USRegulationAdapter",
]
