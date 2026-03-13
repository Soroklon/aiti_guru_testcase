"""
Data access layer for Order.

Uses SELECT FOR UPDATE to prevent race conditions when creating or refunding payments.
"""
import uuid
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.order import Order, PaymentStatus
from app.models.payment import Payment, PaymentOperationStatus


class OrderRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, order_id: uuid.UUID) -> Order | None:
        result = await self._session.execute(
            select(Order).where(Order.id == order_id)
        )
        return result.scalar_one_or_none()

    async def get_for_update(self, order_id: uuid.UUID) -> Order | None:
        """Acquire a row-level lock on the order for the duration of the transaction."""
        result = await self._session.execute(
            select(Order).where(Order.id == order_id).with_for_update()
        )
        return result.scalar_one_or_none()

    async def list_all(self) -> list[Order]:
        result = await self._session.execute(select(Order))
        return list(result.scalars().all())

    async def create(self, title: str, total_amount: Decimal) -> Order:
        order = Order(title=title, total_amount=total_amount)
        self._session.add(order)
        await self._session.flush()
        await self._session.refresh(order)
        return order

    async def recalculate_payment_status(self, order: Order) -> None:
        """
        Update order.payment_status based on its current payments.

        Only COMPLETED payments count toward the paid total.
        PENDING and REFUNDED payments do not count as paid.
        """
        result = await self._session.execute(
            select(func.sum(Payment.amount)).where(
                Payment.order_id == order.id,
                Payment.status == PaymentOperationStatus.COMPLETED,
            )
        )
        paid_amount: Decimal = result.scalar_one() or Decimal("0")

        if paid_amount <= 0:
            order.payment_status = PaymentStatus.UNPAID
        elif paid_amount < order.total_amount:
            order.payment_status = PaymentStatus.PARTIALLY_PAID
        else:
            order.payment_status = PaymentStatus.PAID

        await self._session.flush()

    async def get_reserved_amount(self, order_id: uuid.UUID) -> Decimal:
        """
        Return the total of COMPLETED + PENDING payments for this order.

        Used to check that a new deposit won't exceed the order total.
        """
        result = await self._session.execute(
            select(func.sum(Payment.amount)).where(
                Payment.order_id == order_id,
                Payment.status.in_([
                    PaymentOperationStatus.COMPLETED,
                    PaymentOperationStatus.PENDING,
                ]),
            )
        )
        return result.scalar_one() or Decimal("0")
