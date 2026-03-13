"""
All payment business logic lives here.

Key decisions:
1. No HTTP knowledge - can be called from FastAPI, Celery, or tests.
2. Orders are locked with SELECT FOR UPDATE to prevent concurrent overpayment.
3. Reserved amount = COMPLETED + PENDING, so a pending payment already blocks capacity.
4. BankApiClient is injected, making it easy to swap in a stub for tests.
"""

from __future__ import annotations

import logging
import uuid
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession

from app.exceptions import (
    OrderAlreadyPaidError,
    OrderNotFoundError,
    PaymentAmountExceedsOrderError,
    PaymentNotFoundError,
    PaymentNotRefundableError,
    RefundAmountExceedsPaymentError,
)
from app.models.order import PaymentStatus
from app.models.payment import Payment, PaymentOperationStatus, PaymentType
from app.repositories.order import OrderRepository
from app.repositories.payment import PaymentRepository
from app.services.bank_api import BANK_STATUS_PAID, BankApiClient

logger = logging.getLogger(__name__)


class PaymentService:
    def __init__(
        self,
        session: AsyncSession,
        bank_client: BankApiClient,
        order_repo: OrderRepository | None = None,
        payment_repo: PaymentRepository | None = None,
    ) -> None:
        self._session = session
        self._orders = order_repo or OrderRepository(session)
        self._payments = payment_repo or PaymentRepository(session)
        self._bank = bank_client

    async def get_payment(self, payment_id: uuid.UUID) -> Payment | None:
        return await self._payments.get(payment_id)

    async def deposit(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
    ) -> Payment:
        """
        Create a new payment for an order.

        CASH: payment is immediately COMPLETED.
        ACQUIRING: bank is called, payment starts as PENDING until Celery confirms it.
        The order row is locked for the transaction to prevent overpayment.
        """
        async with self._session.begin():
            order = await self._orders.get_for_update(order_id)
            if order is None:
                raise OrderNotFoundError(order_id)

            if order.payment_status == PaymentStatus.PAID:
                raise OrderAlreadyPaidError(order_id)

            reserved = await self._orders.get_reserved_amount(order_id)
            available = order.total_amount - reserved
            if amount > available:
                raise PaymentAmountExceedsOrderError(
                    requested=amount, available=available
                )

            if payment_type == PaymentType.CASH:
                payment = await self._create_cash_payment(order_id, amount)
            else:
                payment = await self._create_acquiring_payment(order_id, amount)

            await self._orders.recalculate_payment_status(order)

        return payment

    async def refund(
        self,
        payment_id: uuid.UUID,
        amount: Decimal | None = None,
    ) -> Payment:
        """
        Refund a payment, fully or partially.

        If 'amount' is None, the full amount is refunded.
        Only COMPLETED payments can be refunded.
        Partial refund reduces the payment amount; the reconciliation task
        will detect any discrepancy on the bank side.
        """
        async with self._session.begin():
            payment = await self._payments.get(payment_id)
            if payment is None:
                raise PaymentNotFoundError(payment_id)

            if payment.status != PaymentOperationStatus.COMPLETED:
                raise PaymentNotRefundableError(payment_id, payment.status)

            refund_amount = amount if amount is not None else payment.amount
            if refund_amount > payment.amount:
                raise RefundAmountExceedsPaymentError(refund_amount, payment.amount)

            order = await self._orders.get_for_update(payment.order_id)
            if order is None:
                raise RuntimeError(f"Data integrity error: order {payment.order_id} not found")

            if refund_amount == payment.amount:
                payment.status = PaymentOperationStatus.REFUNDED
            else:
                payment.amount = payment.amount - refund_amount

            await self._session.flush()
            await self._session.refresh(payment)
            await self._orders.recalculate_payment_status(order)

        return payment

    async def sync_acquiring_payment(self, payment_id: uuid.UUID) -> Payment:
        """
        Check the bank status for one acquiring payment and update it locally.

        Called by Celery tasks and by the manual sync API endpoint.
        """
        async with self._session.begin():
            payment = await self._payments.get(payment_id)
            if payment is None:
                raise PaymentNotFoundError(payment_id)

            if payment.payment_type != PaymentType.ACQUIRING:
                return payment  # nothing to sync for cash

            if payment.bank_payment_id is None:
                logger.warning(
                    "Acquiring payment %s has no bank_payment_id, skipping sync",
                    payment_id,
                )
                return payment

            bank_resp = await self._bank.acquiring_check(payment.bank_payment_id)

            payment.bank_status = bank_resp.status
            payment.bank_paid_at = bank_resp.paid_at

            new_status = _map_bank_status(bank_resp.status, payment.status)
            if new_status != payment.status:
                logger.info(
                    "Payment %s status transition: %s → %s (bank_status=%s)",
                    payment_id,
                    payment.status,
                    new_status,
                    bank_resp.status,
                )
                payment.status = new_status

            await self._session.flush()
            await self._session.refresh(payment)

            order = await self._orders.get_for_update(payment.order_id)
            if order is None:
                raise RuntimeError(f"Data integrity error: order {payment.order_id} not found")
            await self._orders.recalculate_payment_status(order)

        return payment

    async def _create_cash_payment(
        self, order_id: uuid.UUID, amount: Decimal
    ) -> Payment:
        return await self._payments.create(
            order_id=order_id,
            amount=amount,
            payment_type=PaymentType.CASH,
            status=PaymentOperationStatus.COMPLETED,
        )

    async def _create_acquiring_payment(
        self, order_id: uuid.UUID, amount: Decimal
    ) -> Payment:
        bank_resp = await self._bank.acquiring_start(
            order_id=str(order_id), amount=amount
        )
        return await self._payments.create(
            order_id=order_id,
            amount=amount,
            payment_type=PaymentType.ACQUIRING,
            status=PaymentOperationStatus.PENDING,
            bank_payment_id=bank_resp.bank_payment_id,
        )


def _map_bank_status(
    bank_status: str, current_status: PaymentOperationStatus
) -> PaymentOperationStatus:
    """
    Convert a bank status string to our PaymentOperationStatus.

    Unknown statuses are left unchanged - the next sync will re-evaluate.
    """
    mapping: dict[str, PaymentOperationStatus] = {
        BANK_STATUS_PAID: PaymentOperationStatus.COMPLETED,
        "pending": PaymentOperationStatus.PENDING,
        "failed": PaymentOperationStatus.FAILED,
        "refunded": PaymentOperationStatus.REFUNDED,
    }
    return mapping.get(bank_status, current_status)
