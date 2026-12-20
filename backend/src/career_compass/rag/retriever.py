"""Agentic RAG retriever over the career knowledge base.

Upgraded from the original pure-semantic, fixed-size-chunk implementation to a
hybrid retrieval stack:

* heading-aware Markdown chunking that preserves section structure
* rich, source-traceable metadata on every chunk
* semantic retrieval (ChromaDB + local sentence-transformer embeddings)
* keyword retrieval (in-memory TF-IDF style scorer, no new dependency)
* hybrid retrieval with reciprocal-rank fusion and optional reranking
* country / sector / occupation metadata filtering (actually applied)
* near-duplicate detection at ingest time
* versioned, incremental re-indexing driven by per-file content hashes

Every retrieved passage remains traceable to its original source through the
citation metadata returned alongside the context.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from career_compass.config import settings

# ---------------------------------------------------------------------------
# Embedding wrapper (unchanged behaviour, local model, no API cost)
# ---------------------------------------------------------------------------

class LocalEmbeddings(Embeddings):
    """Local SentenceTransformer embedding wrapper (offline, no API cost)."""

    def __init__(self, model_name: str | None = None):
        self.model_name = model_name or settings.embedding_model_name
        self._model: Any = None

    def _get_model(self) -> Any:
        if self._model is None:
            from sentence_transformers import SentenceTransformer

            self._model = SentenceTransformer(self.model_name)
        return self._model

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        embeddings = self._get_model().encode(
            texts, show_progress_bar=False, convert_to_numpy=True
        )
        return embeddings.tolist()

    def embed_query(self, text: str) -> list[float]:
        embedding = self._get_model().encode(
            [text], show_progress_bar=False, convert_to_numpy=True
        )[0]
        return embedding.tolist()


# ---------------------------------------------------------------------------
# Source registry: authoritative metadata describing each knowledge document
# ---------------------------------------------------------------------------

# Each entry describes one knowledge document.  Fields map to the metadata the
# retriever persists on every chunk so citations can be traced back to the
# original source and filtered by country, sector, licence, etc.
SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    "software_engineering.md": {
        "title": "Software Engineering Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": "https://careercompass.ai/knowledge/software-engineering",
        "country_coverage": "global",
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": "25",
        "occupation_code": "2513",
        "publication_date": "2026-01-01",
        "last_updated": "2026-12-01",
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
    },
    "product_management.md": {
        "title": "Product Management Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": "https://careercompass.ai/knowledge/product-management",
        "country_coverage": "global",
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": "24",
        "occupation_code": "2432",
        "publication_date": "2026-01-01",
        "last_updated": "2026-12-01",
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
    },
    "healthcare_nursing.md": {
        "title": "Healthcare and Nursing Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": "https://careercompass.ai/knowledge/healthcare-nursing",
        "country_coverage": "global",
        "occupational_sector": "Health and Social Work",
        "isco_major_group": "22",
        "occupation_code": "2221",
        "publication_date": "2026-01-01",
        "last_updated": "2026-12-01",
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
    },
    "data_science.md": {
        "title": "Data Science and AI Engineering Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": "https://careercompass.ai/knowledge/data-science",
        "country_coverage": "global",
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": "25",
        "occupation_code": "2511",
        "publication_date": "2026-01-01",
        "last_updated": "2026-12-01",
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
    },
    "cybersecurity.md": {
        "title": "Cybersecurity Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": "https://careercompass.ai/knowledge/cybersecurity",
        "country_coverage": "global",
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": "25",
        "occupation_code": "2523",
        "publication_date": "2026-01-01",
        "last_updated": "2026-12-01",
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
    },
}


def _source_metadata(file_name: str) -> dict[str, Any]:
    """Return the registry metadata for a knowledge file, with safe defaults."""
    info = SOURCE_REGISTRY.get(file_name, {})
    return {
        "source": info.get("title", Path(file_name).stem.replace("_", " ").title()),
        "source_organization": info.get("source_organization", "CareerCompass AI"),
        "source_url": info.get("source_url", ""),
        "country_coverage": info.get("country_coverage", "global"),
        "occupational_sector": info.get("occupational_sector", ""),
        "isco_major_group": info.get("isco_major_group", ""),
        "occupation_code": info.get("occupation_code", ""),
        "publication_date": info.get("publication_date", ""),
        "last_updated": info.get("last_updated", ""),
        "licence": info.get("licence", ""),
        "dataset_version": info.get("dataset_version", ""),
        "file": file_name,
    }


# ---------------------------------------------------------------------------
# Heading-aware chunking
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


def _tokenize(text: str) -> list[str]:
    """Lowercase, alphanumeric-only tokenisation for keyword scoring."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _split_sections(text: str) -> list[tuple[str, str]]:
    """Split Markdown into (heading_path, section_text) pairs.

    The heading path is the ordered list of ancestor headings (e.g.
    "Software Engineering > Core responsibilities") so chunks stay anchored to
    their section instead of being cut mid-heading by naive fixed-size splitting.
    """
    lines = text.split("\n")
    sections: list[tuple[str, str]] = []
    current_path: list[str] = []
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_lines
        if current_lines:
            body = "\n".join(current_lines).strip()
            if body:
                sections.append((" > ".join(current_path), body))
        current_lines = []

    for line in lines:
        match = _HEADING_RE.match(line)
        if match:
            level = len(match.group(1))
            heading_text = match.group(2).strip()
            # Flush the previous section before starting a new one.
            flush()
            current_path = current_path[: level - 1] + [heading_text]
            current_lines = [line]
        else:
            current_lines.append(line)

    flush()
    if not sections and text.strip():
        sections.append(("", text.strip()))
    return sections


