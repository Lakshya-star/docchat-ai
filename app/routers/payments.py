"""Razorpay payment routes: packs, create-order, verify, webhook, and history."""

import json

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from sqlalchemy.orm import Session

from app.config import CREDIT_PACKS, settings
from app.database import get_db
from app.models.credit_transaction import CreditTransaction
from app.models.payment import Payment
from app.models.user import User
from app.schemas.payment import (
    CreateOrderRequest,
    CreateOrderResponse,
    CreditHistoryResponse,
    CreditPackResponse,
    PacksListResponse,
    PaymentHistoryResponse,
    VerifyPaymentRequest,
    VerifyPaymentResponse,
)
from app.services import payment_service
from app.utils.security import get_current_user

router = APIRouter(prefix="/payments", tags=["Payments"])


@router.get("/packs", response_model=PacksListResponse)
def list_credit_packs():
    """Return available credit packs and the public Razorpay TEST key ID."""
    packs = [
        CreditPackResponse(
            id=pack_id,
            name=pack["name"],
            credits=pack["credits"],
            amount_inr=pack["amount_inr"],
            amount_paise=pack["amount_paise"],
        )
        for pack_id, pack in CREDIT_PACKS.items()
    ]
    return PacksListResponse(razorpay_key_id=settings.RAZORPAY_KEY_ID, packs=packs)


@router.post("/create-order", response_model=CreateOrderResponse)
def create_order(
    payload: CreateOrderRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Create a Razorpay order for the chosen pack and save it with status 'created'."""
    pack, order = payment_service.create_razorpay_order(
        user_id=current_user.id, pack_id=payload.pack_id
    )

    payment = Payment(
        user_id=current_user.id,
        razorpay_order_id=order["id"],
        amount=pack["amount_paise"],
        credits=pack["credits"],
        status="created",
    )
    db.add(payment)
    db.commit()

    return CreateOrderResponse(
        order_id=order["id"],
        amount=order["amount"],
        currency=order.get("currency", "INR"),
        credits=pack["credits"],
        pack_name=pack["name"],
        key_id=settings.RAZORPAY_KEY_ID,
    )


@router.post("/verify", response_model=VerifyPaymentResponse)
def verify_payment(
    payload: VerifyPaymentRequest,
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Verify Razorpay Checkout signature and idempotently grant credits."""
    payment = (
        db.query(Payment)
        .filter(
            Payment.razorpay_order_id == payload.razorpay_order_id,
            Payment.user_id == current_user.id,
        )
        .first()
    )
    if not payment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Payment order not found for your account.",
        )

    is_valid = payment_service.verify_checkout_signature(
        razorpay_order_id=payload.razorpay_order_id,
        razorpay_payment_id=payload.razorpay_payment_id,
        razorpay_signature=payload.razorpay_signature,
    )
    if not is_valid:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay payment signature.",
        )

    newly_processed, credits_remaining = payment_service.grant_credits_for_payment(
        db=db,
        payment=payment,
        razorpay_payment_id=payload.razorpay_payment_id,
    )

    if not newly_processed:
        return VerifyPaymentResponse(
            status="paid",
            message="Payment was already verified. Credits were not added twice.",
            credits_added=0,
            credits_remaining=credits_remaining,
            already_processed=True,
        )

    return VerifyPaymentResponse(
        status="paid",
        message=f"Payment verified! {payment.credits} credits added to your account.",
        credits_added=payment.credits,
        credits_remaining=credits_remaining,
        already_processed=False,
    )


@router.post("/webhook")
async def razorpay_webhook(
    request: Request,
    x_razorpay_signature: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    """Handle Razorpay webhook events (payment.captured, payment.failed) with signature verification."""
    if not x_razorpay_signature:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing X-Razorpay-Signature header.",
        )

    raw_body = await request.body()
    if not payment_service.verify_webhook_signature(raw_body, x_razorpay_signature):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid Razorpay webhook signature.",
        )

    try:
        event_data = json.loads(raw_body.decode("utf-8"))
    except json.JSONDecodeError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid JSON webhook payload.",
        )

    event_type = event_data.get("event")
    payment_entity = (
        event_data.get("payload", {}).get("payment", {}).get("entity", {})
    )
    order_id = payment_entity.get("order_id")
    razorpay_payment_id = payment_entity.get("id")

    if not order_id:
        return {"status": "ignored", "reason": "No order_id in payload"}

    payment = (
        db.query(Payment).filter(Payment.razorpay_order_id == order_id).first()
    )
    if not payment:
        return {"status": "ignored", "reason": "Order not found"}

    if event_type == "payment.captured" and razorpay_payment_id:
        newly_processed, _ = payment_service.grant_credits_for_payment(
            db=db,
            payment=payment,
            razorpay_payment_id=razorpay_payment_id,
        )
        return {
            "status": "processed" if newly_processed else "already_paid",
            "order_id": order_id,
        }

    if event_type == "payment.failed":
        # Only mark failed if not already paid
        if payment.status == "created":
            payment.status = "failed"
            if razorpay_payment_id:
                payment.razorpay_payment_id = razorpay_payment_id
            db.commit()
        return {"status": "recorded_failure", "order_id": order_id}

    return {"status": "ignored", "event": event_type}


@router.get("/history", response_model=PaymentHistoryResponse)
def get_payment_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """List all Razorpay payment records for the current user."""
    payments = (
        db.query(Payment)
        .filter(Payment.user_id == current_user.id)
        .order_by(Payment.created_at.desc(), Payment.id.desc())
        .all()
    )
    return PaymentHistoryResponse(payments=payments)


@router.get("/credits-history", response_model=CreditHistoryResponse)
def get_credits_history(
    db: Session = Depends(get_db),
    current_user: User = Depends(get_current_user),
):
    """Return the user's current credit balance and full credit transaction log."""
    transactions = (
        db.query(CreditTransaction)
        .filter(CreditTransaction.user_id == current_user.id)
        .order_by(CreditTransaction.created_at.desc(), CreditTransaction.id.desc())
        .all()
    )
    return CreditHistoryResponse(
        credits_balance=current_user.credits,
        transactions=transactions,
    )
