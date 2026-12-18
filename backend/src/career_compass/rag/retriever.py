"""Agentic RAG retriever using ChromaDB and local sentence-transformer embeddings.

Loads career domain documents from the knowledge base, chunks them, and provides
semantic search. The agent decides when to call this retrieval tool, making the
RAG behaviour agentic rather than a fixed pre-retrieval step.
"""

from pathlib import Path
from typing import Any

import chromadb
from chromadb.config import Settings as ChromaSettings
from langchain_chroma import Chroma
from langchain_core.documents import Document
from langchain_core.embeddings import Embeddings

from career_compass.config import settings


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


def _load_documents(knowledge_dir: Path) -> list[Document]:
    docs: list[Document] = []
    if not knowledge_dir.exists():
        return docs
    for path in sorted(knowledge_dir.glob("*.md")):
        text = path.read_text(encoding="utf-8")
        title = path.stem.replace("_", " ").title()
        docs.append(
            Document(
                page_content=text,
                metadata={"source": title, "file": path.name},
            )
        )
    return docs


def _chunk(text: str, size: int, overlap: int) -> list[str]:
    if not text:
        return []
    chunks: list[str] = []
    start = 0
    while start < len(text):
        end = min(start + size, len(text))
        chunks.append(text[start:end])
        if end >= len(text):
            break
        start = end - overlap
        start = max(start, 0)
    return chunks


class CareerRetriever:
    """Semantic retriever over the career knowledge base."""

    COLLECTION_NAME = "career_knowledge_base"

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

    def ingest(self, force_reindex: bool = False) -> int:
        store = self.get_store()
        current = self.count()
        if current > 0 and not force_reindex:
            return current

        if force_reindex and current > 0:
            try:
                self._client.delete_collection(self.COLLECTION_NAME)
                self._store = None
                store = self.get_store()
            except Exception:  # noqa: BLE001
                return current

        raw_docs = _load_documents(self.knowledge_dir)
        if not raw_docs:
            return 0

        chunks: list[Document] = []
        for doc in raw_docs:
            for i, chunk_text in enumerate(
                _chunk(doc.page_content, settings.chunk_size, settings.chunk_overlap)
            ):
                chunks.append(
                    Document(
                        page_content=chunk_text,
                        metadata={
                            **doc.metadata,
                            "chunk": i,
                        },
                    )
                )

        if not chunks:
            return 0

        batch_size = 50
        for i in range(0, len(chunks), batch_size):
            store.add_documents(chunks[i : i + batch_size])

        return self.count()

    def retrieve(
        self,
        query: str,
        top_k: int = 4,
        sector: str | None = None,
    ) -> tuple[str, list[dict[str, Any]]]:
        """Retrieve relevant passages. Returns (formatted_context, citations)."""
        store = self.get_store()
        if self.count() == 0:
            self.ingest()
        if self.count() == 0:
            return "No knowledge base content available.", []

        results = store.similarity_search(query, k=top_k)
        if not results:
            return "No relevant knowledge base passages found.", []

        parts: list[str] = []
        citations: list[dict[str, Any]] = []
        for idx, doc in enumerate(results):
            source = doc.metadata.get("source", "Unknown")
            parts.append(f"[{idx + 1}] {doc.page_content}")
            citations.append(
                {
                    "id": idx + 1,
                    "source": source,
                    "snippet": doc.page_content[:200],
                }
            )

        return "\n\n".join(parts), citations


retriever = CareerRetriever()
