import hmac
import secrets
from urllib.parse import urlencode

import httpx
from fastapi import BackgroundTasks, Cookie, Depends, Request, Response
from fastapi.responses import RedirectResponse
from fastapi.routing import APIRouter
from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.exceptions import BadRequest
from src.core.rate_limit import client_ip
from src.core.security import create_access_token, get_current_user, rate_limit
from src.core.settings import settings
from src.domain.schemas.email import EmailCheck, EmailRequest
from src.domain.schemas.user import Token, User, UserCreate, UserLogin
from src.domain.services.auth import AuthService
from src.infrastructure.database.mongo import get_db

auth_router = APIRouter(tags=["Auth"], prefix="/auth")

_STATE_COOKIE = "oauth_state"
_STATE_TTL_SECONDS = 600
_LOGIN_COOKIE = "oauth_login"
_LOGIN_TTL_SECONDS = 60
_COOKIE_PATH = "/api/auth"


def _set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(
        name,
        value,
        max_age=max_age,
        path=_COOKIE_PATH,
        httponly=True,
        samesite="lax",  # the provider's redirect back to us must carry it
        secure=settings.DOMAIN.startswith("https://"),
    )


def _redirect_to_provider(url: str, params: dict[str, str]) -> RedirectResponse:
    """Send the browser to the provider with a `state` only it can present."""
    state = secrets.token_urlsafe(32)
    response = RedirectResponse(f"{url}?{urlencode({**params, 'state': state})}")
    _set_cookie(response, _STATE_COOKIE, state, _STATE_TTL_SECONDS)
    return response


async def _check_state(
    state: str = "", oauth_state: str | None = Cookie(default=None)
) -> None:
    if not oauth_state or not hmac.compare_digest(state.encode(), oauth_state.encode()):
        raise BadRequest(detail="Sign-in expired or was not started here. Try again.")


def _finish_oauth(user: User) -> RedirectResponse:
    """Hand the JWT over in a short-lived cookie that /oauth/exchange/ trades in.

    In the URL it would end up in browser history and access logs, and a link
    could sign someone into an attacker's account.
    """
    response = RedirectResponse(f"{settings.FRONTEND_URL}/auth/callback")
    token = create_access_token(user.id, user.is_paid)
    _set_cookie(response, _LOGIN_COOKIE, token, _LOGIN_TTL_SECONDS)
    response.delete_cookie(_STATE_COOKIE, path=_COOKIE_PATH)
    return response


@auth_router.post(
    "/register/",
    name="Register",
    status_code=202,
    dependencies=[Depends(rate_limit(limit=10, interval=60))],
)
async def register(
    body: UserCreate,
    bg: BackgroundTasks,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, str]:
    service = AuthService(db)
    await service.register(
        body.email,
        body.password,
        bg,
        terms_version=body.terms_version,
        client_ip=client_ip(request),
    )
    return {"detail": "Verification code sent to your email"}


@auth_router.post(
    "/resend-code/",
    name="Resend verification code",
    status_code=202,
    dependencies=[Depends(rate_limit(limit=3, interval=60))],
)
async def resend_code(
    body: EmailRequest,
    bg: BackgroundTasks,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, str]:
    service = AuthService(db)
    await service.resend_code(body.email, bg)
    # The same answer either way, so this can't be used to look up accounts.
    return {"detail": "If the account needs verifying, a new code is on its way"}


