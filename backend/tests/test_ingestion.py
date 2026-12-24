"""Tests for the occupational knowledge ingestion pipeline.

Uses local fixtures and an in-memory SQLite database -- no network downloads
and no external datasets are touched.
"""

from __future__ import annotations

import os
import tempfile
import urllib.request

import pytest

from career_compass.db.session import engine_for_path
from career_compass.ingestion import sources as sources_module
from career_compass.ingestion.loaders import SOURCE_LOADERS
from career_compass.ingestion.pipeline import (
    MAX_DOWNLOAD_BYTES,
    IngestionPipeline,
    IngestionResult,
    default_downloader,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------


@pytest.fixture
def db_session(tmp_path):
    db_path = tmp_path / "ingest-test.sqlite3"
    Session = engine_for_path(str(db_path))  # creates tables via create_all
    return Session()


class FakeDownloader:
    """Deterministic, network-free downloader backed by tiny fixtures."""

    def __init__(self, fixtures: dict[str, bytes]):
        self.fixtures = fixtures
        self.calls: list[str] = []

    def __call__(self, key: str) -> str:
        self.calls.append(key)
        if key not in self.fixtures:
            raise FileNotFoundError(f"no fixture for {key}")
        fd, path = tempfile.mkstemp(prefix=f"cc-fixture-{key}-")
        with os.fdopen(fd, "wb") as fh:
            fh.write(self.fixtures[key])
        return path


def _bind_session(pipeline, db_session):
    import career_compass.ingestion.pipeline as pipeline_module

    original = pipeline_module.SessionLocal
    pipeline_module.SessionLocal = lambda: db_session
    return original


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_pipeline_ingests_and_is_idempotent(db_session):
    fixtures = {
        "isco-08": b"isco_code,title\n2513,Software and applications developers\n",
    }
    downloader = FakeDownloader(fixtures)

    def parser(key, path):
        return [{"isco_code": "2513", "title": "Software and applications developers"}]

    loader = SOURCE_LOADERS["isco-08"][0][1]
    pipeline = IngestionPipeline(downloader, parser, {"isco-08": [("occupations", loader)]})
    original = _bind_session(pipeline, db_session)
    try:
        result1 = pipeline.ingest_source("isco-08")
        result2 = pipeline.ingest_source("isco-08")
    finally:
        import career_compass.ingestion.pipeline as pipeline_module

        pipeline_module.SessionLocal = original

    assert result1.status == "ingested"
    assert result1.row_count == 1
    assert result1.checksum is not None
    assert result2.status == "skipped"
    assert result2.checksum == result1.checksum


def test_pipeline_failure_is_isolated(db_session):
    """A failed source does not abort ingestion of other sources."""
    fixtures = {
        "isco-08": b"isco_code,title\n2513,Dev\n",
        "esco": b"not-valid",
    }
    downloader = FakeDownloader(fixtures)

    def parser(key, path):
        if key == "esco":
            raise ValueError("boom")
        return [{"isco_code": "2513", "title": "Dev"}]

    def loader(db, rows):
        return len(rows)

    pipeline = IngestionPipeline(
        downloader, parser, {"isco-08": [("occupations", loader)], "esco": [("skills", loader)]}
    )
    original = _bind_session(pipeline, db_session)
    try:
        results = pipeline.ingest_all(("isco-08", "esco"))
    finally:
        import career_compass.ingestion.pipeline as pipeline_module

        pipeline_module.SessionLocal = original

    by_key = {r.key: r for r in results}
    assert by_key["isco-08"].status == "ingested"
    assert by_key["esco"].status == "failed"
    assert "boom" in by_key["esco"].message


def test_downloader_refuses_excessive_payload(monkeypatch):
    """default_downloader refuses payloads above MAX_DOWNLOAD_BYTES."""

    class FakeResponse:
        def __init__(self, length):
            self.headers = {"Content-Length": str(length)}

        def read(self, n=1 << 20):
            return b""

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    class FakeUrlopen:
        def __init__(self, length):
            self.length = length

        def __call__(self, req, timeout=None):
            return FakeResponse(self.length)

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    original_urlopen = urllib.request.urlopen
    urllib.request.urlopen = FakeUrlopen(MAX_DOWNLOAD_BYTES + 1)
    try:
        with pytest.raises(ValueError, match="exceeds download limit"):
            default_downloader("isco-08")
    finally:
        urllib.request.urlopen = original_urlopen


def test_source_registry_contains_expected_sources():
    expected = {"isco-08", "esco", "onet", "isced", "ilostat", "worldbank-gjid"}
    assert expected.issubset(set(sources_module.SOURCE_KEYS))
    for key in expected:
        src = sources_module.get_source(key)
        assert src.url
        assert src.license
        assert src.attribution


def test_ingestion_result_fields():
    result = IngestionResult(
        key="isco-08",
        status="ingested",
        version="2008",
        row_count=436,
        checksum="abc123",
        message="ok",
    )
    assert result.key == "isco-08"
    assert result.status == "ingested"
    assert result.row_count == 436


def test_max_download_limit_constant():
    assert MAX_DOWNLOAD_BYTES == 200_000_000
