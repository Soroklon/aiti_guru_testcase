"""
HTTP client for the external bank API.

All bank calls go through this class; the rest of the app never uses HTTP directly.
Network errors are retried with exponential backoff. 4xx errors are not retried.
Responses are returned as typed dataclasses, not raw dicts.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

import httpx
from tenacity import (
    RetryError,
    retry,
    retry_if_exception_type,
    stop_after_attempt,
    wait_exponential,
)

from app.config import settings
from app.exceptions import BankApiError, BankPaymentNotFoundError

logger = logging.getLogger(__name__)

# Bank status strings - kept as-is to catch unknown values during sync.
BANK_STATUS_PAID = "paid"
BANK_STATUS_PENDING = "pending"
BANK_STATUS_FAILED = "failed"
BANK_STATUS_REFUNDED = "refunded"


@dataclass(frozen=True)
class AcquiringStartResponse:
    bank_payment_id: str


@dataclass(frozen=True)
class AcquiringCheckResponse:
    bank_payment_id: str
    amount: Decimal
    status: str
    paid_at: datetime | None



class BankApiClient:
    """
    Thin HTTP adapter for the bank acquiring API.

    Usage:

        async with BankApiClient() as client:
            resp = await client.acquiring_start(order_id="...", amount=Decimal("500"))
    """

    def __init__(
        self,
        base_url: str | None = None,
        timeout: float | None = None,
        retries: int | None = None,
    ) -> None:
        self._base_url = (base_url or settings.bank_api_base_url).rstrip("/")
        self._timeout = timeout or settings.bank_api_timeout
        self._retries = retries if retries is not None else settings.bank_api_retries
        self._client: httpx.AsyncClient | None = None

    async def __aenter__(self) -> "BankApiClient":
        self._client = httpx.AsyncClient(
            base_url=self._base_url,
            timeout=self._timeout,
        )
        return self

    async def __aexit__(self, *_: object) -> None:
        if self._client:
            await self._client.aclose()

    def _build_retry_decorator(self):
        return retry(
            retry=retry_if_exception_type((httpx.TransportError, httpx.HTTPStatusError)),
            stop=stop_after_attempt(self._retries),
            wait=wait_exponential(multiplier=1, min=1, max=10),
            reraise=True,
        )

    async def acquiring_start(
        self, order_id: str, amount: Decimal
    ) -> AcquiringStartResponse:
        """
        POST bank.api/acquiring_start

        Initiates a bank payment for the given order.
        Returns the unique bank payment ID on success.
        Raises BankApiError on any failure.
        """
        payload = {"order_id": order_id, "amount": str(amount)}
        logger.info("acquiring_start request: order_id=%s amount=%s", order_id, amount)

        try:
            response = await self._call_with_retry("POST", "/acquiring_start", json=payload)
        except (httpx.TransportError, RetryError) as exc:
            raise BankApiError(f"Bank API unreachable: {exc}", retriable=True) from exc

        data = response.json()

        if "error" in data:
            logger.warning("acquiring_start error: %s", data["error"])
            raise BankApiError(data["error"], retriable=False)

        bank_payment_id = data.get("bank_payment_id")
        if not bank_payment_id:
            raise BankApiError("Bank API returned no payment ID", retriable=False)

        logger.info("acquiring_start success: bank_payment_id=%s", bank_payment_id)
        return AcquiringStartResponse(bank_payment_id=str(bank_payment_id))

    async def acquiring_check(self, bank_payment_id: str) -> AcquiringCheckResponse:
        """
        POST bank.api/acquiring_check

        Returns the current state of the bank payment.
        Raises BankPaymentNotFoundError if the bank doesn't know this ID.
        Raises BankApiError on any other failure.
        """
        payload = {"bank_payment_id": bank_payment_id}
        logger.info("acquiring_check request: bank_payment_id=%s", bank_payment_id)

        try:
            response = await self._call_with_retry("POST", "/acquiring_check", json=payload)
        except (httpx.TransportError, RetryError) as exc:
            raise BankApiError(f"Bank API unreachable: {exc}", retriable=True) from exc

        data = response.json()

        if data.get("error") == "payment not found":
            raise BankPaymentNotFoundError(bank_payment_id)

        if "error" in data:
            logger.warning("acquiring_check error: %s", data["error"])
            raise BankApiError(data["error"], retriable=False)

        paid_at: datetime | None = None
        if raw_paid_at := data.get("paid_at"):
            paid_at = datetime.fromisoformat(raw_paid_at)

        result = AcquiringCheckResponse(
            bank_payment_id=str(data["bank_payment_id"]),
            amount=Decimal(str(data["amount"])),
            status=str(data["status"]),
            paid_at=paid_at,
        )
        logger.info(
            "acquiring_check result: bank_payment_id=%s status=%s",
            result.bank_payment_id,
            result.status,
        )
        return result

    async def _call_with_retry(
        self, method: str, path: str, **kwargs: object
    ) -> httpx.Response:
        assert self._client is not None, "BankApiClient must be used as async context manager"

        decorator = self._build_retry_decorator()

        @decorator
        async def _inner() -> httpx.Response:
            resp = await self._client.request(method, path, **kwargs)  # type: ignore[arg-type]
            resp.raise_for_status()
            return resp

        return await _inner()
