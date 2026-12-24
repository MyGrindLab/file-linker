"""Upload limits per tier, and the password check on download."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient

from src.core.legal import TERMS_VERSION
from src.core.settings import settings

UploadFn = Callable[..., Awaitable[str]]


@pytest.fixture(autouse=True)
def _tiny_limits(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "ANON_MAX_SIZE_BYTES", 10)
    monkeypatch.setattr(settings, "REGISTERED_MAX_SIZE_BYTES", 20)
    monkeypatch.setattr(settings, "PAID_MAX_SIZE_BYTES", 30)


@pytest.fixture
def tier_clients(
    client: AsyncClient, client_a: AuthedClient, client_a_paid: AuthedClient
) -> dict[str, AsyncClient]:
    return {
        "anonymous": client,
        "registered": client_a.client,
        "paid": client_a_paid.client,
    }


@pytest.mark.parametrize(
    ("tier", "limit"), [("anonymous", 10), ("registered", 20), ("paid", 30)]
)
async def test_size_limit_per_tier(
    tier_clients: dict[str, AsyncClient], tier: str, limit: int
) -> None:
    async def status(size: int) -> int:
        response = await tier_clients[tier].post(
            "/api/file/upload/",
            files={"file": ("a.txt", b"x" * size, "text/plain")},
            data={"terms_version": TERMS_VERSION},
        )
        return response.status_code

    assert await status(limit) == 200
    assert await status(limit + 1) == 413


@pytest.mark.parametrize(
    ("tier", "ttl_days"), [("anonymous", 1), ("registered", 10), ("paid", None)]
)
async def test_link_lifetime_per_tier(
    tier_clients: dict[str, AsyncClient],
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    upload_file: UploadFn,
    tier: str,
    ttl_days: int | None,
) -> None:
    short_id = await upload_file(tier_clients[tier], content=b"x")

    expires_at = (await db.files.find_one({"short_id": short_id}))["expires_at"]
    if ttl_days is None:
        assert expires_at is None
    else:
        expected = datetime.now(UTC) + timedelta(days=ttl_days)
        remaining = expires_at.replace(tzinfo=UTC) - expected
        assert abs(remaining) < timedelta(minutes=1)


async def test_password_protected_download(
    client: AsyncClient, client_a: AuthedClient, upload_file: UploadFn
) -> None:
    short_id = await upload_file(client_a.client, content=b"top", password="hunter2")
    url = f"/api/file/{short_id}/"

    missing = await client.get(url)
    wrong = await client.get(url, headers={"X-File-Password": "nope"})
    right = await client.get(url, headers={"X-File-Password": "hunter2"})

    assert missing.status_code == 423
    assert wrong.status_code == 403
    assert right.status_code == 200
    assert right.content == b"top"
