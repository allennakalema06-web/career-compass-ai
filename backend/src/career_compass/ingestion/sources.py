"""Authoritative occupational data source registry.

Each entry documents an official source used to build CareerCompass AI's
global occupational knowledge foundation.  Datasets are downloaded from these
official URLs only when explicitly opted into; nothing is redistributed by the
application.

Fields:
  key          - stable internal identifier
  title        - human-readable source name
  organization - publishing organisation
  url          - official download / documentation URL
  license      - licence under which the source is published
  attribution  - required attribution text
  version      - known release version (verified at integration time)
  update_cycle - how often the source is republished
  table        - target structured storage table
  notes        - coverage / licence caveats

Licences are NOT assumed shareable under a single common term.  Each source is
ingested under its own licence and its attribution is preserved in
``dataset_versions.attribution``.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class OccupationalSource:
    key: str
    title: str
    organization: str
    url: str
    license: str
    attribution: str
    version: str | None = None
    update_cycle: str | None = None
    table: str | None = None
    notes: str | None = None


# ---------------------------------------------------------------------------
# Authoritative sources
# ---------------------------------------------------------------------------
#
# Versions below were current at integration planning time and MUST be
# re-verified against the official download page before a production run.
# ``version`` is None until a download has been inspected and recorded.
# ---------------------------------------------------------------------------

SOURCES: dict[str, OccupationalSource] = {
    "isco-08": OccupationalSource(
        key="isco-08",
        title="International Standard Classification of Occupations 2008 (ISCO-08)",
        organization="International Labour Organization (ILO)",
        url="https://www.ilo.org/publications/international-standard-classification-occupations-2008-isco-08-structure",
        license="ILO copyright; terms of use on ilo.org",
        attribution="International Labour Organization, ISCO-08 structure",
        version=None,
        update_cycle="Periodic review",
        table="occupations",
        notes=(
            "10 major groups, 43 sub-major, 130 minor, 436 unit groups. "
            "Broad skill bands only; no country-specific demand. "
            "Source codes preserved verbatim (isco_code)."
        ),
    ),
    "esco": OccupationalSource(
        key="esco",
        title="European Skills, Competences, Qualifications and Occupations (ESCO)",
        organization="European Commission",
        url="https://esco.ec.europa.eu/en/use-esco/download",
        license="CC BY 4.0",
        attribution="European Commission, ESCO classification",
        version=None,
        update_cycle="Versioned releases (approx. biannual)",
        table="skills, occupation_skills, skill_aliases",
        notes=(
            "EU/EEA occupations, skills and qualifications; multilingual. "
            "Occupation<->skill links carry essential/optional semantics. "
            "CC BY 4.0 requires attribution."
        ),
    ),
    "onet": OccupationalSource(
        key="onet",
        title="O*NET Occupational Database",
        organization="U.S. Department of Labor",
        url="https://www.onetcenter.org/database.html",
        license="US public domain (O*NET Resource Center)",
        attribution="U.S. Department of Labor, O*NET Resource Center",
        version=None,
        update_cycle="Annual database release",
        table="occupations, skills, qualifications",
        notes=(
            "US occupations (SOC), skills, abilities, knowledge, education. "
            "US-specific licensure and wages; SOC codes map approximately to "
            "ISCO (many-to-many, uncertain equivalences preserved)."
        ),
    ),
    "isced": OccupationalSource(
        key="isced",
        title="International Standard Classification of Education (ISCED)",
        organization="UNESCO Institute for Statistics (UIS)",
        url="https://uis.unesco.org/en/methods-and-tools/isced",
        license="UNESCO terms of use",
        attribution="UNESCO Institute for Statistics",
        version=None,
        update_cycle="Periodic revision",
        table="qualifications",
        notes=(
            "Global education levels and fields of education. Broad levels; "
            "national implementation varies."
        ),
    ),
    "ilostat": OccupationalSource(
        key="ilostat",
        title="ILOSTAT labour-market statistics",
        organization="International Labour Organization (ILO)",
        url="https://ilostat.ilo.org/data/",
        license="ILO terms of use",
        attribution="International Labour Organization, ILOSTAT",
        version=None,
        update_cycle="Continuous updates",
        table="labour_market_indicators",
        notes=(
            "Country-level employment, unemployment and wage indicators. "
            "Coverage and frequency vary by country; national aggregates, not "
            "occupation-specific demand."
        ),
    ),
}

# ---------------------------------------------------------------------------
# World Bank Global Jobs Indicators (optional, licence permitting)
# ---------------------------------------------------------------------------

SOURCES["worldbank-gjid"] = OccupationalSource(
    key="worldbank-gjid",
    title="Global Jobs Indicators Database",
    organization="World Bank",
    url="https://datacatalog.worldbank.org/search/dataset/0037526/global-jobs-indicators-database",
    license="World Bank Terms of Use",
    attribution="World Bank, Global Jobs Indicators Database",
    version=None,
    update_cycle="Versioned releases",
    table="labour_market_indicators",
    notes=(
        "Global jobs indicators (employment, informality, wages, gender gaps). "
        "National aggregates; add only where time coverage and licensing are "
        "appropriate."
    ),
)

SOURCE_KEYS = tuple(sorted(SOURCES))


def get_source(key: str) -> OccupationalSource:
    """Return the source registry entry for ``key``, raising if unknown."""
    if key not in SOURCES:
        raise KeyError(f"Unknown occupational source: {key}")
    return SOURCES[key]