@auth_router.post(
    "/verify-email/",
    name="Verify email",
    dependencies=[Depends(rate_limit(limit=20, interval=60))],
)
async def verify_email(
    body: EmailCheck,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> Token:
    service = AuthService(db)
    user = await service.verify_email(body, client_ip(request))
    return Token(access_token=create_access_token(user.id, user.is_paid))


@auth_router.post(
    "/login/",
    name="Login",
    dependencies=[Depends(rate_limit(limit=20, interval=60))],
)
async def login(
    body: UserLogin,
    request: Request,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> Token:
    service = AuthService(db)
    user = await service.login(body.email, body.password, client_ip(request))
    return Token(access_token=create_access_token(user.id, user.is_paid))


@auth_router.post("/refresh/", name="Refresh token")
async def refresh(
    user: User = Depends(get_current_user(limit=5, interval=20)),
) -> Token:
    return Token(access_token=create_access_token(user.id, user.is_paid))


@auth_router.post("/oauth/exchange/", name="Finish OAuth sign-in")
async def oauth_exchange(
    response: Response, oauth_login: str | None = Cookie(default=None)
) -> Token:
    if not oauth_login:
        raise BadRequest(detail="Sign-in expired. Try again.")
    response.delete_cookie(_LOGIN_COOKIE, path=_COOKIE_PATH)
    return Token(access_token=oauth_login)


@auth_router.get("/google/", name="Google OAuth redirect")
async def google_redirect() -> RedirectResponse:
    return _redirect_to_provider(
        "https://accounts.google.com/o/oauth2/v2/auth",
        {
            "client_id": settings.GOOGLE_CLIENT_ID,
            "redirect_uri": f"{settings.DOMAIN}/api/auth/google/callback/",
            "response_type": "code",
            "scope": "openid email profile",
        },
    )


@auth_router.get(
    "/google/callback/",
    name="Google OAuth callback",
    dependencies=[Depends(_check_state)],
)
async def google_callback(
    code: str,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> RedirectResponse:
    redirect_uri = f"{settings.DOMAIN}/api/auth/google/callback/"
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            "https://oauth2.googleapis.com/token",
            data={
                "code": code,
                "client_id": settings.GOOGLE_CLIENT_ID,
                "client_secret": settings.GOOGLE_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
                "grant_type": "authorization_code",
            },
        )
        token_response.raise_for_status()
        access_token = token_response.json()["access_token"]

        profile_response = await client.get(
            "https://www.googleapis.com/oauth2/v3/userinfo",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        profile_response.raise_for_status()
        profile = profile_response.json()

    service = AuthService(db)
    user = await service.find_or_create_oauth_user(
        email=profile.get("email") if profile.get("email_verified") is True else None,
        provider="google",
        oauth_id=profile["sub"],
    )
    return _finish_oauth(user)


@auth_router.get("/github/", name="GitHub OAuth redirect")
async def github_redirect() -> RedirectResponse:
    return _redirect_to_provider(
        "https://github.com/login/oauth/authorize",
        {
            "client_id": settings.GITHUB_CLIENT_ID,
            "redirect_uri": f"{settings.DOMAIN}/api/auth/github/callback/",
            "scope": "user:email",
        },
    )


@auth_router.get(
    "/github/callback/",
    name="GitHub OAuth callback",
    dependencies=[Depends(_check_state)],
)
async def github_callback(
    code: str,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> RedirectResponse:
    redirect_uri = f"{settings.DOMAIN}/api/auth/github/callback/"
    async with httpx.AsyncClient() as client:
        token_response = await client.post(
            "https://github.com/login/oauth/access_token",
            data={
                "code": code,
                "client_id": settings.GITHUB_CLIENT_ID,
                "client_secret": settings.GITHUB_CLIENT_SECRET,
                "redirect_uri": redirect_uri,
            },
            headers={"Accept": "application/json"},
        )
        token_response.raise_for_status()
        access_token = token_response.json()["access_token"]

        profile_response = await client.get(
            "https://api.github.com/user",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        profile_response.raise_for_status()
        profile = profile_response.json()

        # The profile doesn't say whether its email is verified; this list does.
        emails_response = await client.get(
            "https://api.github.com/user/emails",
            headers={"Authorization": f"Bearer {access_token}"},
        )
        emails_response.raise_for_status()
        verified = [e for e in emails_response.json() if e.get("verified") is True]

    # The public email first: that is what earlier sign-ins were linked by.
    email = next(
        (e["email"] for e in verified if e["email"] == profile.get("email")),
        next((e["email"] for e in verified if e.get("primary")), None),
    )

    service = AuthService(db)
    user = await service.find_or_create_oauth_user(
        email=email,
        provider="github",
        oauth_id=str(profile["id"]),
    )
    return _finish_oauth(user)
