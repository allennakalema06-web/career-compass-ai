"""Idempotent, recoverable occupational knowledge ingestion pipeline.

Orchestrates ingestion of the authoritative sources in
:mod:`career_compass.ingestion.sources` into the structured storage tables
(``dataset_versions``, ``occupations``, ``skills``, ``occupation_skills``,
``skill_aliases``, ``qualifications``, ``occupation_country_mappings``,
``labour_market_indicators``).

Design principles:

* **Idempotent** - re-ingesting the same source version is a no-op (detected
  via ``dataset_versions.checksum``).
* **Recoverable** - each source is loaded in its own transaction; a failed
  source rolls back and does not block other sources.  A ``dataset_versions``
  row is recorded only after a source loads successfully, so an interrupted
  run can be resumed safely.
* **No unchecked downloads** - downloaders inspect size before transferring
  and refuse excessively large payloads.
* **Duplicate-safe** - loaders use the table unique constraints
  (``uq_occupation_codes``, ``uq_occupation_skill``, etc.) and ``ON CONFLICT``
  style upserts so re-runs do not create duplicate rows.
* **User data isolation** - only public occupational reference data is loaded;
  user CVs and candidate information are never written to these tables.

The download/parse/load steps for each source are pluggable callables so the
pipeline can be tested with local fixtures instead of live network downloads.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import os
import tempfile
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from sqlalchemy import text
from sqlalchemy.orm import Session

from career_compass.db.session import SessionLocal
from career_compass.ingestion.sources import SOURCES, OccupationalSource, get_source

# Maximum download size in bytes.  Individual source downloaders may enforce a
# lower limit; this is the hard ceiling to protect disk/memory in deployment.
MAX_DOWNLOAD_BYTES = 200_000_000  # 200 MB


@dataclass
class IngestionResult:
    key: str
    status: str  # "ingested" | "skipped" | "failed"
    version: str | None
    row_count: int
    checksum: str | None
    message: str


# ---------------------------------------------------------------------------
# Checksum helpers
# ---------------------------------------------------------------------------


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


# ---------------------------------------------------------------------------
# Database helpers
# ---------------------------------------------------------------------------


def _record_dataset_version(
    db: Session,
    *,
    key: str,
    source: OccupationalSource,
    version: str,
    checksum: str,
    row_count: int,
    status: str,
    retrieved_at: str,
) -> None:
    """Upsert a ``dataset_versions`` row (cross-database safe)."""
    existing = db.execute(
        text("SELECT 1 FROM dataset_versions WHERE id = :k"), {"k": key}
    ).fetchone()
    if existing:
        db.execute(
            text(
                """
                UPDATE dataset_versions
                SET version = :v, checksum = :c, row_count = :r,
                    status = :s, retrieved_at = :ra
                WHERE id = :k
                """
            ),
            {
                "v": version or source.version,
                "c": checksum,
                "r": row_count,
                "s": status,
                "ra": retrieved_at,
                "k": key,
            },
        )
    else:
        db.execute(
            text(
                """
                INSERT INTO dataset_versions
                    (id, source_organization, dataset_name, version,
                     license, attribution, source_url, checksum, row_count,
                     status, retrieved_at)
                VALUES (:k, :org, :name, :v, :lic, :attr, :url, :c, :r, :s, :ra)
                """
            ),
            {
                "k": key,
                "org": source.organization,
                "name": source.title,
                "v": version or source.version,
                "lic": source.license,
                "attr": source.attribution,
                "url": source.url,
                "c": checksum,
                "r": row_count,
                "s": status,
                "ra": retrieved_at,
            },
        )


def _table_row_count(db: Session, table: str) -> int:
    row = db.execute(text(f"SELECT COUNT(*) FROM {table}")).fetchone()
    return int(row[0]) if row else 0


# ---------------------------------------------------------------------------
# Pipeline
# ---------------------------------------------------------------------------


class IngestionPipeline:
    """Drive ingestion of occupational sources.

    ``downloader(key) -> str`` returns a local file path containing the source
    payload.  ``parser(key, path) -> list[dict]`` yields normalized rows.
    ``source_loaders`` maps a source key to a list of ``(table_name, loader)``
    pairs; each ``loader(db, rows) -> int`` upserts rows into its table using
    the table's natural unique constraint.  Rows lacking a loader's natural
    keys are skipped by that loader, so the same parsed row set can be handed
    to several loaders.
    """

    def __init__(
        self,
        downloader: Callable[[str], str],
        parser: Callable[[str, str], list[dict[str, Any]]],
        source_loaders: dict[str, list[tuple[str, Callable[[Session, list[dict[str, Any]]], int]]]],
        max_download_bytes: int = MAX_DOWNLOAD_BYTES,
    ):
        self.downloader = downloader
        self.parser = parser
        self.source_loaders = source_loaders
        self.max_download_bytes = max_download_bytes

    def _load_rows(
        self,
        key: str,
        db: Session,
        rows: list[dict[str, Any]],
    ) -> int:
        """Call every loader registered for ``key``; sum the row counts."""
        loaders = self.source_loaders.get(key)
        if not loaders:
            raise ValueError(f"no loaders registered for source {key}")
        total = 0
        for _table_name, loader in loaders:
            total += loader(db, rows)
        return total

    def ingest_source(self, key: str, expected_version: str | None = None) -> IngestionResult:
        """Ingest one source.  Idempotent: skips if the checksum is unchanged."""
        source = get_source(key)
        try:
            local_path = self.downloader(key)
        except Exception as exc:  # noqa: BLE001
            return IngestionResult(
                key=key,
                status="failed",
                version=expected_version or source.version,
                row_count=0,
                checksum=None,
                message=f"download failed: {exc}",
            )

        try:
            checksum = _sha256_file(local_path)
        finally:
            try:
                os.remove(local_path)
            except OSError:
                pass

        # Idempotency: skip if this exact version+checksum is already recorded.
        db = SessionLocal()
        try:
            recorded = db.execute(
                text(
                    "SELECT checksum, row_count FROM dataset_versions WHERE id = :k"
                ),
                {"k": key},
            ).fetchone()
            if recorded and recorded[0] == checksum:
                return IngestionResult(
                    key=key,
                    status="skipped",
                    version=expected_version or source.version,
                    row_count=int(recorded[1]) if recorded[1] else 0,
                    checksum=checksum,
                    message="already ingested (checksum unchanged)",
                )

            # Parse and load in a single transaction; rollback on failure so a
            # broken source never leaves a partial index.
            try:
                rows = self.parser(key, local_path)
            except Exception as exc:  # noqa: BLE001
                return IngestionResult(
                    key=key,
                    status="failed",
                    version=expected_version or source.version,
                    row_count=0,
                    checksum=checksum,
                    message=f"parse failed: {exc}",
                )

            try:
                row_count = self._load_rows(key, db, rows)
            except Exception as exc:  # noqa: BLE001
                db.rollback()
                return IngestionResult(
                    key=key,
                    status="failed",
                    version=expected_version or source.version,
                    row_count=0,
                    checksum=checksum,
                    message=f"load failed: {exc}",
                )

            _record_dataset_version(
                db,
                key=key,
                source=source,
                version=expected_version or source.version,
                checksum=checksum,
                row_count=row_count,
                status="ingested",
                retrieved_at=_dt.datetime.now(_dt.UTC).isoformat(),
            )
            db.commit()
            return IngestionResult(
                key=key,
                status="ingested",
                version=expected_version or source.version,
                row_count=row_count,
                checksum=checksum,
                message="ingested successfully",
            )
        finally:
            db.close()

    def ingest_all(self, keys: tuple[str, ...] | None = None) -> list[IngestionResult]:
        """Ingest every source (or the given subset), one transaction each.

        A failed source does not abort the remaining sources.
        """
        targets = keys if keys is not None else SOURCES.keys()
        results: list[IngestionResult] = []
        for key in targets:
            results.append(self.ingest_source(key))
        return results


def default_downloader(key: str) -> str:
    """Download a source payload to a temp file (stdlib only).

    Refuses payloads above ``MAX_DOWNLOAD_BYTES`` to protect deployment
    resources.  Source-specific downloaders may replace this.
    """
    import urllib.request

    source = get_source(key)
    req = urllib.request.Request(
        source.url, headers={"User-Agent": "CareerCompass AI ingestion"}
    )
    with urllib.request.urlopen(req, timeout=30) as response:
        total = int(response.headers.get("Content-Length") or 0)
        if total and total > MAX_DOWNLOAD_BYTES:
            raise ValueError(
                f"source {key} exceeds download limit ({total} bytes)"
            )
        fd, path = tempfile.mkstemp(prefix=f"cc-ingest-{key}-")
        with os.fdopen(fd, "wb") as out:
            downloaded = 0
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                downloaded += len(chunk)
                if downloaded > MAX_DOWNLOAD_BYTES:
                    raise ValueError(
                        f"source {key} exceeds download limit during transfer"
                    )
                out.write(chunk)
    return path
