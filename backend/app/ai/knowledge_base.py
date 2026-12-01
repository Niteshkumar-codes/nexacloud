"""
RAG (Retrieval-Augmented Generation) Knowledge Base Service.

Provides document ingestion, text chunking, embedding, and semantic
retrieval for troubleshooting documentation.

Storage strategy:
- Primary: ChromaDB (vector store) when available.
- Fallback: SQLite-backed keyword search via a simple TF-IDF adapter,
  clearly labelled as keyword-only (not semantic vector search).

This module never silently degrades — it always reports which backend
it is using.
"""
import hashlib
import logging
import os
import re
import uuid
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

# ── Document model ────────────────────────────────────────────────────────────

CHUNK_SIZE = 800        # characters per chunk
CHUNK_OVERLAP = 100     # overlap between adjacent chunks
TOP_K = 5               # number of chunks to retrieve


class DocumentChunk:
    def __init__(self, text: str, source: str, chunk_index: int, doc_id: str):
        self.text = text
        self.source = source
        self.chunk_index = chunk_index
        self.doc_id = doc_id
        self.id = hashlib.sha256(f"{doc_id}:{chunk_index}".encode()).hexdigest()[:16]


class RetrievedChunk:
    def __init__(self, text: str, source: str, score: float, chunk_index: int):
        self.text = text
        self.source = source
        self.score = score
        self.chunk_index = chunk_index

    def to_dict(self) -> dict:
        return {
            "text": self.text,
            "source": self.source,
            "score": round(self.score, 4),
            "chunk_index": self.chunk_index,
        }


# ── Text chunking ─────────────────────────────────────────────────────────────

def chunk_text(text: str, source: str, doc_id: str) -> list[DocumentChunk]:
    """Split text into overlapping chunks."""
    chunks = []
    start = 0
    idx = 0
    while start < len(text):
        end = start + CHUNK_SIZE
        chunk = text[start:end]
        if chunk.strip():
            chunks.append(DocumentChunk(chunk, source, idx, doc_id))
            idx += 1
        if end >= len(text):
            break
        start = end - CHUNK_OVERLAP
    return chunks


def extract_text_from_file(file_path: str) -> str:
    """Extract text from .txt or .md files. PDF requires pypdf."""
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix in (".txt", ".md", ".rst"):
        return path.read_text(encoding="utf-8", errors="ignore")

    if suffix == ".pdf":
        try:
            import pypdf
            reader = pypdf.PdfReader(str(path))
            return "\n".join(
                page.extract_text() or "" for page in reader.pages
            )
        except ImportError:
            raise RuntimeError(
                "pypdf is required for PDF ingestion. "
                "Install with: pip install pypdf"
            )

    raise ValueError(f"Unsupported file type: {suffix}. Supported: .txt, .md, .rst, .pdf")


# ── ChromaDB backend ──────────────────────────────────────────────────────────

class ChromaBackend:
    """Vector store backend using ChromaDB with sentence-transformers embeddings."""

    COLLECTION_NAME = "nexacloud_docs"

    def __init__(self):
        self._client = None
        self._collection = None

    def _init(self):
        if self._client is not None:
            return
        try:
            import chromadb
            from chromadb.config import Settings as ChromaSettings
            from app.core.config import settings

            persist_dir = os.environ.get("CHROMADB_PERSIST_DIR", settings.CHROMADB_PERSIST_DIR)
            os.makedirs(persist_dir, exist_ok=True)

            self._client = chromadb.PersistentClient(
                path=persist_dir,
                settings=ChromaSettings(anonymized_telemetry=False),
            )
            self._collection = self._client.get_or_create_collection(
                name=settings.CHROMADB_COLLECTION or self.COLLECTION_NAME,
                metadata={"hnsw:space": "cosine"},
            )
            logger.info("ChromaDB backend initialized at %s", persist_dir)
        except ImportError as exc:
            raise RuntimeError(
                "ChromaDB not installed. Install with: pip install chromadb\n"
                "On Windows, C++ Build Tools are required. "
                "Alternatively, use the keyword search fallback."
            ) from exc

    def ingest_chunks(self, chunks: list[DocumentChunk]) -> int:
        self._init()
        if not chunks:
            return 0
        self._collection.upsert(
            ids=[c.id for c in chunks],
            documents=[c.text for c in chunks],
            metadatas=[{"source": c.source, "chunk_index": c.chunk_index, "doc_id": c.doc_id} for c in chunks],
        )
        return len(chunks)

    def query(self, query_text: str, top_k: int = TOP_K) -> list[RetrievedChunk]:
        self._init()
        total = self._collection.count()
        if total == 0:
            return []
        results = self._collection.query(
            query_texts=[query_text],
            n_results=min(top_k, total),
        )
        retrieved = []
        if not results["documents"] or not results["documents"][0]:
            return retrieved
        for doc, meta, dist in zip(
            results["documents"][0],
            results["metadatas"][0],
            results["distances"][0],
        ):
            # ChromaDB cosine distance: 0 = identical, 2 = opposite
            score = 1.0 - (dist / 2.0)
            retrieved.append(
                RetrievedChunk(
                    text=doc,
                    source=meta.get("source", "unknown"),
                    score=score,
                    chunk_index=meta.get("chunk_index", 0),
                )
            )
        return retrieved

    @property
    def backend_name(self) -> str:
        return "chromadb-vector"


