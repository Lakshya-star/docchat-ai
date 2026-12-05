"""Document management routes: upload PDF, list user documents, and delete document."""

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.document import Document
from app.models.user import User
from app.schemas.document import (
    DeleteDocumentResponse,
    DocumentListResponse,
    DocumentResponse,
)
from app.services import rag_service
from app.utils.file_validation import validate_and_read_pdf
from app.utils.security import get_current_user

router = APIRouter(prefix="/documents", tags=["Documents"])


@router.post(
    "/upload",
    response_model=DocumentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def upload_document(
    file: UploadFile = File(...),
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Upload a PDF (max 10 MB), extract & chunk text, and index vectors in ChromaDB."""
    filename, pdf_bytes = await validate_and_read_pdf(file)
    extracted_text = rag_service.extract_text_from_pdf(pdf_bytes)
    chunks = rag_service.split_text_into_chunks(extracted_text)

    doc = Document(
        user_id=current_user.id,
        filename=filename,
        chunk_count=len(chunks),
    )
    db.add(doc)
    db.flush()  # Assign doc.id before indexing chunks in ChromaDB

    try:
        rag_service.index_document_chunks(
            document_id=doc.id,
            user_id=current_user.id,
            chunks=chunks,
        )
    except Exception:
        # Roll back the SQL insert if embedding/Chroma indexing fails
        db.rollback()
        raise

    db.commit()
    db.refresh(doc)
    return doc


@router.get("", response_model=DocumentListResponse)
def list_documents(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all PDFs uploaded by the current user."""
    documents = (
        db.query(Document)
        .filter(Document.user_id == current_user.id)
        .order_by(Document.created_at.desc(), Document.id.desc())
        .all()
    )
    return DocumentListResponse(documents=documents)


@router.delete("/{document_id}", response_model=DeleteDocumentResponse)
def delete_document(
    document_id: int,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Delete a user's document from both ChromaDB and the SQL database."""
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

    rag_service.delete_document_vectors(
        document_id=doc.id, user_id=current_user.id
    )
    db.delete(doc)
    db.commit()

    return DeleteDocumentResponse(
        message="Document and its vector embeddings deleted successfully.",
        document_id=document_id,
    )
