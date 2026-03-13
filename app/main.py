"""
Application entry point.

Exception handlers are registered here so that domain exceptions raised
anywhere in the call stack (including non-HTTP callers) get a clean JSON
response when they bubble up to the API layer.
"""

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.api.v1.orders import router as orders_router
from app.api.v1.payments import router as payments_router
from app.exceptions import PaymentServiceError

app = FastAPI(
    title="Payment Service",
    description="Order payment management with cash and acquiring support.",
    version="1.0.0",
)

app.include_router(orders_router, prefix="/api/v1")
app.include_router(payments_router, prefix="/api/v1")


@app.exception_handler(PaymentServiceError)
async def payment_service_error_handler(
    request: Request, exc: PaymentServiceError
) -> JSONResponse:
    """
    Catch-all for domain errors that somehow bypass the per-endpoint handlers.
    Returns 400 by default; specific subclasses are handled in routers.
    """
    return JSONResponse(status_code=400, content={"detail": str(exc)})


@app.get("/healthz", tags=["ops"])
async def health() -> dict:
    return {"status": "ok"}