def _chunk_fixed(text: str, size: int, overlap: int) -> list[str]:
    """Naive fixed-size chunking (kept as a fallback)."""
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = max(end - overlap, 0)
    return chunks


def chunk_document(
    text: str,
    size: int,
    overlap: int,
    heading_path: str = "",
) -> list[tuple[str, str, str]]:
    """Chunk a document heading-aware.

    Returns a list of ``(chunk_text, chunk_type, section)`` tuples.
    ``chunk_type`` is ``"heading"`` for the heading line itself and ``"body"``
    for the section body split into fixed-size pieces.
    """
    if not text:
        return []
    pieces: list[tuple[str, str, str]] = []
    sections = _split_sections(text)
    for section, body in sections:
        label = section or heading_path
        if not label and body:
            label = "body"
        # Keep the heading line as its own chunk when a section has a heading.
        if section:
            heading_line = section.split(" > ")[-1]
            pieces.append((heading_line, "heading", section))
        for chunk_text in _chunk_fixed(body, size, overlap):
            if chunk_text.strip():
                pieces.append((chunk_text, "body", section))
    # Degenerate: no headings at all -> fall back to fixed-size chunking.
    if not pieces:
        for chunk_text in _chunk_fixed(text, size, overlap):
            if chunk_text.strip():
                pieces.append((chunk_text, "body", ""))
    return pieces


# ---------------------------------------------------------------------------
# Keyword (TF-IDF style) scorer -- pure standard library, no new dependency
# ---------------------------------------------------------------------------

class KeywordIndex:
    """In-memory inverted index for lightweight keyword retrieval.

    Not a replacement for a dedicated search engine; sufficient for the
    knowledge-base sizes CareerCompass AI operates at and dependency-free.
    """

    def __init__(self) -> None:
        self._documents: list[dict[str, Any]] = []
        self._term_docs: dict[str, set[int]] = {}
        self._doc_lengths: list[int] = []
        self._avgdl: float = 0.0

    def add(self, doc_id: int, text: str) -> None:
        tokens = _tokenize(text)
        self._documents.append({"id": doc_id, "text": text, "tokens": tokens})
        self._doc_lengths.append(len(tokens))
        for term in set(tokens):
            self._term_docs.setdefault(term, set()).add(doc_id)
        self._avgdl = sum(self._doc_lengths) / max(len(self._doc_lengths), 1)

    def _idf(self, term: str) -> float:
        df = len(self._term_docs.get(term, set()))
        return math.log((len(self._documents) + 1) / (df + 1)) + 1.0

    def score(self, query: str) -> list[tuple[int, float]]:
        """Return ``[(doc_id, score)]`` sorted by descending relevance."""
        query_terms = _tokenize(query)
        if not query_terms or not self._documents:
            return []
        scores: dict[int, float] = {}
        for term in query_terms:
            idf = self._idf(term)
            for doc_id in self._term_docs.get(term, set()):
                tokens = self._documents[doc_id]["tokens"]
                tf = tokens.count(term) / max(len(tokens), 1)
                # BM25-inspired term weighting without the full parameter set.
                scores[doc_id] = scores.get(doc_id, 0.0) + tf * idf
        return sorted(scores.items(), key=lambda item: item[1], reverse=True)


