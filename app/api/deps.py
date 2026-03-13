"""
FastAPI dependency providers.

Using dependency injection here makes every handler trivially testable:
replace 'get_payment_service' with a fixture that returns a mock service.
"""

from collections.abc import AsyncGenerator
from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.services.bank_api import BankApiClient
from app.services.payment import PaymentService


async def get_bank_client() -> AsyncGenerator[BankApiClient, None]:
    async with BankApiClient() as client:
        yield client


async def get_payment_service(
    session: Annotated[AsyncSession, Depends(get_db)],
    bank_client: Annotated[BankApiClient, Depends(get_bank_client)],
) -> PaymentService:
    return PaymentService(session=session, bank_client=bank_client)
