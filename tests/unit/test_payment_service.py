"""
Unit tests for PaymentService.

All external dependencies (DB session, repositories, bank API) are mocked.
These tests verify business logic only - no I/O.
"""

import uuid
from decimal import Decimal

import pytest

from app.exceptions import (
    OrderAlreadyPaidError,
    OrderNotFoundError,
    PaymentAmountExceedsOrderError,
    PaymentNotFoundError,
    PaymentNotRefundableError,
    RefundAmountExceedsPaymentError,
)
from app.models.order import PaymentStatus
from app.models.payment import PaymentOperationStatus, PaymentType
from app.services.bank_api import AcquiringCheckResponse, AcquiringStartResponse
from tests.conftest import make_order, make_payment, make_service_with_mocks


# deposit - cash

@pytest.mark.asyncio
async def test_deposit_cash_creates_completed_payment():
    order = make_order(total_amount=Decimal("1000"))
    payment = make_payment(
        order_id=order.id,
        amount=Decimal("500"),
        payment_type=PaymentType.CASH,
        status=PaymentOperationStatus.COMPLETED,
    )
    service, order_repo, payment_repo, bank = make_service_with_mocks(
        order=order, payment=payment
    )

    result = await service.deposit(
        order_id=order.id, amount=Decimal("500"), payment_type=PaymentType.CASH
    )

    payment_repo.create.assert_awaited_once()
    call_kwargs = payment_repo.create.call_args.kwargs
    assert call_kwargs["payment_type"] == PaymentType.CASH
    assert call_kwargs["status"] == PaymentOperationStatus.COMPLETED
    assert call_kwargs["amount"] == Decimal("500")
    bank.acquiring_start.assert_not_awaited()


@pytest.mark.asyncio
async def test_deposit_raises_when_order_not_found():
    service, *_ = make_service_with_mocks(order=None)

    with pytest.raises(OrderNotFoundError):
        await service.deposit(
            order_id=uuid.uuid4(), amount=Decimal("100"), payment_type=PaymentType.CASH
        )


@pytest.mark.asyncio
async def test_deposit_raises_when_order_fully_paid():
    order = make_order(
        total_amount=Decimal("1000"), payment_status=PaymentStatus.PAID
    )
    service, *_ = make_service_with_mocks(order=order)

    with pytest.raises(OrderAlreadyPaidError):
        await service.deposit(
            order_id=order.id, amount=Decimal("100"), payment_type=PaymentType.CASH
        )


@pytest.mark.asyncio
async def test_deposit_raises_when_amount_exceeds_available():
    order = make_order(total_amount=Decimal("1000"))
    service, *_ = make_service_with_mocks(
        order=order, reserved_amount=Decimal("800")
    )

    with pytest.raises(PaymentAmountExceedsOrderError):
        await service.deposit(
            order_id=order.id, amount=Decimal("300"), payment_type=PaymentType.CASH
        )


@pytest.mark.asyncio
async def test_deposit_exactly_available_amount_succeeds():
    order = make_order(total_amount=Decimal("1000"))
    payment = make_payment(order_id=order.id, amount=Decimal("200"))
    service, _, payment_repo, _ = make_service_with_mocks(
        order=order, payment=payment, reserved_amount=Decimal("800")
    )

    await service.deposit(
        order_id=order.id, amount=Decimal("200"), payment_type=PaymentType.CASH
    )
    payment_repo.create.assert_awaited_once()


# deposit - acquiring

@pytest.mark.asyncio
async def test_deposit_acquiring_calls_bank_and_stores_bank_id():
    order = make_order(total_amount=Decimal("1000"))
    bank_id = "bank-xyz-123"
    payment = make_payment(
        order_id=order.id,
        amount=Decimal("500"),
        payment_type=PaymentType.ACQUIRING,
        status=PaymentOperationStatus.PENDING,
        bank_payment_id=bank_id,
    )
    service, _, payment_repo, bank = make_service_with_mocks(
        order=order,
        payment=payment,
        bank_start_response=AcquiringStartResponse(bank_payment_id=bank_id),
    )

    result = await service.deposit(
        order_id=order.id, amount=Decimal("500"), payment_type=PaymentType.ACQUIRING
    )

    bank.acquiring_start.assert_awaited_once_with(
        order_id=str(order.id), amount=Decimal("500")
    )
    call_kwargs = payment_repo.create.call_args.kwargs
    assert call_kwargs["payment_type"] == PaymentType.ACQUIRING
    assert call_kwargs["status"] == PaymentOperationStatus.PENDING
    assert call_kwargs["bank_payment_id"] == bank_id


