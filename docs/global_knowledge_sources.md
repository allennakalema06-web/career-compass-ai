# Global Occupational Knowledge Sources — Register

Authoritative sources used to build CareerCompass AI's global occupational
knowledge foundation. Datasets are NOT redistributed by the application; the
ingestion pipeline reads each source under its own licence and preserves
attribution. No dataset is assumed shareable under a single common term.

| # | Source | Coverage | Formats / Access | Publication / Update | Licence & Attribution | Key Fields | Limitations | Integration approach |
|---|--------|----------|------------------|----------------------|----------------------|------------|-------------|----------------------|
| 1 | ILO ISCO-08 (International Standard Classification of Occupations 2008) | Global occupational structure, 10 major groups, 43 sub-major, 130 minor, 436 unit groups | PDF structure document, XLS/DAT derived tables; ilo.org publications page | Structure: 2008; periodic review | ILO copyright; terms of use on ilo.org; attribution to ILO | isco_code, title, description, hierarchical group, skill level | Skill level bands are broad; no country-specific demand | Occupation canonical codes (isco_code), major/minor/unit group hierarchy, sector mapping |
| 2 | ESCO (European Skills, Competences, Qualifications and Occupations) | EU/EEA occupations, skills, qualifications; multilingual | ESCO portal download (CSV/JSON/XML), API; esco.ec.europa.eu | Versioned releases (~biannual) | CC BY 4.0; attribution to European Commission | esco_code (occupation), esco_skill_code, title, description, skill_type, essential/optional skill links | EU-centric terminology; some regulated professions vary by member state | occupation esco_code, skill esco_skill_code, occupation<->skill essential/optional links, skill aliases |
| 3 | O*NET 31.1 (US Department of Labor) | US occupations (SOC), skills, abilities, knowledge, work activities | mptx/zipped CSVs, O*NET API; onetcenter.org/database.html | Database 31.1 (2024); annual updates | Public domain (US DOL); attribution to O*NET Resource Center | onet_code (SOC), title, description, knowledge/skill/ability elements, scale values, education | US-specific licensure and wages; SOC codes map approximately to ISCO | occupation onet_code, skills onet_skill_code, education guidance |
| 4 | ILOSTAT (ILO labour-market statistics) | Global country-level labour indicators (employment, unemployment, wages) by country | Bulk download, API; ilostat.ilo.org/data/ | Continuous updates | ILO terms of use; attribution to ILO | country_code, indicator_name, value, year, source | Coverage and frequency vary by country; some indicators modelled | labour_market_indicators table, country-specific demand/salary context |
| 5 | World Bank Global Jobs Indicators Database (GJID) | Global jobs indicators (employment, informality, wages, gender gaps) | Data Catalog dataset 0037526, CSV/XLS bulk; datacatalog.worldbank.org | Versioned releases | World Bank Terms of Use; attribution to World Bank | country_code, indicator_name, value, year | Indicators are national aggregates, not occupation-specific | labour_market_indicators table, cross-country comparison context |
| 6 | UNESCO ISCED (International Standard Classification of Education) | Global education levels and fields of education | UIS methodology documents, classifications; uis.unesco.org | ISCED 2011; periodic revision | UNESCO terms of use; attribution to UNESCO | isced_code, title, level, field of education | Broad levels; national implementation varies | qualification isced_code, level, education guidance |

## Licensing notes

- No dataset is repackaged or redistributed. The ingestion pipeline fetches each
  source, verifies its licence, stores only derived reference rows (codes, titles,
  relationships) with source attribution, and records `dataset_versions.checksum`
  and `retrieved_at` for audit.
- ILO, UNESCO and World Bank materials require attribution; ESCO is CC BY 4.0;
  O*NET is US public domain. Attribution strings are stored per dataset version
  and surfaced in citations where a passage derives from a source.
- Country-specific regulated professions (e.g. nursing, teaching) are flagged
  `is_regulated = 1` with jurisdiction guidance; the system never presents a
  licence requirement as universal.

## Integration approach

1. Each source is versioned in `dataset_versions` (source, dataset, version,
   checksum, licence, attribution, row_count).
2. Reference rows preserve original codes (isco_code, esco_code, onet_code,
   isced_code) and are linked via `occupation_skills`, `occupation_country_mappings`,
   and `labour_market_indicators`.
3. Cross-classification mappings (ISCO↔ESCO↔O*NET) are stored as many-to-many
   rows with `evidence_level` ("verified"/"mapped"/"inferred"); uncertain
   equivalences are never promoted to exact equivalence.
4. Ingestion is opt-in and storage-bounded: datasets are only downloaded after
   checking size requirements, and never private CVs or personal user data.

## Scope and coverage claims

The five CareerCompass career guides (software engineering, product management,
healthcare/nursing, data science, cybersecurity) are **CareerCompass-authored
guidance**. They are general, English-language overviews and do **not**
establish global occupational coverage, nor are they independently authoritative
labour-market evidence. They are treated as `authoritative = false` with
`country_coverage = null` and no verified occupation codes, publication dates,
or source URLs. No claim is made that they cover any country comprehensively.

Authoritative global coverage (ISCO-08, ESCO, O*NET, ILOSTAT, World Bank,
UNESCO ISCED) is not yet ingested into the knowledge base. The structured
storage tables exist for those sources, but they are empty until a separate,
opt-in ingestion process downloads and verifies each dataset under its own
licence. Until then, retrieval falls back to the five guides and must not be
presented as comprehensive or country-specific labour-market evidence.
