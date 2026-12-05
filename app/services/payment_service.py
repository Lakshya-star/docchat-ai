"""Razorpay payment order creation, signature verification, and idempotent credit granting."""

import hashlib
import hmac

import razorpay
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.config import CREDIT_PACKS, settings
from app.models.credit_transaction import CreditTransaction
from app.models.payment import Payment
from app.models.user import User


def get_razorpay_client() -> razorpay.Client:
    """Create a Razorpay API client using TEST mode keys from .env."""
    if not settings.RAZORPAY_KEY_ID or not settings.RAZORPAY_KEY_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay TEST keys are not configured in .env.",
        )
    return razorpay.Client(
        auth=(settings.RAZORPAY_KEY_ID, settings.RAZORPAY_KEY_SECRET)
    )


def create_razorpay_order(user_id: int, pack_id: str) -> tuple[dict, dict]:
    """Create a Razorpay order on Razorpay's servers and return (pack, order)."""
    pack = CREDIT_PACKS.get(pack_id)
    if not pack:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid pack_id '{pack_id}'. Choose one of: {', '.join(CREDIT_PACKS.keys())}",
        )

    client = get_razorpay_client()
    try:
        order = client.order.create(
            {
                "amount": pack["amount_paise"],
                "currency": "INR",
                "receipt": f"docchat_u{user_id}_{pack_id}",
                "notes": {
                    "user_id": str(user_id),
                    "pack_id": pack_id,
                    "credits": str(pack["credits"]),
                },
            }
        )
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Failed to create Razorpay order: {exc}",
        )
    return pack, order


def verify_checkout_signature(
    razorpay_order_id: str,
    razorpay_payment_id: str,
    razorpay_signature: str,
) -> bool:
    """Verify Razorpay Checkout signature using HMAC-SHA256."""
    if not settings.RAZORPAY_KEY_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay secret is not configured.",
        )

    message = f"{razorpay_order_id}|{razorpay_payment_id}".encode("utf-8")
    expected_signature = hmac.new(
        settings.RAZORPAY_KEY_SECRET.encode("utf-8"),
        message,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_signature, razorpay_signature)


def verify_webhook_signature(raw_body: bytes, signature_header: str) -> bool:
    """Verify Razorpay webhook X-Razorpay-Signature header against raw request body."""
    if not settings.RAZORPAY_WEBHOOK_SECRET:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Razorpay webhook secret is not configured.",
        )

    expected_signature = hmac.new(
        settings.RAZORPAY_WEBHOOK_SECRET.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(expected_signature, signature_header)


def grant_credits_for_payment(
    db: Session,
    payment: Payment,
    razorpay_payment_id: str,
) -> tuple[bool, int]:
    """
    Idempotently mark a payment as 'paid' and add credits to the user.

    Returns (newly_processed: bool, updated_credits_balance: int).
    Using a conditional UPDATE (WHERE status != 'paid') prevents double credits
    even if /verify and /webhook run at the same time.
    """
    if payment.status == "paid":
        user = db.query(User).filter(User.id == payment.user_id).first()
        return False, (user.credits if user else 0)

    updated_rows = (
        db.query(Payment)
        .filter(Payment.id == payment.id, Payment.status != "paid")
        .update(
            {
                "status": "paid",
                "razorpay_payment_id": razorpay_payment_id,
            },
            synchronize_session=False,
        )
    )

    if updated_rows == 0:
        # Another request beat us to it; do not add credits again.
        db.expire_all()
        user = db.query(User).filter(User.id == payment.user_id).first()
        return False, (user.credits if user else 0)

    user = db.query(User).filter(User.id == payment.user_id).first()
    if not user:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User associated with this payment no longer exists.",
        )

    user.credits += payment.credits
    transaction = CreditTransaction(
        user_id=user.id,
        change=payment.credits,
        reason=f"Purchased {payment.credits} credits (Order {payment.razorpay_order_id})",
    )
    db.add(transaction)
    db.commit()
    db.refresh(user)
    return True, user.credits