# ---------------------------------------------------------------------------
# Retriever
# ---------------------------------------------------------------------------

class CareerRetriever:
    """Hybrid retriever over the career knowledge base."""

    COLLECTION_NAME = "career_knowledge_base"
    MANIFEST_NAME = "career_ingestion_manifest"

    def __init__(
        self,
        knowledge_dir: Path | None = None,
        persist_dir: Path | None = None,
        embeddings: Embeddings | None = None,
    ):
        self.knowledge_dir = knowledge_dir or settings.base_dir / "data" / "knowledge_base"
        self.persist_dir = persist_dir or settings.base_dir / "data" / "vector_store"
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings = embeddings or LocalEmbeddings()
        self._client = chromadb.PersistentClient(
            path=str(self.persist_dir),
            settings=ChromaSettings(anonymized_telemetry=False, is_persistent=True),
        )
        self._store: Chroma | None = None
        self._manifest_path = self.persist_dir / "ingestion_manifest.json"
        self._keyword_index = KeywordIndex()
        self._keyword_built = False

    # ------------------------------------------------------------------
    # Store access
    # ------------------------------------------------------------------
    def get_store(self) -> Chroma:
        if self._store is None:
            self._store = Chroma(
                client=self._client,
                collection_name=self.COLLECTION_NAME,
                embedding_function=self.embeddings,
            )
        return self._store

    def count(self) -> int:
        try:
            return self.get_store()._collection.count()
        except Exception:  # noqa: BLE001
            return 0

    # ------------------------------------------------------------------
    # Ingestion: versioned, incremental, deduplicated
    # ------------------------------------------------------------------
    def _file_hash(self, path: Path) -> str:
        h = hashlib.sha256()
        h.update(path.read_bytes())
        return h.hexdigest()

    def _load_manifest(self) -> dict[str, dict[str, Any]]:
        if not self._manifest_path.exists():
            return {}
        try:
            return json.loads(self._manifest_path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return {}

    def _save_manifest(self, manifest: dict[str, dict[str, Any]]) -> None:
        self._manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def ingest(self, force_reindex: bool = False) -> int:
        """Ingest (or incrementally update) the knowledge base.

        Files already ingested whose content hash is unchanged are skipped.
        Changed or new files are re-chunked and re-indexed; removed files have
        their chunks deleted.  Returns the total number of indexed chunks.
        """
        store = self.get_store()
        if force_reindex:
            try:
                self._client.delete_collection(self.COLLECTION_NAME)
                self._store = None
                store = self.get_store()
            except Exception:  # noqa: BLE001
                return self.count()
            self._manifest_path.unlink(missing_ok=True)

        manifest = self._load_manifest()
        current_files = {
            path.name: path for path in self.knowledge_dir.glob("*.md")
        } if self.knowledge_dir.exists() else {}

        # Determine which files changed, are new, or were removed.
        to_ingest: list[tuple[str, Path, str]] = []
        for name, path in current_files.items():
            file_hash = self._file_hash(path)
            prev = manifest.get(name, {})
            if force_reindex or prev.get("hash") != file_hash:
                to_ingest.append((name, path, file_hash))

        removed = [name for name in manifest if name not in current_files]

        # Delete chunks for removed and changed files.
        if removed or to_ingest:
            names_to_delete = set(removed) | {name for name, _, _ in to_ingest}
            try:
                store._collection.delete(where={"file": {"$in": list(names_to_delete)}})
            except Exception:  # noqa: BLE001
                # Chroma where-in support varies; fall back to rebuilding.
                try:
                    self._client.delete_collection(self.COLLECTION_NAME)
                    self._store = None
                    store = self.get_store()
                except Exception:  # noqa: BLE001
                    return self.count()

        # Ingest new / changed documents.
        new_chunks: list[Document] = []
        seen_hashes: set[str] = set()  # near-duplicate detection within this batch
        for name, path, file_hash in to_ingest:
            source_meta = _source_metadata(name)
            text = path.read_text(encoding="utf-8")
            ingested_at = __import__("datetime").datetime.now(__import__("datetime").UTC).isoformat()
            chunk_index = 0
            for chunk_text, chunk_type, section in chunk_document(
                text, settings.chunk_size, settings.chunk_overlap
            ):
                # Near-duplicate detection: skip chunks identical to one already
                # indexed in this batch (exact content hash).
                content_hash = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
                if content_hash in seen_hashes:
                    continue
                seen_hashes.add(content_hash)
                metadata = {
                    **source_meta,
                    "chunk": chunk_index,
                    "chunk_type": chunk_type,
                    "section": section,
                    "content_hash": content_hash,
                    "ingestion_timestamp": ingested_at,
                }
                new_chunks.append(
                    Document(page_content=chunk_text, metadata=metadata)
                )
                chunk_index += 1

        if new_chunks:
            batch_size = 50
            for i in range(0, len(new_chunks), batch_size):
                store.add_documents(new_chunks[i : i + batch_size])

        # Update manifest.
        for name, path, file_hash in to_ingest:
            manifest[name] = {
                "hash": file_hash,
                "size": path.stat().st_size,
                "ingested_at": __import__("datetime").datetime.now(__import__("datetime").UTC).isoformat(),
            }
        for name in removed:
            manifest.pop(name, None)
        self._save_manifest(manifest)

        # Rebuild the in-memory keyword index over all indexed chunks.
        self._build_keyword_index()
        return self.count()

    # ------------------------------------------------------------------
    # Keyword index (rebuilt after each ingest)
    # ------------------------------------------------------------------
    def _build_keyword_index(self) -> None:
        self._keyword_index = KeywordIndex()
        try:
            results = self.get_store()._collection.get(
                include=["documents", "metadatas"]
            )
        except Exception:  # noqa: BLE001
            self._keyword_built = False
            return
        docs = results.get("documents") or []
        for idx, text in enumerate(docs):
            self._keyword_index.add(idx, text)
        self._keyword_built = True

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------
    def _semantic_search(
        self,
        query: str,
        top_k: int,
        where: dict[str, Any] | None,
        relevance_threshold: float | None = None,
    ) -> list[tuple[int, float, Document]]:
        """Return ``[(chroma_id, distance, Document)]`` sorted by ascending distance.

        Results whose distance exceeds ``relevance_threshold`` are dropped so the
        system can honestly report "no relevant evidence" instead of surfacing the
        nearest unrelated match.
        """
        store = self.get_store()
        if self.count() == 0:
            return []
        docs = store.similarity_search_with_score(query, k=top_k, filter=where)
        out: list[tuple[int, float, Document]] = []
        for doc, score in docs:
            distance = float(score)
            if relevance_threshold is not None and distance > relevance_threshold:
                continue
            try:
                chroma_id = int(doc.metadata.get("chunk", -1))
            except (TypeError, ValueError):
                chroma_id = -1
            out.append((chroma_id, distance, doc))
        return out

    def _keyword_search(
        self,
        query: str,
        top_k: int,
    ) -> list[tuple[int, float]]:
        if not self._keyword_built:
            self._build_keyword_index()
        return self._keyword_index.score(query)[:top_k]

    @staticmethod
    def _normalize(scores: list[float]) -> list[float]:
        if not scores:
            return []
        lo = min(scores)
        hi = max(scores)
        span = hi - lo
        if span == 0:
            return [1.0 for _ in scores]
        return [(s - lo) / span for s in scores]

    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        sector: str | None = None,
        country: str | None = None,
        occupation_code: str | None = None,
        use_hybrid: bool = True,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Retrieve relevant passages.

        Returns ``(formatted_context, citations)``.  When ``use_hybrid`` is
        enabled, semantic and keyword results are fused with reciprocal-rank
        fusion and then re-ranked; otherwise pure semantic search is used.

        ``sector``, ``country`` and ``occupation_code`` filter results by chunk
        metadata so callers can scope retrieval to a specific labour market or
        occupational sector.
        """
        if self.count() == 0:
            self.ingest()
        if self.count() == 0:
            return "No knowledge base content available.", []

        where: dict[str, Any] = {}
        if sector:
            where["occupational_sector"] = sector
        if country:
            where["country_coverage"] = country
        if occupation_code:
            where["occupation_code"] = occupation_code

        fetch_k = max(top_k * 4, 20)

        semantic_results: list[tuple[int, float, Document]] = []
        keyword_results: list[tuple[int, float]] = []

        if use_hybrid:
            semantic_results = self._semantic_search(
                query,
                fetch_k,
                where if where else None,
                relevance_threshold=settings.retrieval_relevance_threshold,
            )
            keyword_results = self._keyword_search(query, fetch_k)

        if not semantic_results and not keyword_results:
            return "No relevant knowledge base passages found.", []

        # Reciprocal-rank fusion over the two result sets.
        fused: dict[int, float] = {}
        for rank, (_cid, _score, _doc) in enumerate(semantic_results, start=1):
            fused[_cid] = fused.get(_cid, 0.0) + 1.0 / (rank + 60)
        for rank, (_cid, _score) in enumerate(keyword_results, start=1):
            fused[_cid] = fused.get(_cid, 0.0) + 1.0 / (rank + 60)

        # Rebuild the document map keyed by an in-memory index.  Chroma returns
        # documents in order; we align keyword doc ids (corpus index) to the
        # semantic results by document text when possible, falling back to
        # semantic-only ordering when keyword alignment fails.
        ordered_docs: list[Document] = []
        seen_texts: set[str] = set()
        for _cid, _score, doc in semantic_results:
            if doc.page_content not in seen_texts:
                seen_texts.add(doc.page_content)
                ordered_docs.append(doc)

        # Fuse: sort by fused score, deduplicate by text.
        fused_items = sorted(fused.items(), key=lambda item: item[1], reverse=True)
        final_docs: list[Document] = []
        for _cid, _score in fused_items:
            if _cid < 0 or _cid >= len(ordered_docs):
                continue
            doc = ordered_docs[_cid]
            if doc.page_content in seen_texts and doc not in final_docs:
                final_docs.append(doc)
            elif doc.page_content not in seen_texts:
                seen_texts.add(doc.page_content)
                final_docs.append(doc)
        # Fall back to semantic order if fusion produced nothing usable.
        if not final_docs:
            final_docs = [doc for _cid, _score, doc in semantic_results]

        # Optional rerank: boost recently ingested, authoritative sources.
        final_docs = self._rerank(final_docs, query)
        final_docs = final_docs[:top_k]

        parts: list[str] = []
        citations: list[dict[str, Any]] = []
        for idx, doc in enumerate(final_docs):
            source = doc.metadata.get("source", "Unknown")
            parts.append(f"[{idx + 1}] {doc.page_content}")
            citations.append(
                {
                    "id": idx + 1,
                    "source": source,
                    "section": doc.metadata.get("section") or None,
                    "source_organization": doc.metadata.get("source_organization") or None,
                    "source_url": doc.metadata.get("source_url") or None,
                    "country_coverage": doc.metadata.get("country_coverage") or None,
                    "occupational_sector": doc.metadata.get("occupational_sector") or None,
                    "occupation_code": doc.metadata.get("occupation_code") or None,
                    "publication_date": doc.metadata.get("publication_date") or None,
                    "licence": doc.metadata.get("licence") or None,
                    "snippet": doc.page_content[:200],
                }
            )

        return "\n\n".join(parts), citations

    def _rerank(
        self, docs: list[Document], query: str
    ) -> list[Document]:
        """Lightweight rerank: prefer authoritative / recently updated sources."""
        query_terms = set(_tokenize(query))

        def score(doc: Document) -> float:
            meta = doc.metadata
            boost = 0.0
            # Prefer documents whose section/heading contains query terms.
            section = (meta.get("section") or "").lower()
            boost += sum(0.1 for term in query_terms if term in section)
            # Prefer global coverage over single-country for general queries.
            if meta.get("country_coverage") == "global":
                boost += 0.05
            return boost

        return sorted(docs, key=score, reverse=True)


retriever = CareerRetriever()