# refund

@pytest.mark.asyncio
async def test_refund_full_marks_payment_as_refunded():
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        amount=Decimal("500"),
        status=PaymentOperationStatus.COMPLETED,
    )
    service, order_repo, payment_repo, _ = make_service_with_mocks(
        order=order, payment=payment
    )

    result = await service.refund(payment_id=payment.id, amount=None)

    assert result.status == PaymentOperationStatus.REFUNDED
    order_repo.recalculate_payment_status.assert_awaited()


@pytest.mark.asyncio
async def test_refund_partial_reduces_payment_amount():
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        amount=Decimal("500"),
        status=PaymentOperationStatus.COMPLETED,
    )
    service, order_repo, _, _ = make_service_with_mocks(order=order, payment=payment)

    result = await service.refund(payment_id=payment.id, amount=Decimal("200"))

    assert result.amount == Decimal("300")
    assert result.status == PaymentOperationStatus.COMPLETED  # not fully refunded


@pytest.mark.asyncio
async def test_refund_raises_when_payment_not_found():
    service, *_ = make_service_with_mocks(payment=None)

    with pytest.raises(PaymentNotFoundError):
        await service.refund(payment_id=uuid.uuid4())


@pytest.mark.asyncio
async def test_refund_raises_when_payment_not_completed():
    order = make_order()
    payment = make_payment(
        order_id=order.id, status=PaymentOperationStatus.PENDING
    )
    service, *_ = make_service_with_mocks(order=order, payment=payment)

    with pytest.raises(PaymentNotRefundableError):
        await service.refund(payment_id=payment.id)


@pytest.mark.asyncio
async def test_refund_raises_when_amount_exceeds_payment():
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        amount=Decimal("500"),
        status=PaymentOperationStatus.COMPLETED,
    )
    service, *_ = make_service_with_mocks(order=order, payment=payment)

    with pytest.raises(RefundAmountExceedsPaymentError):
        await service.refund(payment_id=payment.id, amount=Decimal("600"))


# sync_acquiring_payment

@pytest.mark.asyncio
async def test_sync_acquiring_completes_payment_when_bank_says_paid():
    from datetime import datetime, timezone
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        payment_type=PaymentType.ACQUIRING,
        status=PaymentOperationStatus.PENDING,
        bank_payment_id="bank-001",
    )
    paid_at = datetime.now(timezone.utc)
    service, _, _, bank = make_service_with_mocks(
        order=order,
        payment=payment,
        bank_check_response=AcquiringCheckResponse(
            bank_payment_id="bank-001",
            amount=payment.amount,
            status="paid",
            paid_at=paid_at,
        ),
    )

    result = await service.sync_acquiring_payment(payment.id)

    assert result.status == PaymentOperationStatus.COMPLETED
    assert result.bank_status == "paid"
    assert result.bank_paid_at == paid_at


@pytest.mark.asyncio
async def test_sync_acquiring_marks_failed_when_bank_says_failed():
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        payment_type=PaymentType.ACQUIRING,
        status=PaymentOperationStatus.PENDING,
        bank_payment_id="bank-002",
    )
    service, _, _, _ = make_service_with_mocks(
        order=order,
        payment=payment,
        bank_check_response=AcquiringCheckResponse(
            bank_payment_id="bank-002",
            amount=payment.amount,
            status="failed",
            paid_at=None,
        ),
    )

    result = await service.sync_acquiring_payment(payment.id)

    assert result.status == PaymentOperationStatus.FAILED


@pytest.mark.asyncio
async def test_sync_skips_cash_payment():
    order = make_order()
    payment = make_payment(
        order_id=order.id,
        payment_type=PaymentType.CASH,
        status=PaymentOperationStatus.COMPLETED,
    )
    service, _, _, bank = make_service_with_mocks(order=order, payment=payment)

    result = await service.sync_acquiring_payment(payment.id)

    bank.acquiring_check.assert_not_awaited()
    assert result.status == PaymentOperationStatus.COMPLETED
