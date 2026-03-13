"""
Payment endpoints.

POST /payments             - deposit (create a payment for an order).
POST /payments/{id}/refund - refund a payment (full or partial).
GET  /payments/{id}        - get payment details.
POST /payments/{id}/sync   - manually trigger bank status sync (acquiring only).
"""

import uuid
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.api.deps import get_payment_service
from app.exceptions import (
    BankApiError,
    OrderAlreadyPaidError,
    OrderNotFoundError,
    PaymentAmountExceedsOrderError,
    PaymentNotFoundError,
    PaymentNotRefundableError,
    RefundAmountExceedsPaymentError,
)
from app.schemas.payment import PaymentDepositRequest, PaymentRead, PaymentRefundRequest
from app.services.payment import PaymentService
from app.tasks.acquiring import sync_acquiring_payment

router = APIRouter(prefix="/payments", tags=["payments"])

ServiceDep = Annotated[PaymentService, Depends(get_payment_service)]


@router.post(
    "",
    response_model=PaymentRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать платёж",
    description=(
        "Создаёт новый платёж по заказу\n\n"
        "- **Наличные ('cash')** — платёж сразу переходит в статус 'completed', "
        "статус заказа пересчитывается немедленно\n"
        "- **Эквайринг ('acquiring')** — вызывается API банка, платёж создаётся "
        "в статусе 'pending'. Celery-задача проверит подтверждение через ~30 секунд\n\n"
        "Сумма всех активных платежей по заказу не может превышать сумму заказа"
    ),
)
async def deposit(body: PaymentDepositRequest, service: ServiceDep) -> PaymentRead:
    try:
        payment = await service.deposit(
            order_id=body.order_id,
            amount=body.amount,
            payment_type=body.payment_type,
        )
    except OrderNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except OrderAlreadyPaidError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except PaymentAmountExceedsOrderError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))
    except BankApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Bank API error: {exc}",
        )

    if payment.bank_payment_id:
        sync_acquiring_payment.apply_async(
            args=[str(payment.id)],
            countdown=30,
        )

    return PaymentRead.model_validate(payment)


@router.post(
    "/{payment_id}/refund",
    response_model=PaymentRead,
    status_code=status.HTTP_200_OK,
    summary="Вернуть платёж",
    description=(
        "Оформляет возврат по платежу\n\n"
        "- Если 'amount' не указан — возвращается полная сумма платежа, "
        "статус меняется на 'refunded'\n"
        "- Если 'amount' указан и меньше суммы платежа — частичный возврат: "
        "сумма платежа уменьшается, статус остаётся 'completed'\n\n"
        "Возврат возможен только для платежей в статусе 'completed'"
    ),
)
async def refund(
    payment_id: uuid.UUID,
    body: PaymentRefundRequest,
    service: ServiceDep,
) -> PaymentRead:
    try:
        payment = await service.refund(payment_id=payment_id, amount=body.amount)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except PaymentNotRefundableError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc))
    except RefundAmountExceedsPaymentError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc))

    return PaymentRead.model_validate(payment)


@router.get(
    "/{payment_id}",
    response_model=PaymentRead,
    summary="Получить платёж",
    description="Возвращает детали платежа по его идентификатору.",
)
async def get_payment(
    payment_id: uuid.UUID,
    service: ServiceDep,
) -> PaymentRead:
    payment = await service.get_payment(payment_id)
    if payment is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Payment not found")
    return PaymentRead.model_validate(payment)


@router.post(
    "/{payment_id}/sync",
    response_model=PaymentRead,
    status_code=status.HTTP_200_OK,
    summary="Синхронизировать статус с банком",
    description=(
        "Принудительно запрашивает актуальный статус эквайрингового платежа у банка "
        "и обновляет его в системе.\n\n"
        "Используется для ручной сверки оператором или при отладке. "
        "В штатном режиме синхронизация выполняется автоматически через Celery."
    ),
)
async def sync_payment(
    payment_id: uuid.UUID,
    service: ServiceDep,
) -> PaymentRead:
    try:
        payment = await service.sync_acquiring_payment(payment_id)
    except PaymentNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc))
    except BankApiError as exc:
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail=f"Bank API error: {exc}",
        )
    return PaymentRead.model_validate(payment)
