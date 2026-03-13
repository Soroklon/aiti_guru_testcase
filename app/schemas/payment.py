import uuid
from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field

from app.models.payment import PaymentOperationStatus, PaymentType


class PaymentDepositRequest(BaseModel):
    order_id: uuid.UUID
    amount: Decimal = Field(..., gt=0, decimal_places=2)
    payment_type: PaymentType


class PaymentRefundRequest(BaseModel):
    """
    Amount is optional: if omitted, the full payment is refunded.
    If provided, it must be positive and <= payment amount (validated in service).
    """
    amount: Decimal | None = Field(default=None, gt=0, decimal_places=2)


class PaymentRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    order_id: uuid.UUID
    amount: Decimal
    payment_type: PaymentType
    status: PaymentOperationStatus
    bank_payment_id: str | None
    bank_status: str | None
    bank_paid_at: datetime | None
    created_at: datetime
    updated_at: datetime


class ErrorResponse(BaseModel):
    detail: str
