"""
Integration tests for the payments API.

Uses a real PostgreSQL database (via testcontainers).
Bank API calls are stubbed in the client fixture.
"""

from decimal import Decimal

import pytest
from httpx import AsyncClient


pytestmark = pytest.mark.asyncio


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

async def create_order(client: AsyncClient, total_amount: str = "1000.00") -> dict:
    resp = await client.post(
        "/api/v1/orders",
        json={"title": "Test order", "total_amount": total_amount},
    )
    assert resp.status_code == 201, resp.text
    return resp.json()


# ---------------------------------------------------------------------------
# Order endpoints
# ---------------------------------------------------------------------------

async def test_create_order(client: AsyncClient):
    resp = await client.post(
        "/api/v1/orders",
        json={"title": "My order", "total_amount": "500.00"},
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["total_amount"] == "500.00"
    assert data["payment_status"] == "unpaid"


async def test_list_orders(client: AsyncClient):
    await create_order(client, "100.00")
    resp = await client.get("/api/v1/orders")
    assert resp.status_code == 200
    assert len(resp.json()) >= 1


async def test_create_order_invalid_amount(client: AsyncClient):
    resp = await client.post(
        "/api/v1/orders",
        json={"title": "Bad order", "total_amount": "-10.00"},
    )
    assert resp.status_code == 422


# ---------------------------------------------------------------------------
# Cash deposit
# ---------------------------------------------------------------------------

async def test_cash_deposit_completes_immediately(client: AsyncClient):
    order = await create_order(client, "1000.00")

    resp = await client.post(
        "/api/v1/payments",
        json={
            "order_id": order["id"],
            "amount": "500.00",
            "payment_type": "cash",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "completed"
    assert data["payment_type"] == "cash"
    assert data["bank_payment_id"] is None


async def test_full_payment_marks_order_as_paid(client: AsyncClient):
    order = await create_order(client, "500.00")

    await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "500.00", "payment_type": "cash"},
    )

    resp = await client.get(f"/api/v1/orders/{order['id']}")
    assert resp.json()["payment_status"] == "paid"


async def test_partial_payment_marks_order_as_partially_paid(client: AsyncClient):
    order = await create_order(client, "1000.00")

    await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "300.00", "payment_type": "cash"},
    )

    resp = await client.get(f"/api/v1/orders/{order['id']}")
    assert resp.json()["payment_status"] == "partially_paid"


async def test_payment_exceeding_order_total_rejected(client: AsyncClient):
    order = await create_order(client, "100.00")

    resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "200.00", "payment_type": "cash"},
    )
    assert resp.status_code == 422


async def test_multiple_payments_cannot_exceed_order_total(client: AsyncClient):
    order = await create_order(client, "100.00")

    await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "80.00", "payment_type": "cash"},
    )
    resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "30.00", "payment_type": "cash"},
    )
    assert resp.status_code == 422


async def test_deposit_on_fully_paid_order_rejected(client: AsyncClient):
    order = await create_order(client, "100.00")

    await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "100.00", "payment_type": "cash"},
    )
    resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "1.00", "payment_type": "cash"},
    )
    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# Acquiring deposit
# ---------------------------------------------------------------------------

async def test_acquiring_deposit_creates_pending_payment(client: AsyncClient):
    order = await create_order(client, "1000.00")

    resp = await client.post(
        "/api/v1/payments",
        json={
            "order_id": order["id"],
            "amount": "500.00",
            "payment_type": "acquiring",
        },
    )
    assert resp.status_code == 201
    data = resp.json()
    assert data["status"] == "pending"
    assert data["payment_type"] == "acquiring"
    assert data["bank_payment_id"] == "test-bank-id-001"


# ---------------------------------------------------------------------------
# Refund
# ---------------------------------------------------------------------------

async def test_full_refund_marks_payment_refunded_and_order_unpaid(client: AsyncClient):
    order = await create_order(client, "500.00")

    pay_resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "500.00", "payment_type": "cash"},
    )
    payment_id = pay_resp.json()["id"]

    refund_resp = await client.post(f"/api/v1/payments/{payment_id}/refund", json={})
    assert refund_resp.status_code == 200
    assert refund_resp.json()["status"] == "refunded"

    order_resp = await client.get(f"/api/v1/orders/{order['id']}")
    assert order_resp.json()["payment_status"] == "unpaid"


async def test_partial_refund_reduces_amount_and_keeps_partially_paid(client: AsyncClient):
    order = await create_order(client, "500.00")

    pay_resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "500.00", "payment_type": "cash"},
    )
    payment_id = pay_resp.json()["id"]

    refund_resp = await client.post(
        f"/api/v1/payments/{payment_id}/refund",
        json={"amount": "200.00"},
    )
    assert refund_resp.status_code == 200
    data = refund_resp.json()
    assert data["amount"] == "300.00"
    assert data["status"] == "completed"

    order_resp = await client.get(f"/api/v1/orders/{order['id']}")
    assert order_resp.json()["payment_status"] == "partially_paid"


async def test_refund_exceeding_payment_amount_rejected(client: AsyncClient):
    order = await create_order(client, "500.00")
    pay_resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "300.00", "payment_type": "cash"},
    )
    payment_id = pay_resp.json()["id"]

    resp = await client.post(
        f"/api/v1/payments/{payment_id}/refund",
        json={"amount": "400.00"},
    )
    assert resp.status_code == 422


async def test_refund_pending_payment_rejected(client: AsyncClient):
    order = await create_order(client, "500.00")
    pay_resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "300.00", "payment_type": "acquiring"},
    )
    payment_id = pay_resp.json()["id"]

    resp = await client.post(f"/api/v1/payments/{payment_id}/refund", json={})
    assert resp.status_code == 409


# ---------------------------------------------------------------------------
# Get payment
# ---------------------------------------------------------------------------

async def test_get_payment(client: AsyncClient):
    order = await create_order(client, "200.00")
    pay_resp = await client.post(
        "/api/v1/payments",
        json={"order_id": order["id"], "amount": "200.00", "payment_type": "cash"},
    )
    payment_id = pay_resp.json()["id"]

    resp = await client.get(f"/api/v1/payments/{payment_id}")
    assert resp.status_code == 200
    assert resp.json()["id"] == payment_id


async def test_get_nonexistent_payment_returns_404(client: AsyncClient):
    resp = await client.get("/api/v1/payments/00000000-0000-0000-0000-000000000000")
    assert resp.status_code == 404
