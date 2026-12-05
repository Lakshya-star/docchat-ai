"""Pydantic schemas for Razorpay credit packs, orders, verification, and credit history."""

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class CreditPackResponse(BaseModel):
    id: str
    name: str
    credits: int
    amount_inr: int
    amount_paise: int


class PacksListResponse(BaseModel):
    razorpay_key_id: str
    packs: list[CreditPackResponse]


class CreateOrderRequest(BaseModel):
    pack_id: str = Field(..., min_length=1, max_length=50)


class CreateOrderResponse(BaseModel):
    order_id: str
    amount: int
    currency: str
    credits: int
    pack_name: str
    key_id: str


class VerifyPaymentRequest(BaseModel):
    razorpay_order_id: str = Field(..., min_length=1, max_length=100)
    razorpay_payment_id: str = Field(..., min_length=1, max_length=100)
    razorpay_signature: str = Field(..., min_length=1, max_length=255)


class VerifyPaymentResponse(BaseModel):
    status: str
    message: str
    credits_added: int
    credits_remaining: int
    already_processed: bool = False


class PaymentHistoryItem(BaseModel):
    id: int
    razorpay_order_id: str
    razorpay_payment_id: str | None
    amount: int
    credits: int
    status: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentHistoryResponse(BaseModel):
    payments: list[PaymentHistoryItem]


class CreditTransactionItem(BaseModel):
    id: int
    change: int
    reason: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CreditHistoryResponse(BaseModel):
    credits_balance: int
    transactions: list[CreditTransactionItem]
