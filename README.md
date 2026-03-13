# Payment Service

REST API for managing order payments. Supports cash and acquiring (bank) payments with automatic status reconciliation via Celery.

## Stack

- **FastAPI** - REST API
- **PostgreSQL 16** - storage (SQLAlchemy 2, asyncpg)
- **Redis** - Celery broker and result backend
- **Celery** - background tasks (bank status sync)
- **httpx + tenacity** - bank API client with retries

## Running

### Docker Compose (full stack)

```bash
docker compose up --build
```

This starts: PostgreSQL, Redis, FastAPI (port 8000), Celery worker, Celery beat.

Apply migrations after the first start:

```bash
docker compose exec api alembic upgrade head
```

API docs: http://localhost:8000/docs

Celery monitoring (Flower): http://localhost:5555

### Local development

Requirements: Python 3.11+, PostgreSQL, Redis running locally.

```bash
pip install -e ".[dev]"
cp .env.example .env        # fill in your local values
alembic upgrade head
uvicorn app.main:app --reload
```

## Tests

```bash
# Unit tests only (no DB or Docker needed)
pytest tests/unit -v

# Unit + integration (requires Docker for testcontainers)
pytest -v
```

Integration tests spin up a real PostgreSQL container automatically via testcontainers.

## API

| Method | Path | Description |
|--------|------|-------------|
| POST | /api/v1/orders | Create order |
| GET | /api/v1/orders | List orders |
| GET | /api/v1/orders/{id} | Get order |
| GET | /api/v1/orders/{id}/payments | List payments for order |
| POST | /api/v1/payments | Create payment (deposit) |
| GET | /api/v1/payments/{id} | Get payment |
| POST | /api/v1/payments/{id}/refund | Refund payment |
| POST | /api/v1/payments/{id}/sync | Force bank status sync |
| GET | /healthz | Health check |

Full interactive docs at `/docs` (Swagger UI) and `/redoc`.

## Environment variables

| Variable | Description |
|----------|-------------|
| `DATABASE_URL` | Async PostgreSQL URL (`postgresql+asyncpg://...`) |
| `DATABASE_URL_SYNC` | Sync PostgreSQL URL for Alembic (`postgresql+psycopg2://...`) |
| `REDIS_URL` | Redis URL |
| `CELERY_BROKER_URL` | Celery broker URL |
| `CELERY_RESULT_BACKEND` | Celery result backend URL |
| `BANK_API_BASE_URL` | Base URL of the bank acquiring API |
| `BANK_API_TIMEOUT` | Request timeout in seconds (default: 10) |
| `BANK_API_RETRIES` | Number of retries on network errors (default: 3) |
| `ACQUIRING_SYNC_INTERVAL` | Celery beat sync interval in seconds (default: 60) |

See `.env.example` for a template.
