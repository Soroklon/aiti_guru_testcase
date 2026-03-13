"""
Shared fixtures for the entire test suite.

Unit tests use AsyncMock repositories - no DB required.
Integration tests spin up a real PostgreSQL via testcontainers.
"""

import uuid
from datetime import datetime, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.models.order import Order, PaymentStatus
from app.models.payment import Payment, PaymentOperationStatus, PaymentType
from app.services.bank_api import AcquiringCheckResponse, AcquiringStartResponse
from app.services.payment import PaymentService


def make_order(
    *,
    total_amount: Decimal = Decimal("1000.00"),
    payment_status: PaymentStatus = PaymentStatus.UNPAID,
) -> Order:
    order = Order()
    order.id = uuid.uuid4()
    order.title = "Test order"
    order.total_amount = total_amount
    order.payment_status = payment_status
    order.created_at = datetime.now(timezone.utc)
    order.payments = []
    return order


def make_payment(
    *,
    order_id: uuid.UUID | None = None,
    amount: Decimal = Decimal("500.00"),
    payment_type: PaymentType = PaymentType.CASH,
    status: PaymentOperationStatus = PaymentOperationStatus.COMPLETED,
    bank_payment_id: str | None = None,
) -> Payment:
    p = Payment()
    p.id = uuid.uuid4()
    p.order_id = order_id or uuid.uuid4()
    p.amount = amount
    p.payment_type = payment_type
    p.status = status
    p.bank_payment_id = bank_payment_id
    p.bank_status = None
    p.bank_paid_at = None
    p.created_at = datetime.now(timezone.utc)
    p.updated_at = datetime.now(timezone.utc)
    return p


def make_service_with_mocks(
    order: Order | None = None,
    payment: Payment | None = None,
    reserved_amount: Decimal = Decimal("0"),
    bank_start_response: AcquiringStartResponse | None = None,
    bank_check_response: AcquiringCheckResponse | None = None,
):
    """
    Build a PaymentService with fully mocked dependencies.

    The SQLAlchemy session is replaced with an AsyncMock that supports
    'begin()' as an async context manager.
    """
    # session.begin() must return an async context manager, not a coroutine,
    # so begin itself is a plain MagicMock, not AsyncMock.
    begin_cm = MagicMock()
    begin_cm.__aenter__ = AsyncMock(return_value=None)
    begin_cm.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.begin = MagicMock(return_value=begin_cm)
    session.flush = AsyncMock()
    session.refresh = AsyncMock()
    session.add = MagicMock()

    order_repo = AsyncMock()
    order_repo.get.return_value = order
    order_repo.get_for_update.return_value = order
    order_repo.get_reserved_amount.return_value = reserved_amount
    order_repo.recalculate_payment_status = AsyncMock()
    order_repo.list_all.return_value = [order] if order else []
    order_repo.create.return_value = order

    payment_repo = AsyncMock()
    payment_repo.get.return_value = payment
    payment_repo.create.return_value = payment
    payment_repo.update_status.return_value = payment

    bank = AsyncMock()
    bank.__aenter__ = AsyncMock(return_value=bank)
    bank.__aexit__ = AsyncMock(return_value=False)
    if bank_start_response:
        bank.acquiring_start.return_value = bank_start_response
    if bank_check_response:
        bank.acquiring_check.return_value = bank_check_response

    service = PaymentService(
        session=session,
        bank_client=bank,
        order_repo=order_repo,
        payment_repo=payment_repo,
    )

    return service, order_repo, payment_repo, bank
