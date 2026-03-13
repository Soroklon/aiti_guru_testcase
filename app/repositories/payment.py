import uuid
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.payment import Payment, PaymentOperationStatus, PaymentType


class PaymentRepository:
    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def get(self, payment_id: uuid.UUID) -> Payment | None:
        result = await self._session.execute(
            select(Payment).where(Payment.id == payment_id)
        )
        return result.scalar_one_or_none()

    async def get_by_bank_id(self, bank_payment_id: str) -> Payment | None:
        result = await self._session.execute(
            select(Payment).where(Payment.bank_payment_id == bank_payment_id)
        )
        return result.scalar_one_or_none()

    async def list_by_order(self, order_id: uuid.UUID) -> list[Payment]:
        result = await self._session.execute(
            select(Payment).where(Payment.order_id == order_id)
        )
        return list(result.scalars().all())

    async def list_pending_acquiring(self) -> list[Payment]:
        """Return all acquiring payments in PENDING state - used by Celery sync task."""
        result = await self._session.execute(
            select(Payment).where(
                Payment.payment_type == PaymentType.ACQUIRING,
                Payment.status == PaymentOperationStatus.PENDING,
            )
        )
        return list(result.scalars().all())

    async def list_completed_acquiring(self) -> list[Payment]:
        """Return COMPLETED acquiring payments - used by the reconciliation task to detect chargebacks."""
        result = await self._session.execute(
            select(Payment).where(
                Payment.payment_type == PaymentType.ACQUIRING,
                Payment.status == PaymentOperationStatus.COMPLETED,
            )
        )
        return list(result.scalars().all())

    async def create(
        self,
        order_id: uuid.UUID,
        amount: Decimal,
        payment_type: PaymentType,
        status: PaymentOperationStatus = PaymentOperationStatus.PENDING,
        bank_payment_id: str | None = None,
    ) -> Payment:
        payment = Payment(
            order_id=order_id,
            amount=amount,
            payment_type=payment_type,
            status=status,
            bank_payment_id=bank_payment_id,
        )
        self._session.add(payment)
        await self._session.flush()
        await self._session.refresh(payment)
        return payment

    async def update_status(
        self,
        payment: Payment,
        status: PaymentOperationStatus,
    ) -> Payment:
        payment.status = status
        await self._session.flush()
        return payment
