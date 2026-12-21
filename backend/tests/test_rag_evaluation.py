"""Retrieval evaluation benchmark and baseline.

Benchmarks span the five CareerCompass-authored guides currently in the
knowledge base.  These guides are general, English-language overviews and do
**not** constitute comprehensive or country-specific labour-market evidence.
Tests therefore distinguish:

* ``CORPUS_CASES`` — answerable from the five-guide corpus (relevance /
  source-correctness baseline).
* ``CORRECTNESS_CASES`` — hybrid identity, filtering, de-duplication and
  insufficient-evidence behaviour that must hold regardless of corpus size.

Tests run against a fresh temporary vector store so they do not pollute the
development index.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from career_compass.rag.retriever import (
    CareerRetriever,
    chunk_document,
    retriever,
)
from career_compass.tools.rag_tool import RAGOutput

# ---------------------------------------------------------------------------
# Benchmark dataset
# ---------------------------------------------------------------------------

# Each case: (query, expected_source_substring, must_contain_term, sector_filter).
# Only the five in-corpus guides are used; no claim is made about sectors or
# countries not represented in the knowledge base.
CORPUS_CASES = [
    # Direct occupational questions (in-corpus guides)
    (
        "What does a software engineer do and what skills are required?",
        "Software Engineering",
        "programming",
        None,
    ),
    (
        "What is the career progression for a product manager?",
        "Product Management",
        "senior",
        None,
    ),
    (
        "What are the responsibilities of a registered nurse?",
        "Healthcare and Nursing",
        "patient",
        None,
    ),
    (
        "What skills does a data scientist need?",
        "Data Science and AI Engineering",
        "python",
        None,
    ),
    (
        "What certifications are valued in cybersecurity?",
        "Cybersecurity",
        "Security+",
        None,
    ),
    # Cross-sector comparison (both guides are in-corpus)
    (
        "Compare cybersecurity and data science career paths",
        None,
        "security",
        None,
    ),
    # Education / qualification question (in-corpus)
    (
        "What education is required to become a registered nurse?",
        "Healthcare and Nursing",
        "licensure",
        None,
    ),
    # Career transition question (in-corpus source and target)
    (
        "How can a teacher transition into software engineering?",
        None,
        None,
        None,
    ),
    # Sector-filtered query (in-corpus sector)
    (
        "Nursing career responsibilities",
        "Healthcare and Nursing",
        "patient",
        "Health and Social Work",
    ),
]

# Correctness cases: each is (query, filter_kwargs, must_not_source, must_source).
# These assert filtering and identity behaviour, not corpus completeness.
CORRECTNESS_CASES = [
    (
        "nursing responsibilities",
        {"sector": "Health and Social Work"},
        None,
        "Healthcare and Nursing",
    ),
    # Sector filter must not leak ICT-sector content into a health query.
    (
        "software engineering programming",
        {"sector": "Health and Social Work"},
        "Software Engineering",
        None,
    ),
    # Country filter must not return explicitly foreign coverage (none exists,
    # so this is a no-leak regression guard).
    (
        "software engineering",
        {"country": "US"},
        None,
        None,
    ),
    # Insufficient evidence: topic absent from the five-guide corpus.
    (
        "average salary of a marine biologist in Norway",
        {},
        None,
        None,
    ),
    # Duplicate content must not produce duplicate citations.
    (
        "software engineering programming",
        {},
        None,
        "Software Engineering",
    ),
]

# Queries whose correct answer is to acknowledge insufficient evidence.
INSUFFICIENT_EVIDENCE_QUERIES = [
    "average salary of a marine biologist in Norway",
    "job outlook for astrophysicists in Antarctica",
    "licensing requirements for pilots on Mars",
    "how to become a medieval blacksmith in the 1400s",
]


# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

@pytest.fixture
def eval_retriever(tmp_path):
    """A retriever backed by a temporary vector store and the real knowledge base."""
    knowledge_dir = Path(__file__).resolve().parents[1] / "data" / "knowledge_base"
    persist_dir = tmp_path / "vector_store"
    return CareerRetriever(
        knowledge_dir=knowledge_dir,
        persist_dir=persist_dir,
    )


# ---------------------------------------------------------------------------
# Corpus relevance / source correctness
# ---------------------------------------------------------------------------


def test_ingest_populates_vector_store(eval_retriever):
    count = eval_retriever.ingest()
    assert count > 0, "Knowledge base should ingest at least one chunk"


def test_ingest_is_idempotent(eval_retriever):
    first = eval_retriever.ingest()
    second = eval_retriever.ingest()
    assert first == second, "Re-ingesting unchanged files must not duplicate chunks"


def test_corpus_questions_retrieve_relevant_source(eval_retriever):
    eval_retriever.ingest()
    for query, expected_source, _term, sector in CORPUS_CASES:
        context, citations = eval_retriever.retrieve(query, top_k=4, sector=sector)
        assert context, f"No context returned for: {query}"
        assert citations, f"No citations returned for: {query}"
        if expected_source:
            sources = " ".join(c.get("source", "") for c in citations)
            assert expected_source.lower() in sources.lower(), (
                f"Query '{query}' did not surface {expected_source}; got {sources}"
            )


def test_citations_trace_to_source_metadata(eval_retriever):
    eval_retriever.ingest()
    _context, citations = eval_retriever.retrieve(
        "software engineering skills programming", top_k=3
    )
    assert citations
    for citation in citations:
        assert citation["id"] >= 1
        assert citation["source"]
        assert citation["snippet"]
        # Source traceability fields are present (null where unverified).
        for field in (
            "source_organization",
            "source_url",
            "country_coverage",
            "occupational_sector",
            "occupation_code",
            "publication_date",
            "licence",
        ):
            assert field in citation


def test_provenance_is_not_overclaimed(eval_retriever):
    """The five guides are CareerCompass-authored, not globally authoritative.

    URLs, dates and occupation codes are not asserted unless verified.
    """
    eval_retriever.ingest()
    _, citations = eval_retriever.retrieve("software engineering", top_k=3)
    assert citations
    for citation in citations:
        # No invented URLs or dates.
        assert citation["source_url"] is None
        assert citation["publication_date"] is None
        assert citation["occupation_code"] is None
        # Not asserted as independently authoritative global evidence.
        assert citation["authoritative"] is False


def test_retriever_output_validates_against_rag_output_schema(eval_retriever):
    """Retriever citations must validate against RAGOutput/RAGCitation.

    Guards against extra provenance keys (heading_path, authoritative, etc.)
    being rejected by the ``extra="forbid"`` schema used downstream in
    graph.py's RAGOutput.model_validate.
    """
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve("software engineering", top_k=3)
    assert context and citations
    # Must not raise ValidationError (extra="forbid" on unknown keys).
    validated = RAGOutput(context=context, citations=citations)
    assert len(validated.citations) == len(citations)
    for citation in validated.citations:
        assert citation.id >= 1
        assert citation.source


# ---------------------------------------------------------------------------
# Correctness: filtering, fusion identity, de-duplication
# ---------------------------------------------------------------------------


def test_semantic_and_keyword_obey_same_sector_filter(eval_retriever):
    """Both retrieval paths must exclude out-of-sector documents."""
    eval_retriever.ingest()
    # Hybrid (semantic + keyword) with a health-sector filter.
    _, citations_hybrid = eval_retriever.retrieve(
        "nursing responsibilities", top_k=4,
        sector="Health and Social Work", use_hybrid=True,
    )
    for citation in citations_hybrid:
        assert citation["occupational_sector"] == "Health and Social Work", (
            f"Hybrid sector filter leaked: {citation['occupational_sector']}"
        )
    # Semantic-only with the same filter.
    _, citations_sem = eval_retriever.retrieve(
        "nursing responsibilities", top_k=4,
        sector="Health and Social Work", use_hybrid=False,
    )
    for citation in citations_sem:
        assert citation["occupational_sector"] == "Health and Social Work", (
            f"Semantic sector filter leaked: {citation['occupational_sector']}"
        )


def test_sector_filter_does_not_leak_ict_content(eval_retriever):
    eval_retriever.ingest()
    _, citations = eval_retriever.retrieve(
        "software engineering programming", top_k=4,
        sector="Health and Social Work",
    )
    # An ICT-sector query with a health filter must not return the software
    # engineering guide (it is not in the health sector).
    sources = " ".join(c.get("source", "") for c in citations)
    assert "Software Engineering" not in sources, (
        f"Sector filter leaked ICT content: {sources}"
    )


def test_country_filter_does_not_leak_foreign_coverage(eval_retriever):
    eval_retriever.ingest()
    _, citations = eval_retriever.retrieve(
        "software engineering", top_k=4, country="US",
    )
    # No citation may assert an explicitly foreign country coverage that
    # contradicts the requested country. (Current corpus has no country-specific
    # docs, so this is a no-leak regression guard.)
    for citation in citations:
        cc = citation["country_coverage"]
        assert cc is None or cc == "global" or cc == "US", (
            f"Country filter leaked foreign coverage: {cc}"
        )


def test_hybrid_contains_expected_document(eval_retriever):
    """Hybrid fusion must return the document that actually answers the query,
    not merely any non-empty result."""
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve(
        "registered nurse responsibilities patient", top_k=4, use_hybrid=True
    )
    assert context
    assert citations
    sources = " ".join(c.get("source", "") for c in citations)
    assert "Healthcare and Nursing" in sources, (
        f"Hybrid did not surface the expected document: {sources}"
    )


def test_duplicate_content_does_not_duplicate_citations(eval_retriever):
    eval_retriever.ingest()
    _, citations = eval_retriever.retrieve(
        "software engineering programming", top_k=4, use_hybrid=True
    )
    # The same passage must not be cited twice (same source + snippet).
    seen = {(c.get("source"), c.get("snippet")) for c in citations}
    assert len(seen) == len(citations), f"Duplicate passages returned: {citations}"


def test_top_citation_is_expected_source(eval_retriever):
    """Correct source identity: the top citation for a nursing query must be the
    nursing guide, not a misassociated or semantically-nearby guide.

    This guards against the former identity bug where semantic and keyword
    results were keyed by incompatible indexes (per-file chunk index vs corpus
    index), which could fuse a score from one document onto another.
    """
    eval_retriever.ingest()
    _, citations = eval_retriever.retrieve(
        "registered nurse responsibilities patient", top_k=4
    )
    assert citations, "Expected at least one citation for a nursing query"
    assert "Healthcare and Nursing" in citations[0]["source"], (
        f"Top citation should be the nursing guide; got {citations[0]['source']}"
    )
    # Every returned citation must carry a stable, non-empty source.
    for citation in citations:
        assert citation["source"], "Citation must have a source"
        assert citation["snippet"], "Citation must carry a snippet"


def test_insufficient_eidence_returns_empty_for_unrelated_queries(eval_retriever):
    eval_retriever.ingest()
    for query in INSUFFICIENT_EVIDENCE_QUERIES:
        context, citations = eval_retriever.retrieve(query, top_k=4)
        assert citations == [] or (
            "No relevant" in context or "No knowledge" in context
        ), f"Query should yield no evidence: {query}"


def test_no_heading_duplication_in_chunks():
    text = (
        "# Software Engineering Career Guide\n"
        "Intro about software engineering.\n\n"
        "## Core responsibilities\n"
        "- Design and implement scalable software\n"
        "- Write clean code\n"
    )
    pieces = chunk_document(text, size=200, overlap=50)
    assert pieces
    # The heading text must not appear verbatim inside a body chunk.
    bodies = [p[0] for p in pieces if p[1] == "body"]
    for body in bodies:
        assert "Software Engineering Career Guide" not in body, (
            f"Heading duplicated in body chunk: {body!r}"
        )
    # At least one heading chunk and one body chunk.
    assert any(p[1] == "heading" for p in pieces)
    assert any(p[1] == "body" for p in pieces)


def test_heading_only_section_is_not_indexed_as_body():
    text = "# Solo Heading\n"
    pieces = chunk_document(text, size=200, overlap=50)
    # A heading with no body produces no indexable body chunk.
    bodies = [p for p in pieces if p[1] == "body"]
    assert bodies == [], f"Heading-only section produced body chunks: {bodies}"


def test_long_section_is_split_into_multiple_chunks():
    body = "word " * 500
    text = f"# Section\n{body}\n"
    pieces = chunk_document(text, size=100, overlap=20)
    body_chunks = [p for p in pieces if p[1] == "body"]
    assert len(body_chunks) > 1, "Long section should be split into multiple chunks"


def test_document_without_headings_uses_fallback_chunking():
    text = "Just some plain text without any headings at all. " * 10
    pieces = chunk_document(text, size=100, overlap=20)
    assert pieces
    assert all(p[1] == "body" and p[2] == "" and p[3] == "" for p in pieces)


# ---------------------------------------------------------------------------
# Ingestion reliability
# ---------------------------------------------------------------------------


def test_changed_file_is_reindexed_without_duplicates(eval_retriever, tmp_path):
    knowledge_dir = Path(__file__).resolve().parents[1] / "data" / "knowledge_base"
    source = knowledge_dir / "software_engineering.md"
    original = source.read_text(encoding="utf-8")
    try:
        # Append a marker line so the content hash changes.
        source.write_text(original + "\n\n# Added Section\nNew content here.\n", encoding="utf-8")
        first = eval_retriever.ingest()
        # Re-ingest the now-unchanged modified file -> stable count.
        second = eval_retriever.ingest()
        assert first == second, "Re-ingesting unchanged modified file must be stable"
        # Content must be retrievable.
        _, citations = eval_retriever.retrieve("Added Section", top_k=4)
        assert any("Added Section" in c.get("snippet", "") for c in citations)
    finally:
        source.write_text(original, encoding="utf-8")


def test_retriever_only_indexes_knowledge_base_files(eval_retriever):
    """The shared retriever indexes only the knowledge base directory, never
    user-specific CVs or candidate information."""
    eval_retriever.ingest()
    assert eval_retriever.count() > 0
    # Sanity: the retriever's knowledge dir is the knowledge base, not a user
    # uploads directory. This guards against accidental CV ingestion.
    assert "knowledge_base" in str(eval_retriever.knowledge_dir)


def test_global_retriever_index_non_empty():
    """The shared application retriever should be able to index the knowledge base."""
    count = retriever.count()
    if count == 0:
        count = retriever.ingest()
    assert count > 0


# ---------------------------------------------------------------------------
# Baseline (current five-guide corpus only)
# ---------------------------------------------------------------------------


def test_baseline_retrieval_coverage(eval_retriever):
    """Baseline: every answerable corpus question retrieves its expected source.

    This measures the five-guide corpus only.  It does not imply broad global
    occupational coverage.
    """
    eval_retriever.ingest()
    for query, expected_source, _term, sector in CORPUS_CASES:
        if expected_source is None:
            continue
        context, citations = eval_retriever.retrieve(
            query, top_k=4, sector=sector
        )
        assert context, f"No context for answerable query: {query}"
        assert citations, f"No citations for answerable query: {query}"
        sources = " ".join(c.get("source", "") for c in citations)
        assert expected_source.lower() in sources.lower(), (
            f"Baseline miss for '{query}': expected {expected_source}, got {sources}"
        )
