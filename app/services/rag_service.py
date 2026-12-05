"""RAG pipeline: PDF text extraction, word chunking, and ChromaDB vector storage."""

import io
import os

import chromadb
from fastapi import HTTPException, status
from pypdf import PdfReader

from app.config import settings
from app.services import llm_service

COLLECTION_NAME = "docchat_chunks"


def get_chroma_collection():
    """Return the persistent ChromaDB collection for storing document chunk vectors."""
    os.makedirs(settings.CHROMA_PERSIST_DIR, exist_ok=True)
    client = chromadb.PersistentClient(path=settings.CHROMA_PERSIST_DIR)
    return client.get_or_create_collection(name=COLLECTION_NAME)


def extract_text_from_pdf(pdf_bytes: bytes) -> str:
    """Extract readable text from all pages of a PDF file."""
    try:
        reader = PdfReader(io.BytesIO(pdf_bytes))
    except Exception:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Could not parse the PDF file. It may be corrupted or encrypted.",
        )

    pages_text: list[str] = []
    for page in reader.pages:
        page_text = (page.extract_text() or "").strip()
        if page_text:
            pages_text.append(page_text)

    full_text = "\n\n".join(pages_text).strip()
    if not full_text:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="No readable text found in this PDF. Scanned image-only PDFs are not supported.",
        )
    return full_text


def split_text_into_chunks(
    text: str,
    chunk_size_words: int | None = None,
    overlap_words: int | None = None,
) -> list[str]:
    """Split text into overlapping chunks of roughly `chunk_size_words` words."""
    chunk_size = chunk_size_words or settings.CHUNK_SIZE_WORDS
    overlap = overlap_words if overlap_words is not None else settings.CHUNK_OVERLAP_WORDS

    words = text.split()
    if not words:
        return []

    if len(words) <= chunk_size:
        return [" ".join(words)]

    step = max(1, chunk_size - overlap)
    chunks: list[str] = []
    for start in range(0, len(words), step):
        chunk_words = words[start : start + chunk_size]
        chunks.append(" ".join(chunk_words))
        if start + chunk_size >= len(words):
            break

    return chunks


def index_document_chunks(document_id: int, user_id: int, chunks: list[str]) -> int:
    """Embed chunks with Gemini and store them in ChromaDB with user & document metadata."""
    if not chunks:
        return 0

    embeddings = llm_service.embed_texts(chunks)
    collection = get_chroma_collection()

    ids = [f"doc_{document_id}_chunk_{idx}" for idx in range(len(chunks))]
    metadatas = [
        {
            "document_id": document_id,
            "user_id": user_id,
            "chunk_index": idx,
        }
        for idx in range(len(chunks))
    ]

    collection.add(
        ids=ids,
        documents=chunks,
        embeddings=embeddings,
        metadatas=metadatas,
    )
    return len(chunks)


def retrieve_relevant_chunks(
    document_id: int,
    user_id: int,
    query: str,
    top_k: int = 4,
) -> list[dict]:
    """Search ChromaDB for the top_k most relevant chunks belonging to this user's document."""
    query_embedding = llm_service.embed_query(query)
    collection = get_chroma_collection()

    results = collection.query(
        query_embeddings=[query_embedding],
        n_results=top_k,
        where={"$and": [{"document_id": document_id}, {"user_id": user_id}]},
    )

    documents = results.get("documents", [[]])[0]
    metadatas = results.get("metadatas", [[]])[0]

    sources: list[dict] = []
    for doc_text, meta in zip(documents, metadatas):
        sources.append(
            {
                "chunk_index": meta.get("chunk_index", 0),
                "text": doc_text,
            }
        )
    return sources


def delete_document_vectors(document_id: int, user_id: int) -> None:
    """Remove all vector chunks for a document from ChromaDB."""
    collection = get_chroma_collection()
    collection.delete(
        where={"$and": [{"document_id": document_id}, {"user_id": user_id}]}
    )
