"""Occupational knowledge ingestion pipeline.

Provides idempotent, recoverable ingestion of authoritative occupational data
sources (ISCO-08, ESCO, O*NET, ISCED, ILOSTAT, World Bank GJID) into the
structured storage tables.

Public API:
  - :class:`career_compass.ingestion.pipeline.IngestionPipeline`
  - :func:`career_compass.ingestion.pipeline.default_downloader`
  - :class:`career_compass.ingestion.pipeline.IngestionResult`
  - :mod:`career_compass.ingestion.sources` (source registry)
  - :mod:`career_compass.ingestion.loaders` (table loaders)
"""

from career_compass.ingestion import (
    loaders,
    sources,
)
from career_compass.ingestion.pipeline import (
    IngestionPipeline,
    IngestionResult,
    default_downloader,
)

__all__ = [
    "IngestionPipeline",
    "IngestionResult",
    "default_downloader",
    "loaders",
    "sources",
]
