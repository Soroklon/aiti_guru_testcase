"""
Order endpoints.

POST /orders            - create an order (for testing / seeding only).
GET  /orders            - list all orders.
GET  /orders/{order_id} - get a single order with its payments.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db
from app.repositories.order import OrderRepository
from app.repositories.payment import PaymentRepository
from app.schemas.order import OrderCreate, OrderRead
from app.schemas.payment import PaymentRead

router = APIRouter(prefix="/orders", tags=["orders"])

DbDep = Annotated[AsyncSession, Depends(get_db)]


@router.post(
    "",
    response_model=OrderRead,
    status_code=status.HTTP_201_CREATED,
    summary="Создать заказ",
    description="Создаёт новый заказ с указанной суммой, статус оплаты - 'unpaid'",
)
async def create_order(body: OrderCreate, session: DbDep) -> OrderRead:
    repo = OrderRepository(session)
    async with session.begin():
        order = await repo.create(title=body.title, total_amount=body.total_amount)
    return OrderRead.model_validate(order)


@router.get(
    "",
    response_model=list[OrderRead],
    summary="Список заказов",
    description="Возвращает все заказы с их текущим статусом оплаты",
)
async def list_orders(session: DbDep) -> list[OrderRead]:
    repo = OrderRepository(session)
    orders = await repo.list_all()
    return [OrderRead.model_validate(o) for o in orders]


@router.get(
    "/{order_id}",
    response_model=OrderRead,
    summary="Получить заказ",
    description="Возвращает заказ по идентификатору",
)
async def get_order(order_id: str, session: DbDep) -> OrderRead:
    repo = OrderRepository(session)
    order = await repo.get(_parse_uuid(order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return OrderRead.model_validate(order)


@router.get(
    "/{order_id}/payments",
    response_model=list[PaymentRead],
    summary="Платежи по заказу",
    description="Возвращает все платежи по указанному заказу",
)
async def list_order_payments(order_id: str, session: DbDep) -> list[PaymentRead]:
    order_repo = OrderRepository(session)
    order = await order_repo.get(_parse_uuid(order_id))
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")

    payment_repo = PaymentRepository(session)
    payments = await payment_repo.list_by_order(order.id)
    return [PaymentRead.model_validate(p) for p in payments]


def _parse_uuid(value: str):
    import uuid
    try:
        return uuid.UUID(value)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"Invalid UUID: {value}",
        )
