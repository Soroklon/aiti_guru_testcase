"""
Seed script — creates sample orders for manual testing.

Usage:
    python seed.py

Requires DATABASE_URL in .env or environment.
"""

import asyncio
from decimal import Decimal

from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.config import settings
from app.models.order import Order


SEED_ORDERS = [
    {"title": "Заказ #1 — ноутбук",    "total_amount": Decimal("1500.00")},
    {"title": "Заказ #2 — смартфон",   "total_amount": Decimal("800.00")},
    {"title": "Заказ #3 — наушники",   "total_amount": Decimal("250.00")},
]


async def main() -> None:
    engine = create_async_engine(settings.database_url, echo=True)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)

    async with factory() as session:
        async with session.begin():
            for data in SEED_ORDERS:
                order = Order(**data)
                session.add(order)

    await engine.dispose()
    print(f"Seeded {len(SEED_ORDERS)} orders.")


if __name__ == "__main__":
    asyncio.run(main())
