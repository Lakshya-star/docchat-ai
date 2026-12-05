"""Payment table model for Razorpay orders and payment verification."""

from sqlalchemy import Column, DateTime, ForeignKey, Integer, String
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.database import Base


class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(
        Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True
    )
    # Razorpay creates an order_id before checkout; payment_id arrives after payment
    razorpay_order_id = Column(String(100), unique=True, nullable=False, index=True)
    razorpay_payment_id = Column(String(100), unique=True, nullable=True, index=True)
    # Stored in paise (e.g., 4900 = Rs 49) to avoid decimal rounding errors
    amount = Column(Integer, nullable=False)
    credits = Column(Integer, nullable=False)
    # Expected values: "created", "paid", "failed"
    status = Column(String(30), nullable=False, default="created", index=True)
    created_at = Column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    user = relationship("User", back_populates="payments")