# ── Keyword fallback backend ──────────────────────────────────────────────────

class KeywordFallbackBackend:
    """
    Simple in-memory TF-IDF keyword search.

    This is a clearly-labelled fallback used ONLY when ChromaDB is unavailable.
    It is NOT semantic vector search and will produce weaker results.
    """

    def __init__(self):
        self._chunks: list[DocumentChunk] = []

    def ingest_chunks(self, chunks: list[DocumentChunk]) -> int:
        # Deduplicate by chunk id
        existing_ids = {c.id for c in self._chunks}
        new_chunks = [c for c in chunks if c.id not in existing_ids]
        self._chunks.extend(new_chunks)
        return len(new_chunks)

    def query(self, query_text: str, top_k: int = TOP_K) -> list[RetrievedChunk]:
        """Very simple keyword overlap score — not semantic search."""
        query_tokens = set(re.findall(r"\w+", query_text.lower()))
        scored = []
        for chunk in self._chunks:
            chunk_tokens = set(re.findall(r"\w+", chunk.text.lower()))
            overlap = len(query_tokens & chunk_tokens)
            if overlap > 0:
                score = overlap / max(len(query_tokens), 1)
                scored.append((score, chunk))
        scored.sort(key=lambda x: x[0], reverse=True)
        return [
            RetrievedChunk(c.text, c.source, s, c.chunk_index)
            for s, c in scored[:top_k]
        ]

    @property
    def backend_name(self) -> str:
        return "keyword-fallback (NOT vector search)"


# ── Knowledge base facade ─────────────────────────────────────────────────────

class KnowledgeBase:
    """
    Unified knowledge base interface.

    Attempts ChromaDB first; falls back to keyword search with a warning.
    Always reports which backend is active.
    """

    def __init__(self):
        self._backend = None

    def _get_backend(self):
        if self._backend is not None:
            return self._backend
        try:
            b = ChromaBackend()
            b._init()  # test init
            self._backend = b
            logger.info("KnowledgeBase using ChromaDB vector backend")
        except Exception as exc:
            logger.warning(
                "ChromaDB unavailable (%s) — using keyword fallback. "
                "Semantic retrieval quality will be significantly reduced.",
                exc,
            )
            self._backend = KeywordFallbackBackend()
        return self._backend

    @property
    def backend_name(self) -> str:
        return self._get_backend().backend_name

    def ingest_file(self, file_path: str, source_name: Optional[str] = None) -> dict:
        """
        Ingest a document file (txt, md, pdf) into the knowledge base.
        Returns ingestion metadata.
        """
        source = source_name or Path(file_path).name
        doc_id = hashlib.sha256(source.encode()).hexdigest()[:12]

        text = extract_text_from_file(file_path)
        if not text.strip():
            raise ValueError(f"No text extracted from {file_path}")

        chunks = chunk_text(text, source, doc_id)
        backend = self._get_backend()
        count = backend.ingest_chunks(chunks)

        logger.info(
            "Ingested %d chunks from %s via %s", count, source, backend.backend_name
        )
        return {
            "source": source,
            "doc_id": doc_id,
            "chunks_ingested": count,
            "characters": len(text),
            "backend": backend.backend_name,
        }

    def ingest_text(self, text: str, source: str) -> dict:
        """Ingest raw text directly."""
        doc_id = hashlib.sha256(source.encode()).hexdigest()[:12]
        chunks = chunk_text(text, source, doc_id)
        backend = self._get_backend()
        count = backend.ingest_chunks(chunks)
        return {
            "source": source,
            "doc_id": doc_id,
            "chunks_ingested": count,
            "characters": len(text),
            "backend": backend.backend_name,
        }

    def retrieve(self, query: str, top_k: int = TOP_K) -> list[RetrievedChunk]:
        """Retrieve relevant chunks for a query."""
        if not query.strip():
            return []
        backend = self._get_backend()
        return backend.query(query, top_k=top_k)

    def format_context(self, chunks: list[RetrievedChunk], min_score: float = 0.1) -> str:
        """Format retrieved chunks as a context string for the AI prompt."""
        relevant = [c for c in chunks if c.score >= min_score]
        if not relevant:
            return ""
        parts = []
        for i, chunk in enumerate(relevant, 1):
            parts.append(
                f"[Doc {i}] Source: {chunk.source} (relevance={chunk.score:.2f})\n"
                f"{chunk.text.strip()}"
            )
        return "\n\n---\n\n".join(parts)


# ── Global singleton ──────────────────────────────────────────────────────────
knowledge_base = KnowledgeBase()
