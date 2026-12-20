"""Retrieval evaluation benchmark and baseline.

Benchmark questions span the ISCO-08 major groups represented in the knowledge
base plus cross-sector, country-specific, education, career-transition, and
insufficient-evidence cases.  Tests measure retrieval relevance, source
correctness, citation coverage, answer-grounding hygiene and retrieval failures.

These are baseline tests for the upgraded hybrid retriever; they run against a
fresh in-memory vector store so they do not pollute the development index.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from career_compass.rag.retriever import CareerRetriever, chunk_document, retriever


# ---------------------------------------------------------------------------
# Benchmark dataset
# ---------------------------------------------------------------------------

# Each case: (query, expected_source_substring, must_contain_term, sector_filter).
# "must_contain_term" is a term that should appear somewhere in the retrieved
# context when the question is answerable from the knowledge base.
BENCHMARK_CASES = [
    # Direct occupational questions (ISCO groups 22, 24, 25)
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
    # Cross-sector comparison
    (
        "Compare cybersecurity and data science career paths",
        None,
        "security",
        None,
    ),
    # Education / qualification question
    (
        "What education is required to become a registered nurse?",
        "Healthcare and Nursing",
        "licensure",
        None,
    ),
    # Career transition question
    (
        "How can a teacher transition into software engineering?",
        None,
        None,
        None,
    ),
    # Country-specific (guides are global coverage)
    (
        "Software engineering career outlook globally",
        "Software Engineering",
        "demand",
        None,
    ),
    # Insufficient evidence: topic not covered by the knowledge base
    (
        "What is the average salary of a marine biologist in Norway?",
        None,
        None,
        None,
    ),
    # Sector-filtered query
    (
        "Nursing career responsibilities",
        "Healthcare and Nursing",
        "patient",
        "Health and Social Work",
    ),
]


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
# Retrieval relevance and source correctness
# ---------------------------------------------------------------------------


def test_ingest_populates_vector_store(eval_retriever):
    count = eval_retriever.ingest()
    assert count > 0, "Knowledge base should ingest at least one chunk"


def test_ingest_is_idempotent(eval_retriever):
    first = eval_retriever.ingest()
    second = eval_retriever.ingest()
    assert first == second, "Re-ingesting unchanged files must not duplicate chunks"


def test_direct_occupational_questions_retrieve_relevant_source(eval_retriever):
    eval_retriever.ingest()
    for query, expected_source, _term, _sector in BENCHMARK_CASES[:5]:
        context, citations = eval_retriever.retrieve(query, top_k=4)
        assert context, f"No context returned for: {query}"
        assert citations, f"No citations returned for: {query}"
        if expected_source:
            sources = " ".join(c.get("source", "") for c in citations)
            assert expected_source.lower() in sources.lower(), (
                f"Query '{query}' did not surface {expected_source}; got {sources}"
            )


def test_citations_trace_to_source_metadata(eval_retriever):
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve(
        "software engineering skills programming", top_k=3
    )
    assert citations
    for citation in citations:
        assert citation["id"] >= 1
        assert citation["source"]
        assert citation["snippet"]
        # Source traceability fields are present
        assert "source_organization" in citation
        assert "source_url" in citation
        assert "licence" in citation


def test_sector_filtering_actually_filters(eval_retriever):
    eval_retriever.ingest()
    # Without filter, nursing results should be retrievable.
    ctx_all, _ = eval_retriever.retrieve("nursing responsibilities", top_k=4)
    # With the health sector filter, results should still reference nursing.
    ctx_health, citations_health = eval_retriever.retrieve(
        "nursing responsibilities", top_k=4,
        sector="Health and Social Work",
    )
    assert ctx_health
    # Every returned citation should be in the health sector.
    for citation in citations_health:
        assert citation["occupational_sector"] == "Health and Social Work", (
            f"Sector filter leaked: {citation['occupational_sector']}"
        )


def test_hybrid_retrieval_returns_results(eval_retriever):
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve(
        "data science python statistics", top_k=4, use_hybrid=True
    )
    assert context
    assert citations
    # Semantic-only should also work.
    context_sem, _ = eval_retriever.retrieve(
        "data science python statistics", top_k=4, use_hybrid=False
    )
    assert context_sem


def test_insufficient_evidence_returns_empty_instead_of_fabricating(eval_retriever):
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve(
        "marine biologist salary Norway", top_k=4
    )
    # The knowledge base has no marine biology content; citations should be empty
    # or the context should reflect absence of evidence.
    assert citations == [] or "No relevant" in context or "No knowledge" in context


def test_heading_aware_chunking_preserves_sections():
    text = (
        "# Software Engineering Career Guide\n"
        "Intro line about software engineering.\n\n"
        "## Core responsibilities\n"
        "- Design and implement scalable software\n"
        "- Write clean code\n\n"
        "## Essential skills\n"
        "- Programming proficiency\n"
    )
    pieces = chunk_document(text, size=200, overlap=50)
    assert pieces
    # At least one chunk should be tagged as a heading and carry its section.
    headings = [p for p in pieces if p[1] == "heading"]
    assert headings, "Expected heading-aware chunks to include heading pieces"
    sections = {p[2] for p in pieces if p[2]}
    assert sections, "Expected chunks to carry section metadata"


def test_near_duplicate_detection_skips_identical_chunks(eval_retriever):
    eval_retriever.ingest()
    count_after_first = eval_retriever.count()
    # Re-ingesting the same (unchanged) knowledge base must not grow the store.
    count_after_second = eval_retriever.ingest()
    assert count_after_second == count_after_first


def test_retriever_returns_citations_for_global_coverage(eval_retriever):
    eval_retriever.ingest()
    context, citations = eval_retriever.retrieve("software engineering", top_k=3)
    assert citations
    # All guides are tagged global coverage.
    for citation in citations:
        assert citation["country_coverage"] == "global"


def test_global_retriever_index_non_empty():
    """The shared application retriever should be able to index the knowledge base."""
    count = retriever.count()
    if count == 0:
        count = retriever.ingest()
    assert count > 0


def test_baseline_retrieval_coverage(eval_retriever):
    """Baseline: every answerable benchmark question retrieves its expected source.

    This is the retrieval baseline against which future improvements are measured.
    """
    eval_retriever.ingest()
    answerable = [c for c in BENCHMARK_CASES if c[1] is not None]
    for query, expected_source, _term, sector in answerable:
        context, citations = eval_retriever.retrieve(
            query, top_k=4, sector=sector
        )
        assert context, f"No context for answerable query: {query}"
        assert citations, f"No citations for answerable query: {query}"
        if expected_source:
            sources = " ".join(c.get("source", "") for c in citations)
            assert expected_source.lower() in sources.lower(), (
                f"Baseline miss for '{query}': expected {expected_source}, got {sources}"
            )
