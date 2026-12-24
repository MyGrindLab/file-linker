"""Register needs the Terms; reports are rate limited (limits are on here)."""

from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.auth.conftest import PASSWORD

from src.core.legal import TERMS_VERSION

EMAIL = "user@example.com"


async def test_register_without_terms_returns_428(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    response = await client.post(
        "/api/auth/register/", json={"email": EMAIL, "password": PASSWORD}
    )

    assert response.status_code == 428
    assert response.json() == {
        "error": "Please accept the Terms of Service to create an account."
    }
    assert await db.users.count_documents({}) == 0


async def test_register_with_stale_terms_returns_428(client: AsyncClient) -> None:
    response = await client.post(
        "/api/auth/register/",
        json={"email": EMAIL, "password": PASSWORD, "terms_version": "2020-01-01"},
    )

    assert response.status_code == 428


async def test_register_with_terms_records_acceptance(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    sent_codes: list[int],
) -> None:
    response = await client.post(
        "/api/auth/register/",
        json={"email": EMAIL, "password": PASSWORD, "terms_version": TERMS_VERSION},
    )

    assert response.status_code == 202, response.text
    user = await db.users.find_one({"email": EMAIL})
    assert user["terms_version"] == TERMS_VERSION
    assert user["terms_accepted_at"] is not None
    assert user["terms_accepted_ip"] == "127.0.0.1"


async def test_sixth_report_in_the_window_returns_429(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await db.files.insert_one(
        {"short_id": "abc123", "filename": "k.txt", "original_filename": "k.txt"}
    )

    statuses = [
        (
            await client.post(
                "/api/file/abc123/report/", json={"reason": "other"}
            )
        ).status_code
        for _ in range(6)
    ]

    assert statuses == [202] * 5 + [429]
    assert await db.reports.count_documents({}) == 5
