"""Agentic RAG retriever over the career knowledge base.

Upgraded from the original pure-semantic, fixed-size-chunk implementation to a
hybrid retrieval stack:

* heading-aware Markdown chunking that preserves section structure
* rich, source-traceable metadata on every chunk
* semantic retrieval (ChromaDB + local sentence-transformer embeddings)
* keyword retrieval (in-memory TF-IDF style scorer, no new dependency)
* hybrid retrieval with reciprocal-rank fusion over *stable* chunk IDs
* country / sector / occupation metadata filtering applied to both paths
* near-duplicate detection at ingest time
* versioned, incremental re-indexing driven by per-file content hashes

Every retrieved passage remains traceable to its original source through the
citation metadata returned alongside the context.
"""

from __future__ import annotations

import datetime as _dt
import hashlib
import json
import math
import re
from pathlib import Path
from typing import Any

from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from career_compass.config import settings

# Minimum body length for a chunk to be indexed.  Prevents indexing bare
# headings or near-empty fragments that carry no retrieval value.
MIN_CHUNK_CHARS = 20

# Reciprocal-rank fusion constant.
_RRF_K = 60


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
# Source registry: provenance metadata for each knowledge document
# ---------------------------------------------------------------------------
#
# Only fields that have been verified against the actual documents are
# populated.  URLs, publication dates and occupation codes are *not* asserted
# unless they can be traced to the source; they are left as ``None`` and
# serialised as ``null`` so callers never mistake an invention for a fact.
# The five career guides are CareerCompass-authored guidance; they do not
# constitute independently authoritative global occupational evidence.
# ---------------------------------------------------------------------------

SOURCE_REGISTRY: dict[str, dict[str, Any]] = {
    "software_engineering.md": {
        "title": "Software Engineering Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": None,
        "country_coverage": None,
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": None,
        "occupation_code": None,
        "publication_date": None,
        "last_updated": None,
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
        "authoritative": False,
    },
    "product_management.md": {
        "title": "Product Management Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": None,
        "country_coverage": None,
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": None,
        "occupation_code": None,
        "publication_date": None,
        "last_updated": None,
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
        "authoritative": False,
    },
    "healthcare_nursing.md": {
        "title": "Healthcare and Nursing Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": None,
        "country_coverage": None,
        "occupational_sector": "Health and Social Work",
        "isco_major_group": None,
        "occupation_code": None,
        "publication_date": None,
        "last_updated": None,
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
        "authoritative": False,
    },
    "data_science.md": {
        "title": "Data Science and AI Engineering Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": None,
        "country_coverage": None,
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": None,
        "occupation_code": None,
        "publication_date": None,
        "last_updated": None,
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
        "authoritative": False,
    },
    "cybersecurity.md": {
        "title": "Cybersecurity Career Guide",
        "source_organization": "CareerCompass AI",
        "source_url": None,
        "country_coverage": None,
        "occupational_sector": "Information and Communication Technology",
        "isco_major_group": None,
        "occupation_code": None,
        "publication_date": None,
        "last_updated": None,
        "licence": "CareerCompass AI proprietary",
        "dataset_version": "1.0.0",
        "authoritative": False,
    },
}


def _source_metadata(file_name: str) -> dict[str, Any]:
    """Return the registry metadata for a knowledge file, with safe defaults."""
    info = SOURCE_REGISTRY.get(file_name, {})
    return {
        "source": info.get("title", Path(file_name).stem.replace("_", " ").title()),
        "source_organization": info.get("source_organization", "CareerCompass AI"),
        "source_url": info.get("source_url"),
        "country_coverage": info.get("country_coverage"),
        "occupational_sector": info.get("occupational_sector", ""),
        "isco_major_group": info.get("isco_major_group"),
        "occupation_code": info.get("occupation_code"),
        "publication_date": info.get("publication_date"),
        "last_updated": info.get("last_updated"),
        "licence": info.get("licence", ""),
        "dataset_version": info.get("dataset_version", ""),
        "authoritative": info.get("authoritative", False),
        "file": file_name,
    }


