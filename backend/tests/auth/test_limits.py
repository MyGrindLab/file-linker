"""Guessing a password or code gets locked out; spoofing headers doesn't help."""

from collections.abc import Awaitable, Callable

import pytest
from fakeredis import FakeAsyncRedis
from httpx import ASGITransport, AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from main import app
from tests.auth.conftest import PASSWORD

from src.core.legal import TERMS_VERSION
from src.core.rate_limit import Attempts
from src.core.settings import settings
from src.domain.services.password import crypt_password

EMAIL = "user@example.com"
SignUp = Callable[[str], Awaitable[str]]


def _from_ip(ip: str) -> AsyncClient:
    transport = ASGITransport(app=app, client=(ip, 1234))
    return AsyncClient(transport=transport, base_url="http://test")


async def _login(client: AsyncClient, password: str, spoofed: str = "1.1.1.1") -> int:
    response = await client.post(
        "/api/auth/login/",
        json={"email": EMAIL, "password": password},
        headers={"X-Forwarded-For": spoofed},
    )
    return response.status_code


async def test_login_locks_out_even_with_spoofed_forwarded_for(
    client: AsyncClient, sign_up: SignUp
) -> None:
    await sign_up(EMAIL)

    statuses = [await _login(client, "wrong", f"9.9.9.{i}") for i in range(6)]

    assert statuses == [401] * 5 + [429]
    assert await _login(client, PASSWORD) == 429


async def test_one_ip_cannot_lock_the_owner_out(
    client: AsyncClient, sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ATTEMPT_LIMIT_ALL_IPS", 8)
    await sign_up(EMAIL)
    async with _from_ip("6.6.6.6") as attacker, _from_ip("7.7.7.7") as owner:
        for _ in range(15):
            await _login(attacker, "wrong")

        assert await _login(owner, PASSWORD) == 200


async def test_guessing_from_many_ips_is_capped(
    client: AsyncClient, sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ATTEMPT_LIMIT_ALL_IPS", 8)
    await sign_up(EMAIL)

    statuses = []
    for i in range(9):
        async with _from_ip(f"5.5.5.{i}") as bot:
            statuses.append(await _login(bot, "wrong"))

    assert statuses == [401] * 8 + [429]


async def test_successful_logins_do_not_add_up(
    client: AsyncClient, sign_up: SignUp
) -> None:
    await sign_up(EMAIL)
    assert [await _login(client, PASSWORD) for _ in range(8)] == [200] * 8


async def test_verification_code_guesses_lock_out(
    client: AsyncClient, sent_codes: list[int]
) -> None:
    body = {"email": EMAIL, "password": PASSWORD}
    await client.post(
        "/api/auth/register/", json={**body, "terms_version": TERMS_VERSION}
    )

    async def verify(code: int) -> int:
        response = await client.post(
            "/api/auth/verify-email/", json={"email": EMAIL, "code": code}
        )
        return response.status_code

    assert [await verify(0) for _ in range(6)] == [400] * 5 + [429]
    assert await verify(sent_codes[-1]) == 429


async def test_code_guesses_from_elsewhere_do_not_lock_the_owner_out(
    client: AsyncClient, sent_codes: list[int]
) -> None:
    body = {"email": EMAIL, "password": PASSWORD}
    await client.post(
        "/api/auth/register/", json={**body, "terms_version": TERMS_VERSION}
    )
    async with _from_ip("6.6.6.6") as attacker, _from_ip("7.7.7.7") as owner:
        for _ in range(15):
            await attacker.post(
                "/api/auth/verify-email/", json={"email": EMAIL, "code": 0}
            )

        response = await owner.post(
            "/api/auth/verify-email/", json={"email": EMAIL, "code": sent_codes[-1]}
        )

    assert response.status_code == 200
    assert 100000 <= sent_codes[-1] <= 999999


async def test_old_password_guesses_lock_out(
    client: AsyncClient, sign_up: SignUp
) -> None:
    token = await sign_up(EMAIL)

    async def change(old: str) -> int:
        response = await client.put(
            "/api/user/password/",
            json={"old_password": old, "new_password": "newpassw0rd"},
            headers={"Authorization": f"Bearer {token}"},
        )
        return response.status_code

    assert [await change("wrong") for _ in range(6)] == [400] * 5 + [429]
    assert await change(PASSWORD) == 429


async def test_file_password_guesses_lock_out(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await db.files.insert_one(
        {
            "short_id": "abc",
            "filename": "k.txt",
            "password_hash": crypt_password("hunter2"),
        }
    )

    async def fetch(password: str) -> int:
        response = await client.get(
            "/api/file/abc/", headers={"X-File-Password": password}
        )
        return response.status_code

    assert [await fetch("wrong") for _ in range(6)] == [403] * 5 + [429]
    assert await fetch("hunter2") == 429


@pytest.mark.parametrize(
    ("path", "body", "limit"),
    [
        ("login", {"password": "x"}, 20),
        ("verify-email", {"code": 1}, 20),
        ("register", {"password": PASSWORD, "terms_version": TERMS_VERSION}, 10),
        ("resend-code", {}, 3),
    ],
)
async def test_endpoint_is_rate_limited_per_ip(
    client: AsyncClient, path: str, body: dict[str, object], limit: int
) -> None:
    async def call(i: int) -> int:
        response = await client.post(
            f"/api/auth/{path}/", json={"email": f"u{i}@example.com", **body}
        )
        return response.status_code

    statuses = [await call(i) for i in range(limit + 1)]

    assert 429 not in statuses[:limit]
    assert statuses[limit] == 429


async def test_signed_in_callers_are_limited_per_user(
    client: AsyncClient, sign_up: SignUp, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "USER_RATE_LIMIT", 3)
    tokens = [await sign_up("a@example.com"), await sign_up("b@example.com")]

    async def refresh(token: str) -> int:
        response = await client.post(
            "/api/auth/refresh/", headers={"Authorization": f"Bearer {token}"}
        )
        return response.status_code

    assert [await refresh(tokens[0]) for _ in range(4)] == [200, 200, 200, 429]
    assert await refresh(tokens[1]) == 200


async def test_lockout_expires(
    client: AsyncClient, sign_up: SignUp, redis: FakeAsyncRedis
) -> None:
    await sign_up(EMAIL)
    await _login(client, "wrong")

    keys = [k async for k in redis.scan_iter("attempts:login:*")]
    assert len(keys) == 2
    for key in keys:
        assert 0 < await redis.ttl(key) <= settings.ATTEMPT_WINDOW_SECONDS


async def test_success_after_the_window_expired_leaves_no_counter_behind(
    client: AsyncClient, redis: FakeAsyncRedis
) -> None:
    attempts = Attempts("login", EMAIL, "1.2.3.4")
    await attempts.spend()
    await redis.flushall()  # what expiry does

    await attempts.succeed()

    assert await redis.keys("*") == []
