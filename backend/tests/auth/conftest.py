"""Auth tests run against the real app with DEBUG off, so limits apply.

Mongo and Redis are in-memory fakes; sent codes are captured, not emailed.
"""

import os
from collections.abc import AsyncIterator, Awaitable, Callable
from pathlib import Path

# main.py mounts "static" relative to the working directory.
_ROOT = Path(__file__).resolve().parents[2]
os.chdir(_ROOT / "app" if (_ROOT / "app" / "main.py").exists() else _ROOT)

import pytest  # noqa: E402
from fakeredis import FakeAsyncRedis  # noqa: E402
from httpx import ASGITransport, AsyncClient  # noqa: E402
from mongomock_motor import AsyncMongoMockClient  # noqa: E402
from motor.motor_asyncio import AsyncIOMotorDatabase  # noqa: E402

from main import app  # noqa: E402

from src.core.legal import TERMS_VERSION  # noqa: E402
from src.core.settings import settings  # noqa: E402
from src.domain.schemas.email import EmailMessage  # noqa: E402
from src.infrastructure.cache.redis import redis_wrapper  # noqa: E402
from src.infrastructure.database.indexes import ensure_indexes  # noqa: E402
from src.infrastructure.database.mongo import get_db  # noqa: E402

PASSWORD = "passw0rd"


@pytest.fixture(autouse=True)
def _production_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DEBUG", False)


@pytest.fixture
async def redis(monkeypatch: pytest.MonkeyPatch) -> FakeAsyncRedis:
    fake = FakeAsyncRedis()
    monkeypatch.setattr(redis_wrapper, "_async_redis", fake)
    return fake


@pytest.fixture
async def db() -> AsyncIterator[AsyncIOMotorDatabase]:  # type: ignore[type-arg]
    mongo: AsyncMongoMockClient = AsyncMongoMockClient()
    database = mongo["auth_test"]
    await ensure_indexes(database)
    app.dependency_overrides[get_db] = lambda: database
    yield database
    app.dependency_overrides.pop(get_db, None)


@pytest.fixture
def sent_codes(monkeypatch: pytest.MonkeyPatch) -> list[int]:
    codes: list[int] = []

    async def capture(data: EmailMessage) -> None:
        codes.append(data.data["code"])

    monkeypatch.setattr("src.infrastructure.email.sender._send_email", capture)
    return codes


@pytest.fixture
async def client(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    redis: FakeAsyncRedis,
    sent_codes: list[int],
) -> AsyncIterator[AsyncClient]:
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.fixture
def sign_up(
    client: AsyncClient, sent_codes: list[int]
) -> Callable[[str], Awaitable[str]]:
    """Register and verify an account, return its JWT."""

    async def _sign_up(email: str) -> str:
        body = {"email": email, "password": PASSWORD, "terms_version": TERMS_VERSION}
        response = await client.post("/api/auth/register/", json=body)
        assert response.status_code == 202, response.text
        response = await client.post(
            "/api/auth/verify-email/", json={"email": email, "code": sent_codes[-1]}
        )
        assert response.status_code == 200, response.text
        token: str = response.json()["access_token"]
        return token

    return _sign_up