def _iso_now() -> str:
    return _dt.datetime.now(_dt.UTC).isoformat()


# ---------------------------------------------------------------------------
# Heading-aware chunking
# ---------------------------------------------------------------------------

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


def _tokenize(text: str) -> list[str]:
    """Lowercase, alphanumeric-only tokenisation for keyword scoring."""
    return re.findall(r"[a-z0-9]+", text.lower())


def _split_sections(text: str) -> list[tuple[str, str | None, str]]:
    """Split Markdown into (heading_path, heading_text, body) triples.

    The heading line is *not* part of the body, so headings are never repeated
    inside a body chunk.  ``heading_path`` preserves the ancestor hierarchy
    (e.g. ``Software Engineering > Core responsibilities``).
    """
    lines = text.split("\n")
    sections: list[tuple[str, str | None, str]] = []
    current_path: list[str] = []
    current_heading: str | None = None
    current_lines: list[str] = []

    def flush() -> None:
        nonlocal current_lines, current_heading
        body = "\n".join(current_lines).strip()
        if current_heading is not None or body:
            sections.append((" > ".join(current_path), current_heading, body))
        current_lines = []
        current_heading = None

    for line in lines:
        match = _HEADING_RE.match(line)
        if match:
            flush()
            level = len(match.group(1))
            heading_text = match.group(2).strip()
            current_path = current_path[: level - 1] + [heading_text]
            current_heading = heading_text
        else:
            current_lines.append(line)

    flush()
    if not sections and text.strip():
        sections.append(("", None, text.strip()))
    return sections


def _chunk_fixed(text: str, size: int, overlap: int) -> list[str]:
    """Split text into fixed-size overlapping pieces."""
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
    min_chunk_chars: int = MIN_CHUNK_CHARS,
) -> list[tuple[str, str, str, str]]:
    """Chunk a document heading-aware.

    Returns a list of ``(chunk_text, chunk_type, section, heading_path)``
    tuples.  ``chunk_type`` is ``"heading"`` for the heading itself and
    ``"body"`` for the section body.  The heading line is never duplicated
    inside a body chunk.  Chunks shorter than ``min_chunk_chars`` are dropped.
    """
    if not text:
        return []
    pieces: list[tuple[str, str, str, str]] = []
    sections = _split_sections(text)
    for section, heading_text, body in sections:
        # Emit the heading as its own chunk when it is meaningful.
        if heading_text and len(heading_text) >= 3:
            pieces.append((heading_text, "heading", section, section))
        # Emit body pieces; the heading line is not part of the body.
        for chunk_text in _chunk_fixed(body, size, overlap):
            if len(chunk_text) >= min_chunk_chars:
                pieces.append((chunk_text, "body", section, section))
    # Degenerate: no headings at all -> fall back to fixed-size chunking.
    if not pieces:
        for chunk_text in _chunk_fixed(text, size, overlap):
            if len(chunk_text) >= min_chunk_chars:
                pieces.append((chunk_text, "body", "", ""))
    return pieces


# ---------------------------------------------------------------------------
# Stable chunk identity
# ---------------------------------------------------------------------------

def _chunk_id(file_name: str, content_hash: str, index: int) -> str:
    """Return a deterministic, globally unique id for a chunk.

    The id is stable across re-ingestions of the same content, which lets
    semantic and keyword retrieval refer to exactly the same underlying
    document and makes de-duplication reliable.
    """
    return f"{file_name}:{content_hash[:16]}:{index}"


# ---------------------------------------------------------------------------
# Keyword (TF-IDF style) scorer -- pure standard library, no new dependency
# ---------------------------------------------------------------------------

