"""OAuth: state, how the JWT is handed over, and which account you end up in."""

from collections.abc import Awaitable, Callable
from typing import Any
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from httpx import AsyncClient, Response
from jose import jwt
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.auth.conftest import PASSWORD

from src.core.legal import TERMS_VERSION
from src.core.settings import settings

VICTIM = "victim@example.com"
SignUp = Callable[[str], Awaitable[str]]


@pytest.fixture
def provider(client: AsyncClient, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Canned provider API replies by URL path; tests fill them in."""
    replies: dict[str, Any] = {
        "/token": {"access_token": "t"},
        "/login/oauth/access_token": {"access_token": "t"},
    }

    def handle(request: httpx.Request) -> Response:
        return Response(200, json=replies[request.url.path])

    real_client = httpx.AsyncClient
    monkeypatch.setattr(
        "src.api.auth.httpx.AsyncClient",
        lambda: real_client(transport=httpx.MockTransport(handle)),
    )
    return replies


def _google(replies: dict[str, Any], sub: str, email: str, verified: bool) -> None:
    replies["/oauth2/v3/userinfo"] = {
        "sub": sub,
        "email": email,
        "email_verified": verified,
    }


def _github(
    replies: dict[str, Any], uid: int, email: str, verified: bool, public: bool = True
) -> None:
    replies["/user"] = {"id": uid, "email": email if public else None}
    replies["/user/emails"] = [{"email": email, "primary": True, "verified": verified}]


async def _start(client: AsyncClient, name: str) -> str:
    """Begin signing in, return the state sent to the provider."""
    response = await client.get(f"/api/auth/{name}/")
    return parse_qs(urlsplit(response.headers["location"]).query)["state"][0]


async def _callback(client: AsyncClient, name: str) -> Response:
    state = await _start(client, name)
    return await client.get(
        f"/api/auth/{name}/callback/", params={"code": "c", "state": state}
    )


def _user_id(token: str) -> str:
    return str(jwt.get_unverified_claims(token)["sub"])


async def _sign_in(client: AsyncClient, name: str) -> str:
    """Full OAuth round trip, returns the id of the user signed in."""
    assert (await _callback(client, name)).status_code == 307
    response = await client.post("/api/auth/oauth/exchange/")
    assert response.status_code == 200, response.text
    return _user_id(response.json()["access_token"])


@pytest.mark.parametrize("name", ["google", "github"])
@pytest.mark.parametrize("state", [None, "", "guess"])
async def test_wrong_or_missing_state_is_rejected(
    client: AsyncClient, name: str, state: str | None
) -> None:
    await _start(client, name)
    params = {"code": "c"} | ({} if state is None else {"state": state})

    response = await client.get(f"/api/auth/{name}/callback/", params=params)

    assert response.status_code == 400


async def test_state_from_another_browser_is_rejected(client: AsyncClient) -> None:
    state = await _start(client, "google")
    client.cookies.clear()

    response = await client.get(
        "/api/auth/google/callback/", params={"code": "c", "state": state}
    )

    assert response.status_code == 400


async def test_jwt_is_never_in_the_url_and_is_handed_over_once(
    client: AsyncClient, provider: dict[str, Any]
) -> None:
    _google(provider, "g1", "new@example.com", verified=True)

    response = await _callback(client, "google")

    assert response.headers["location"] == f"{settings.FRONTEND_URL}/auth/callback"
    cookies = response.headers.get_list("set-cookie")
    login_cookie = next(c for c in cookies if c.startswith("oauth_login="))
    assert "HttpOnly" in login_cookie
    first = await client.post("/api/auth/oauth/exchange/")
    second = await client.post("/api/auth/oauth/exchange/")
    assert (first.status_code, second.status_code) == (200, 400)


async def test_unverified_google_email_gets_its_own_account(
    client: AsyncClient, provider: dict[str, Any], sign_up: SignUp
) -> None:
    victim = _user_id(await sign_up(VICTIM))
    _google(provider, "attacker", VICTIM, verified=False)

    assert await _sign_in(client, "google") != victim


@pytest.mark.parametrize("public", [True, False])
async def test_unverified_github_primary_email_gets_its_own_account(
    client: AsyncClient, provider: dict[str, Any], sign_up: SignUp, public: bool
) -> None:
    victim = _user_id(await sign_up(VICTIM))
    _github(provider, 666, VICTIM, verified=False, public=public)

    assert await _sign_in(client, "github") != victim


async def test_verified_email_links_to_the_existing_account(
    client: AsyncClient, provider: dict[str, Any], sign_up: SignUp
) -> None:
    owner = _user_id(await sign_up(VICTIM))
    _google(provider, "g1", VICTIM.upper(), verified=True)
    _github(provider, 1, VICTIM, verified=True)

    assert await _sign_in(client, "google") == owner
    assert await _sign_in(client, "github") == owner


async def test_returning_user_keeps_the_same_account(
    client: AsyncClient,
    provider: dict[str, Any],
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    _github(provider, 1, "x@example.com", verified=False)

    assert await _sign_in(client, "github") == await _sign_in(client, "github")
    assert await db.users.count_documents({}) == 1


async def test_claiming_an_unverified_registration_drops_its_password(
    client: AsyncClient, provider: dict[str, Any]
) -> None:
    """Someone registers the victim's address and waits for them to verify it."""
    body = {"email": VICTIM, "password": PASSWORD}
    await client.post(
        "/api/auth/register/", json={**body, "terms_version": TERMS_VERSION}
    )
    _google(provider, "g1", VICTIM, verified=True)

    await _sign_in(client, "google")

    assert (await client.post("/api/auth/login/", json=body)).status_code == 401
