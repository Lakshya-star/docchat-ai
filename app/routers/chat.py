"""RAG Chat routes: ask questions about a document and view chat history."""

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.chat_message import ChatMessage
from app.models.credit_transaction import CreditTransaction
from app.models.document import Document
from app.models.user import User
from app.schemas.chat import (
    ChatAskRequest,
    ChatAskResponse,
    ChatHistoryResponse,
    SourceChunk,
)
from app.services import llm_service, rag_service
from app.utils.security import get_current_user

router = APIRouter(prefix="/chat", tags=["Chat"])


def _insufficient_credits_error() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_402_PAYMENT_REQUIRED,
        detail={
            "code": "INSUFFICIENT_CREDITS",
            "message": "You have 0 credits left. Please buy a credit pack to continue.",
            "credits": 0,
        },
    )


@router.post("/ask", response_model=ChatAskResponse)
def ask_question(
    payload: ChatAskRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Retrieve top 4 document chunks, answer via Gemini, and deduct 1 credit."""
    doc = (
        db.query(Document)
        .filter(
            Document.id == payload.document_id,
            Document.user_id == current_user.id,
        )
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    if current_user.credits <= 0:
        raise _insufficient_credits_error()

    sources_raw = rag_service.retrieve_relevant_chunks(
        document_id=doc.id,
        user_id=current_user.id,
        query=payload.question,
        top_k=4,
    )
    context_texts = [item["text"] for item in sources_raw]
    answer = llm_service.generate_answer(
        question=payload.question,
        context_chunks=context_texts,
    )

    # Conditional UPDATE prevents negative credits if two requests arrive together
    updated_rows = (
        db.query(User)
        .filter(User.id == current_user.id, User.credits > 0)
        .update({User.credits: User.credits - 1}, synchronize_session=False)
    )
    if updated_rows == 0:
        raise _insufficient_credits_error()

    credit_tx = CreditTransaction(
        user_id=current_user.id,
        change=-1,
        reason=f"Question on '{doc.filename}'",
    )
    chat_msg = ChatMessage(
        user_id=current_user.id,
        document_id=doc.id,
        question=payload.question.strip(),
        answer=answer,
    )
    db.add(credit_tx)
    db.add(chat_msg)
    db.commit()
    db.refresh(current_user)

    return ChatAskResponse(
        document_id=doc.id,
        question=payload.question.strip(),
        answer=answer,
        sources=[SourceChunk(**item) for item in sources_raw],
        credits_remaining=current_user.credits,
    )


@router.get("/history/{document_id}", response_model=ChatHistoryResponse)
def get_chat_history(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return past Q&A messages for one of the current user's documents."""
    doc = (
        db.query(Document)
        .filter(Document.id == document_id, Document.user_id == current_user.id)
        .first()
    )
    if not doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Document not found.",
        )

    messages = (
        db.query(ChatMessage)
        .filter(
            ChatMessage.document_id == document_id,
            ChatMessage.user_id == current_user.id,
        )
        .order_by(ChatMessage.created_at.asc(), ChatMessage.id.asc())
        .all()
    )
    return ChatHistoryResponse(document_id=document_id, messages=messages)
