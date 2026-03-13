"""
Unit tests for BankApiClient.

httpx.AsyncClient is mocked via pytest-mock so no real HTTP calls are made.
"""

from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest

from app.exceptions import BankApiError, BankPaymentNotFoundError
from app.services.bank_api import BankApiClient


def _mock_response(json_data: dict, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        json=json_data,
        request=httpx.Request("POST", "https://bank.api/test"),
    )


@pytest.mark.asyncio
async def test_acquiring_start_returns_bank_payment_id():
    client = BankApiClient(base_url="https://bank.api", retries=1)
    client._client = AsyncMock()
    client._client.request.return_value = _mock_response(
        {"bank_payment_id": "abc-123"}
    )

    resp = await client.acquiring_start(order_id="order-1", amount=Decimal("500"))

    assert resp.bank_payment_id == "abc-123"
    client._client.request.assert_called_once()


@pytest.mark.asyncio
async def test_acquiring_start_raises_on_error_response():
    client = BankApiClient(base_url="https://bank.api", retries=1)
    client._client = AsyncMock()
    client._client.request.return_value = _mock_response(
        {"error": "order not found"}
    )

    with pytest.raises(BankApiError, match="order not found"):
        await client.acquiring_start(order_id="order-1", amount=Decimal("500"))


@pytest.mark.asyncio
async def test_acquiring_check_returns_response():
    client = BankApiClient(base_url="https://bank.api", retries=1)
    client._client = AsyncMock()
    client._client.request.return_value = _mock_response(
        {
            "bank_payment_id": "abc-123",
            "amount": "500.00",
            "status": "paid",
            "paid_at": "2024-01-15T12:00:00+00:00",
        }
    )

    resp = await client.acquiring_check("abc-123")

    assert resp.bank_payment_id == "abc-123"
    assert resp.amount == Decimal("500.00")
    assert resp.status == "paid"
    assert resp.paid_at is not None


@pytest.mark.asyncio
async def test_acquiring_check_raises_payment_not_found():
    client = BankApiClient(base_url="https://bank.api", retries=1)
    client._client = AsyncMock()
    client._client.request.return_value = _mock_response(
        {"error": "payment not found"}
    )

    with pytest.raises(BankPaymentNotFoundError):
        await client.acquiring_check("nonexistent")


@pytest.mark.asyncio
async def test_acquiring_start_raises_on_transport_error():
    client = BankApiClient(base_url="https://bank.api", retries=1)
    client._client = AsyncMock()
    client._client.request.side_effect = httpx.ConnectError("Connection refused")

    with pytest.raises(BankApiError, match="unreachable"):
        await client.acquiring_start(order_id="order-1", amount=Decimal("100"))