class KeywordIndex:
    """In-memory inverted index keyed by stable chunk id.

    Results carry metadata so country / sector / occupation filters can be
    applied at query time.
    """

    def __init__(self) -> None:
        # chunk_id -> {"text": str, "metadata": dict}
        self._documents: dict[str, dict[str, Any]] = {}
        self._term_docs: dict[str, set[str]] = {}
        self._doc_lengths: dict[str, int] = {}
        self._avgdl: float = 0.0

    def add(self, chunk_id: str, text: str, metadata: dict[str, Any]) -> None:
        tokens = _tokenize(text)
        self._documents[chunk_id] = {"text": text, "metadata": metadata}
        self._doc_lengths[chunk_id] = len(tokens)
        for term in set(tokens):
            self._term_docs.setdefault(term, set()).add(chunk_id)
        self._avgdl = (
            sum(self._doc_lengths.values()) / max(len(self._doc_lengths), 1)
        )

    def _idf(self, term: str) -> float:
        df = len(self._term_docs.get(term, set()))
        return math.log((len(self._documents) + 1) / (df + 1)) + 1.0

    def score(
        self,
        query: str,
        where: dict[str, Any] | None = None,
        country: str | None = None,
    ) -> list[tuple[str, float]]:
        """Return ``[(chunk_id, score)]`` sorted by descending relevance.

        ``where`` filters by metadata (sector / occupation) and ``country``
        filters by country coverage; both are applied before scoring so the
        keyword path obeys the same constraints as the semantic path.
        """
        query_terms = _tokenize(query)
        if not query_terms or not self._documents:
            return []
        candidate_ids = self._filter_ids(where, country)
        if not candidate_ids:
            return []
        scores: dict[str, float] = {}
        for term in query_terms:
            idf = self._idf(term)
            for chunk_id in self._term_docs.get(term, set()) & candidate_ids:
                doc = self._documents[chunk_id]
                tokens = doc["tokens"] if "tokens" in doc else _tokenize(doc["text"])
                tf = tokens.count(term) / max(len(tokens), 1)
                scores[chunk_id] = scores.get(chunk_id, 0.0) + tf * idf
        return sorted(scores.items(), key=lambda item: item[1], reverse=True)

    def _filter_ids(
        self,
        where: dict[str, Any] | None,
        country: str | None = None,
    ) -> set[str]:
        if not self._documents:
            return set()
        result: set[str] = set()
        for chunk_id, doc in self._documents.items():
            meta = doc["metadata"]
            if self._matches(meta, where) and CareerRetriever._country_allows(
                meta.get("country_coverage"), country
            ):
                result.add(chunk_id)
        return result

    @staticmethod
    def _matches(meta: dict[str, Any], where: dict[str, Any]) -> bool:
        for key, value in where.items():
            actual = meta.get(key)
            if isinstance(value, dict):
                # Support Mongo-style operators ($in).
                for op, op_value in value.items():
                    if op == "$in":
                        if actual not in op_value:
                            return False
                    else:
                        return False
            elif actual != value:
                return False
        return True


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
        # ChromaDB is a heavyweight optional dependency (used only by the RAG
        # retriever).  It is imported lazily in get_store() so that the
        # Vercel serverless function bundle does not have to carry ChromaDB /
        # sentence-transformers / PyTorch unless RAG ingestion is actually
        # performed.  See requirements.txt / pyproject.toml for the optional
        # ``ingestion`` dependency group.
        self.knowledge_dir = knowledge_dir or settings.base_dir / "data" / "knowledge_base"
        self.persist_dir = persist_dir or settings.base_dir / "data" / "vector_store"
        self.persist_dir.mkdir(parents=True, exist_ok=True)
        self.embeddings = embeddings or LocalEmbeddings()
        self._client: Any = None  # Created lazily in get_store()
        self._store: Any = None
        self._manifest_path = self.persist_dir / "ingestion_manifest.json"
        self._keyword_index = KeywordIndex()
        self._keyword_built = False

    # ------------------------------------------------------------------
    # Store access
    # ------------------------------------------------------------------
    def get_store(self) -> Any:
        if self._store is None:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            from langchain_chroma import Chroma

            if self._client is None:
                self._client = chromadb.PersistentClient(
                    path=str(self.persist_dir),
                    settings=ChromaSettings(anonymized_telemetry=False, is_persistent=True),
                )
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

    def _indexed_files(self) -> set[str]:
        """Return the set of file names currently represented in the index."""
        try:
            result = self.get_store()._collection.get(include=["metadatas"])
        except Exception:  # noqa: BLE001
            return set()
        metadatas = result.get("metadatas") or []
        return {m.get("file") for m in metadatas if m and m.get("file")}

    # ------------------------------------------------------------------
    # Ingestion: versioned, incremental, deduplicated, crash-safe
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

        Crash-safe ordering:

        1. Reconcile: delete index entries for files present in the index but
           absent from both the manifest and the filesystem (leftovers from an
           interrupted previous run).
        2. Delete chunks for removed and changed files.
        3. Add new / changed chunks with stable ids.
        4. Persist the manifest *after* the index write succeeds.
        5. Rebuild the in-memory keyword index.

        Returns the total number of indexed chunks.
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

        # --- Reconcile orphaned index entries from an interrupted run -------
        indexed_files = self._indexed_files()
        known_files = set(manifest) | set(current_files)
        orphans = indexed_files - known_files
        if orphans:
            try:
                store._collection.delete(where={"file": {"$in": sorted(orphans)}})
            except Exception:  # noqa: BLE001, S110
                pass

        # --- Determine what changed ----------------------------------------
        to_ingest: list[tuple[str, Path, str]] = []
        for name, path in current_files.items():
            file_hash = self._file_hash(path)
            prev = manifest.get(name, {})
            if force_reindex or prev.get("hash") != file_hash:
                to_ingest.append((name, path, file_hash))

        removed = [name for name in manifest if name not in current_files]

        # --- Delete chunks for removed and changed files -------------------
        names_to_delete = set(removed) | {name for name, _, _ in to_ingest}
        if names_to_delete:
            try:
                store._collection.delete(
                    where={"file": {"$in": sorted(names_to_delete)}}
                )
            except Exception:  # noqa: BLE001
                # Chroma where-in support varies; rebuild the collection.
                try:
                    self._client.delete_collection(self.COLLECTION_NAME)
                    self._store = None
                    store = self.get_store()
                except Exception:  # noqa: BLE001
                    return self.count()

        # --- Ingest new / changed documents --------------------------------
        new_chunks: list[Document] = []
        new_ids: list[str] = []
        seen_hashes: set[str] = set()  # near-duplicate detection within batch
        from langchain_core.documents import Document
        for name, path, file_hash in to_ingest:
            source_meta = _source_metadata(name)
            text = path.read_text(encoding="utf-8")
            ingested_at = _iso_now()
            chunk_index = 0
            for chunk_text, chunk_type, section, heading_path in chunk_document(
                text, settings.chunk_size, settings.chunk_overlap
            ):
                content_hash = hashlib.sha256(chunk_text.encode("utf-8")).hexdigest()
                if content_hash in seen_hashes:
                    continue
                seen_hashes.add(content_hash)
                chunk_id = _chunk_id(name, content_hash, chunk_index)
                metadata = {
                    **source_meta,
                    "chunk": chunk_index,
                    "chunk_type": chunk_type,
                    "section": section,
                    "heading_path": heading_path,
                    "content_hash": content_hash,
                    "ingestion_timestamp": ingested_at,
                }
                new_chunks.append(
                    Document(page_content=chunk_text, metadata=metadata, id=chunk_id)
                )
                new_ids.append(chunk_id)
                chunk_index += 1

        if new_chunks:
            batch_size = 50
            for i in range(0, len(new_chunks), batch_size):
                store.add_documents(
                    new_chunks[i : i + batch_size],
                    ids=new_ids[i : i + batch_size],
                )

        # --- Persist manifest only after the index write succeeded ---------
        for name, path, file_hash in to_ingest:
            manifest[name] = {
                "hash": file_hash,
                "size": path.stat().st_size,
                "ingested_at": _iso_now(),
            }
        for name in removed:
            manifest.pop(name, None)
        self._save_manifest(manifest)

        # --- Rebuild the in-memory keyword index ---------------------------
        self._build_keyword_index()
        return self.count()

    # ------------------------------------------------------------------
    # Keyword index (rebuilt after each ingest)
    # ------------------------------------------------------------------
    def _build_keyword_index(self) -> None:
        self._keyword_index = KeywordIndex()
        try:
            result = self.get_store()._collection.get(
                include=["documents", "metadatas", "ids"]
            )
        except Exception:  # noqa: BLE001
            self._keyword_built = False
            return
        docs = result.get("documents") or []
        metadatas = result.get("metadatas") or []
        ids = result.get("ids") or []
        for chunk_id, text, metadata in zip(ids, docs, metadatas):
            if metadata is None:
                metadata = {}
            self._keyword_index.add(chunk_id, text, metadata)
        self._keyword_built = True

    # ------------------------------------------------------------------
    # Retrieval
    # ------------------------------------------------------------------
    def _build_where(
        self,
        sector: str | None,
        occupation_code: str | None,
    ) -> dict[str, Any] | None:
        """Build a Chroma-compatible metadata filter (sector / occupation only).

        Country coverage is applied as a post-filter on both retrieval paths
        because ChromaDB rejects ``None`` values inside ``$in`` lists and does
        not support ``OR`` unions needed for "global or country" matching.
        """
        where: dict[str, Any] = {}
        if sector:
            where["occupational_sector"] = sector
        if occupation_code:
            where["occupation_code"] = occupation_code
        return where or None

    @staticmethod
    def _country_allows(meta_country: Any, country: str | None) -> bool:
        """Return True when a document with ``meta_country`` matches a query
        scoped to ``country``.

        A document with unspecified coverage (``None``) or global coverage is
        applicable everywhere; a country-specific document matches only its own
        country.  When no country is requested, everything passes.
        """
        if country is None:
            return True
        return meta_country is None or meta_country == "global" or meta_country == country

    def _semantic_search(
        self,
        query: str,
        top_k: int,
        where: dict[str, Any] | None,
        country: str | None = None,
        relevance_threshold: float | None = None,
    ) -> list[tuple[str, float, Document]]:
        """Return ``[(chunk_id, distance, Document)]`` sorted ascending.

        Results whose distance exceeds ``relevance_threshold`` are dropped, and
        results failing the country post-filter are removed, so the system can
        honestly report "no relevant evidence" instead of surfacing the nearest
        unrelated match.
        """
        store = self.get_store()
        if self.count() == 0:
            return []
        docs = store.similarity_search_with_score(query, k=top_k, filter=where)
        out: list[tuple[str, float, Document]] = []
        for doc, score in docs:
            distance = float(score)
            if relevance_threshold is not None and distance > relevance_threshold:
                continue
            if not self._country_allows(doc.metadata.get("country_coverage"), country):
                continue
            chunk_id = doc.metadata.get("id") or doc.id
            out.append((str(chunk_id), distance, doc))
        return out

    def _keyword_search(
        self,
        query: str,
        top_k: int,
        where: dict[str, Any] | None,
        country: str | None = None,
    ) -> list[tuple[str, float]]:
        if not self._keyword_built:
            self._build_keyword_index()
        return self._keyword_index.score(query, where=where, country=country)[:top_k]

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
        fusion over stable chunk ids; otherwise pure semantic search is used.

        ``sector``, ``country`` and ``occupation_code`` filter results by chunk
        metadata on *both* retrieval paths before fusion.  When a country is
        requested, globally applicable documents are included alongside
        country-specific ones.
        """
        if self.count() == 0:
            self.ingest()
        if self.count() == 0:
            return "No knowledge base content available.", []

        where = self._build_where(sector, occupation_code)
        fetch_k = max(top_k * 4, 20)

        semantic_results: list[tuple[str, float, Document]] = []
        keyword_results: list[tuple[str, float]] = []

        if use_hybrid:
            semantic_results = self._semantic_search(
                query,
                fetch_k,
                where,
                country=country,
                relevance_threshold=settings.retrieval_relevance_threshold,
            )
            keyword_results = self._keyword_search(
                query, fetch_k, where, country=country
            )
            # Keyword has no distance threshold, so drop weak matches that are
            # unlikely to be relevant (prevents incorrect source identity such
            # as surfacing cybersecurity for a nursing query).  Keep results
            # within a factor of the best keyword score.
            if keyword_results:
                best = keyword_results[0][1]
                floor = 0.25 * best if best > 0 else 0.0
                keyword_results = [
                    (cid, score) for cid, score in keyword_results if score >= floor
                ]

        if not semantic_results and not keyword_results:
            return "No relevant knowledge base passages found.", []

        # Reciprocal-rank fusion over stable chunk ids.
        fused: dict[str, float] = {}
        for rank, (chunk_id, _score, _doc) in enumerate(semantic_results, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (rank + _RRF_K)
        for rank, (chunk_id, _score) in enumerate(keyword_results, start=1):
            fused[chunk_id] = fused.get(chunk_id, 0.0) + 1.0 / (rank + _RRF_K)

        # Build a doc map from both result sets, keyed by stable chunk id.
        doc_map: dict[str, Document] = {}
        for chunk_id, _score, doc in semantic_results:
            doc_map.setdefault(chunk_id, doc)
        # Keyword-only results: reconstruct Documents from stored metadata.
        if keyword_results:
            try:
                result = self.get_store()._collection.get(
                    ids=[cid for cid, _ in keyword_results],
                    include=["documents", "metadatas"],
                )
            except Exception:  # noqa: BLE001
                result = {}
            kw_ids = result.get("ids") or []
            kw_texts = result.get("documents") or []
            kw_metas = result.get("metadatas") or []
            for chunk_id, text, metadata in zip(kw_ids, kw_texts, kw_metas):
                if metadata is None:
                    metadata = {}
                doc_map.setdefault(str(chunk_id), Document(
                    page_content=text or "", metadata=metadata, id=str(chunk_id)
                ))

        # Fuse: sort by fused score, de-duplicate by stable chunk id.
        fused_items = sorted(fused.items(), key=lambda item: item[1], reverse=True)
        final_docs: list[Document] = []
        seen_ids: set[str] = set()
        for chunk_id, _score in fused_items:
            doc = doc_map.get(chunk_id)
            if doc is None or chunk_id in seen_ids:
                continue
            seen_ids.add(chunk_id)
            final_docs.append(doc)

        # Fall back to semantic order if fusion produced nothing usable.
        if not final_docs:
            final_docs = [doc for _cid, _score, doc in semantic_results]

        # Optional rerank: prefer sections whose heading matches query terms.
        final_docs = self._rerank(final_docs, query)
        final_docs = final_docs[:top_k]

        parts: list[str] = []
        citations: list[dict[str, Any]] = []
        for idx, doc in enumerate(final_docs):
            meta = doc.metadata
            source = meta.get("source") or "Unknown"
            parts.append(f"[{idx + 1}] {doc.page_content}")
            citations.append(
                {
                    "id": idx + 1,
                    "source": source,
                    "section": meta.get("section") or None,
                    "heading_path": meta.get("heading_path") or None,
                    "source_organization": meta.get("source_organization") or None,
                    "source_url": meta.get("source_url"),
                    "country_coverage": meta.get("country_coverage"),
                    "occupational_sector": meta.get("occupational_sector") or None,
                    "isco_major_group": meta.get("isco_major_group"),
                    "occupation_code": meta.get("occupation_code"),
                    "publication_date": meta.get("publication_date"),
                    "last_updated": meta.get("last_updated"),
                    "licence": meta.get("licence") or None,
                    "authoritative": meta.get("authoritative", False),
                    "snippet": doc.page_content[:200],
                }
            )

        return "\n\n".join(parts), citations

    def _rerank(
        self, docs: list[Document], query: str
    ) -> list[Document]:
        """Lightweight rerank: boost sections whose heading matches query."""
        query_terms = set(_tokenize(query))

        def score(doc: Document) -> float:
            meta = doc.metadata
            boost = 0.0
            heading_path = (meta.get("heading_path") or "").lower()
            boost += sum(0.1 for term in query_terms if term in heading_path)
            return boost

        return sorted(docs, key=score, reverse=True)


retriever = CareerRetriever()
