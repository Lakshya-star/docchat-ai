"""Pydantic schemas for RAG chat requests, responses, and history."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class ChatAskRequest(BaseModel):
    document_id: int = Field(..., gt=0)
    question: str = Field(..., min_length=2, max_length=2000)


class SourceChunk(BaseModel):
    chunk_index: int
    text: str


class ChatAskResponse(BaseModel):
    document_id: int
    question: str
    answer: str
    sources: list[SourceChunk]
    credits_remaining: int


class ChatMessageResponse(BaseModel):
    id: int
    document_id: int
    question: str
    answer: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ChatHistoryResponse(BaseModel):
    document_id: int
    messages: list[ChatMessageResponse]
