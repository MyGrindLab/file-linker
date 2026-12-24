"""Register, verify, log in: the codes, the emails and the passwords."""

import asyncio
from collections.abc import Awaitable, Callable

import pytest
from fakeredis import FakeAsyncRedis
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.auth.conftest import PASSWORD

from src.core.exceptions import BadRequest
from src.core.legal import TERMS_VERSION
from src.core.settings import settings
from src.domain.services.auth import AuthService
from src.infrastructure.database.indexes import ensure_indexes

EMAIL = "user@example.com"
SignUp = Callable[[str], Awaitable[str]]
SIGN_UP = {"password": PASSWORD, "terms_version": TERMS_VERSION}


async def _post(client: AsyncClient, path: str, **body: object) -> int:
    return (await client.post(f"/api/auth/{path}/", json=body)).status_code


async def test_register_verify_login(
    client: AsyncClient, sent_codes: list[int]
) -> None:
    assert await _post(client, "register", email=EMAIL, **SIGN_UP) == 202
    assert await _post(client, "login", email=EMAIL, password=PASSWORD) == 401

    code = sent_codes[-1]
    assert await _post(client, "verify-email", email=EMAIL, code=code) == 200
    assert await _post(client, "login", email=EMAIL, password=PASSWORD) == 200


async def test_code_lifetime_comes_from_settings(
    client: AsyncClient, redis: FakeAsyncRedis, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "EMAIL_VERIFY_TTL_SECONDS", 1234)

    await _post(client, "register", email=EMAIL, **SIGN_UP)

    assert 1200 <= await redis.ttl(f"check:{EMAIL}") <= 1234


async def test_expired_code_can_be_replaced(
    client: AsyncClient, redis: FakeAsyncRedis, sent_codes: list[int]
) -> None:
    await _post(client, "register", email=EMAIL, **SIGN_UP)
    await redis.delete(f"check:{EMAIL}")  # what expiry does
    first = sent_codes[-1]
    assert await _post(client, "verify-email", email=EMAIL, code=first) == 400

    assert await _post(client, "resend-code", email=EMAIL) == 202

    assert len(sent_codes) == 2
    second = sent_codes[-1]
    assert await _post(client, "verify-email", email=EMAIL, code=second) == 200


async def test_resend_reveals_nothing_and_skips_verified_accounts(
    client: AsyncClient, sign_up: SignUp, sent_codes: list[int]
) -> None:
    await sign_up(EMAIL)
    sent_codes.clear()

    known = await client.post("/api/auth/resend-code/", json={"email": EMAIL})
    unknown = await client.post(
        "/api/auth/resend-code/", json={"email": "nobody@example.com"}
    )

    assert (known.status_code, known.json()) == (unknown.status_code, unknown.json())
    assert sent_codes == []


async def test_case_variant_is_the_same_account(
    client: AsyncClient, sign_up: SignUp
) -> None:
    await sign_up("User@Example.com")

    assert await _post(client, "register", email=EMAIL, **SIGN_UP) == 400
    shouted = " USER@example.com"
    assert await _post(client, "login", email=shouted, password=PASSWORD) == 200


async def test_concurrent_registrations_create_one_account(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Make both pass the "already registered?" check, as they would in a race.
    async def find_nothing(*args: object, **kwargs: object) -> None:
        return None

    service = AuthService(db)
    with monkeypatch.context() as patch:
        patch.setattr(type(db.users), "find_one", find_nothing)
        results = await asyncio.gather(
            service.register(
                EMAIL,
                PASSWORD,
                _NoTasks(),  # type: ignore[arg-type]
                terms_version=TERMS_VERSION,
            ),
            service.register(
                EMAIL,
                PASSWORD,
                _NoTasks(),  # type: ignore[arg-type]
                terms_version=TERMS_VERSION,
            ),
            return_exceptions=True,
        )

    assert [type(r) for r in results if r is not None] == [BadRequest]
    assert await db.users.count_documents({}) == 1


class _NoTasks:
    def add_task(self, *args: object, **kwargs: object) -> None:
        pass


@pytest.mark.parametrize("path", ["register", "login", "verify-email", "resend-code"])
async def test_invalid_email_is_422(client: AsyncClient, path: str) -> None:
    status = await _post(client, path, email="nope", password=PASSWORD, code=12345)
    assert status == 422


async def test_startup_normalizes_stored_emails(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await db.users.insert_many(
        [
            {"_id": 1, "email": "Alone@Example.com"},
            {"_id": 2, "email": "twin@example.com"},
            {"_id": 3, "email": "Twin@example.com"},
        ]
    )

    await ensure_indexes(db)

    emails = {u["_id"]: u["email"] async for u in db.users.find()}
    assert emails == {
        1: "alone@example.com",
        2: "twin@example.com",
        3: "Twin@example.com",  # a human has to choose, so nothing is lost
    }


async def test_wrong_current_password_is_not_a_401(
    client: AsyncClient, sign_up: SignUp
) -> None:
    """The frontend treats 401 as an expired session and signs the user out."""
    token = await sign_up(EMAIL)

    response = await client.put(
        "/api/user/password/",
        json={"old_password": "wrong", "new_password": "newpassw0rd"},
        headers={"Authorization": f"Bearer {token}"},
    )

    assert response.status_code == 400
    assert response.json() == {"error": "Current password is incorrect"}
