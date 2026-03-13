"""
Celery tasks for syncing acquiring payments with the bank.

Three tasks:
1. sync_acquiring_payment - one-shot, runs ~30s after payment creation.
2. sync_pending_acquiring_payments - periodic, checks all PENDING payments.
3. reconcile_completed_acquiring_payments - periodic, checks COMPLETED payments
   for chargebacks or other unexpected bank-side changes.
"""

from __future__ import annotations

import asyncio
import logging
import uuid

from celery import shared_task
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.repositories.payment import PaymentRepository
from app.services.bank_api import BankApiClient
from app.services.payment import PaymentService

logger = logging.getLogger(__name__)


def _run_async(coro):
    """Run an async coroutine in a Celery (sync) worker."""
    return asyncio.run(coro)


@shared_task(
    bind=True,
    name="app.tasks.acquiring.sync_acquiring_payment",
    max_retries=5,
    default_retry_delay=30,
    autoretry_for=(Exception,),
    retry_backoff=True,
)
def sync_acquiring_payment(self, payment_id: str) -> dict:
    """
    One-shot task: sync a single acquiring payment with the bank.
    Scheduled by PaymentService.deposit() right after payment creation.
    """
    async def _run() -> dict:
        async with AsyncSessionLocal() as session:
            async with BankApiClient() as bank:
                service = PaymentService(session=session, bank_client=bank)
                payment = await service.sync_acquiring_payment(uuid.UUID(payment_id))
                return {"payment_id": str(payment.id), "status": payment.status.value}

    try:
        result = _run_async(_run())
        logger.info("sync_acquiring_payment done: %s", result)
        return result
    except Exception as exc:
        logger.exception("sync_acquiring_payment failed for %s: %s", payment_id, exc)
        raise


@shared_task(
    name="app.tasks.acquiring.sync_pending_acquiring_payments",
    ignore_result=True,
)
def sync_pending_acquiring_payments() -> None:
    """
    Periodic beat task: sync all PENDING acquiring payments.
    """
    async def _run() -> None:
        async with AsyncSessionLocal() as session:
            repo = PaymentRepository(session)
            pending = await repo.list_pending_acquiring()
            if not pending:
                return

            logger.info("Syncing %d pending acquiring payment(s)", len(pending))
            async with BankApiClient() as bank:
                service = PaymentService(session=session, bank_client=bank)
                for payment in pending:
                    try:
                        await service.sync_acquiring_payment(payment.id)
                    except Exception:
                        logger.exception(
                            "Failed to sync pending payment %s", payment.id
                        )

    _run_async(_run())


@shared_task(
    name="app.tasks.acquiring.reconcile_completed_acquiring_payments",
    ignore_result=True,
)
def reconcile_completed_acquiring_payments() -> None:
    """
    Periodic beat task: check COMPLETED acquiring payments for bank-side changes.

    Detects chargebacks or reversals and updates payment and order status.
    Alerting the operator is outside scope.
    """
    async def _run() -> None:
        async with AsyncSessionLocal() as session:
            repo = PaymentRepository(session)
            completed = await repo.list_completed_acquiring()
            if not completed:
                return

            logger.info(
                "Reconciling %d completed acquiring payment(s)", len(completed)
            )
            async with BankApiClient() as bank:
                service = PaymentService(session=session, bank_client=bank)
                for payment in completed:
                    try:
                        await service.sync_acquiring_payment(payment.id)
                    except Exception:
                        logger.exception(
                            "Failed to reconcile completed payment %s", payment.id
                        )

    _run_async(_run())
