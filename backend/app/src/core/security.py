from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from bson import ObjectId
from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.exceptions import Unauthorized
from src.core.rate_limit import client_ip, enforce_rate_limit
from src.core.settings import settings
from src.domain.schemas.user import User
from src.infrastructure.database.mongo import get_db

_bearer = HTTPBearer(auto_error=False)


def create_access_token(user_id: str, is_paid: bool = False) -> str:
    expire = datetime.now(UTC) + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": user_id, "is_paid": is_paid, "exp": expire},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def rate_limit(limit: int, interval: int) -> Callable:
    """Dependency limiting an endpoint per client IP, whoever is signed in."""

    async def _rate_limit(request: Request) -> None:
        await enforce_rate_limit(request, f"ip:{client_ip(request)}", limit, interval)

    return _rate_limit


def get_optional_user(limit: int, interval: int) -> Callable:
    """Resolve the bearer token, if any.

    `limit`/`interval` apply per IP to callers without a valid token. Signed-in
    callers get the roomier per-user USER_RATE_LIMIT instead.
    """

    async def _get_optional_user(
        request: Request,
        credentials: HTTPAuthorizationCredentials | None = Depends(_bearer),
        db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
    ) -> User | None:
        if credentials is None:
            await enforce_rate_limit(
                request, f"ip:{client_ip(request)}", limit, interval
            )

            return None
        try:
            payload = jwt.decode(
                credentials.credentials,
                settings.JWT_SECRET,
                algorithms=[settings.JWT_ALGORITHM],
            )
            user_id: str = payload["sub"]
        except (JWTError, KeyError):
            raise Unauthorized()

        await enforce_rate_limit(
            request,
            f"user:{user_id}",
            settings.USER_RATE_LIMIT,
            settings.USER_RATE_INTERVAL_SECONDS,
        )

        doc = await db.users.find_one({"_id": ObjectId(user_id)})
        if doc is None:
            raise Unauthorized()

        return User(
            id=str(doc["_id"]),
            email=doc["email"],
            is_paid=doc["is_paid"],
            terms_version=doc.get("terms_version"),
        )

    return _get_optional_user


def get_current_user(limit: int, interval: int) -> Callable:
    async def _get_current_user(
        user: User | None = Depends(get_optional_user(limit, interval)),
    ) -> User:
        if user is None:
            raise Unauthorized()
        return user

    return _get_current_user
