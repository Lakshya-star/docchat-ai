"""
LLM & Embedding provider wrapper (Google Gemini).

All LLM-specific SDK code lives in this single file so you can swap Gemini
for OpenAI or another provider later without touching routers or RAG logic.
"""

from fastapi import HTTPException, status
from google import genai
from google.genai import types

from app.config import settings

SYSTEM_PROMPT = (
    "You are DocChat AI, a helpful document assistant. "
    "Answer the user's question ONLY using the provided document excerpts below. "
    "Do not use outside knowledge or guess facts not present in the excerpts. "
    "If the answer cannot be found in the provided excerpts, reply clearly: "
    "'I could not find the answer to that question in the selected document.'"
)


def _get_client() -> genai.Client:
    """Create a Gemini client using the API key from .env."""
    if not settings.GEMINI_API_KEY or settings.GEMINI_API_KEY.startswith("your-"):
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GEMINI_API_KEY is not configured in .env.",
        )
    return genai.Client(api_key=settings.GEMINI_API_KEY)


def embed_texts(texts: list[str]) -> list[list[float]]:
    """Generate vector embeddings for a list of document text chunks."""
    if not texts:
        return []

    client = _get_client()
    all_vectors: list[list[float]] = []
    batch_size = 50  # Keep batches small for Gemini free-tier request limits

    try:
        for i in range(0, len(texts), batch_size):
            batch = texts[i : i + batch_size]
            response = client.models.embed_content(
                model=settings.GEMINI_EMBEDDING_MODEL,
                contents=batch,
            )
            all_vectors.extend([emb.values for emb in response.embeddings])
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gemini embedding API error: {exc}",
        )

    return all_vectors


def embed_query(text: str) -> list[float]:
    """Generate a vector embedding for a single user question."""
    vectors = embed_texts([text])
    return vectors[0]


def generate_answer(question: str, context_chunks: list[str]) -> str:
    """Generate a grounded answer from the retrieved document chunks."""
    if not context_chunks:
        return "I could not find any relevant content in the selected document."

    client = _get_client()
    formatted_context = "\n\n---\n\n".join(
        f"[Excerpt {idx + 1}]\n{chunk}" for idx, chunk in enumerate(context_chunks)
    )
    prompt = (
        f"Document Excerpts:\n{formatted_context}\n\n"
        f"User Question: {question}\n\n"
        "Answer:"
    )

    try:
        response = client.models.generate_content(
            model=settings.GEMINI_CHAT_MODEL,
            contents=prompt,
            config=types.GenerateContentConfig(
                system_instruction=SYSTEM_PROMPT,
                temperature=0.2,
            ),
        )
        answer_text = (response.text or "").strip()
        if not answer_text:
            return "I could not generate an answer from the document excerpts."
        return answer_text
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Gemini chat API error: {exc}",
        )
