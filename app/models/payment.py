"""
Payment model - one table for both cash and acquiring payments

Acquiring-only fields (bank_payment_id, bank_status, bank_paid_at) are nullable
and empty for cash payments. This keeps the schema simple without separate tables
"""

import enum
import uuid
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Numeric, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base

if TYPE_CHECKING:
    from app.models.order import Order


class PaymentType(enum.StrEnum):
    CASH = "cash"
    ACQUIRING = "acquiring"


class PaymentOperationStatus(enum.StrEnum):
    """
    Lifecycle of a single payment operation.

    PENDING   - created but not yet confirmed (acquiring only while bank processes).
    COMPLETED - funds received / successfully deposited.
    REFUNDED  - fully or partially returned to the payer.
    FAILED    - terminal failure (bank declined or error; no funds moved).
    """
    PENDING = "pending"
    COMPLETED = "completed"
    REFUNDED = "refunded"
    FAILED = "failed"


class Payment(Base):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("orders.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    payment_type: Mapped[PaymentType] = mapped_column(
        Enum(PaymentType, name="payment_type_enum", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
    )
    status: Mapped[PaymentOperationStatus] = mapped_column(
        Enum(PaymentOperationStatus, name="payment_operation_status_enum", values_callable=lambda e: [x.value for x in e]),
        nullable=False,
        default=PaymentOperationStatus.PENDING,
        server_default=PaymentOperationStatus.PENDING.value,
    )

    # Acquiring-only fields - null for cash payments
    bank_payment_id: Mapped[str | None] = mapped_column(
        String(255), nullable=True, unique=True, index=True
    )
    bank_status: Mapped[str | None] = mapped_column(String(64), nullable=True)
    bank_paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    order: Mapped["Order"] = relationship("Order", back_populates="payments")

    __table_args__ = (
        CheckConstraint("amount > 0", name="ck_payments_amount_positive"),
    )

    def __repr__(self) -> str:
        return (
            f"<Payment id={self.id} type={self.payment_type} "
            f"amount={self.amount} status={self.status}>"
        )
