from datetime import UTC, datetime
from typing import Any

from fastapi import BackgroundTasks
from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from src.core.exceptions import BadRequest, PreconditionRequired, Unauthorized
from src.core.legal import TERMS_VERSION
from src.core.rate_limit import Attempts
from src.domain.schemas.email import EmailCheck, normalize_email
from src.domain.schemas.user import User
from src.domain.services.password import crypt_password, verify_password
from src.infrastructure.email.sender import send_code_to_email, verify_email_code


def _to_user(doc: dict[str, Any]) -> User:
    return User(id=str(doc["_id"]), email=doc["email"], is_paid=doc["is_paid"])


class AuthService:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._db = db

    async def register(
        self,
        email: str,
        password: str,
        bg: BackgroundTasks,
        *,
        terms_version: str | None,
        client_ip: str | None = None,
    ) -> None:
        if terms_version != TERMS_VERSION:
            raise PreconditionRequired(
                detail="Please accept the Terms of Service to create an account."
            )

        existing = await self._db.users.find_one({"email": email})
        if existing is not None:
            raise BadRequest(detail="Email already registered")

        now = datetime.now(UTC)
        doc = {
            "email": email,
            "password": crypt_password(password),
            "oauth_provider": None,
            "oauth_id": None,
            "is_paid": False,
            "is_verified": False,
            "stripe_customer_id": None,
            "created_at": now,
            "terms_version": terms_version,
            "terms_accepted_at": now,
            "terms_accepted_ip": client_ip,
        }
        try:
            await self._db.users.insert_one(doc)
        except DuplicateKeyError:  # lost a race with a concurrent sign-up
            raise BadRequest(detail="Email already registered") from None
        await send_code_to_email(email, bg)

    async def resend_code(self, email: str, bg: BackgroundTasks) -> None:
        """Send a new code if the account is waiting for one; say nothing if not."""
        doc = await self._db.users.find_one({"email": email})
        if doc is not None and not doc.get("is_verified", True):
            await send_code_to_email(email, bg)

    async def verify_email(
        self, data: EmailCheck, client_ip: str | None = None
    ) -> User:
        attempts = Attempts("verify-email", data.email, client_ip)
        await attempts.spend()
        await verify_email_code(data)
        await attempts.succeed()

        doc = await self._db.users.find_one({"email": data.email})
        if doc is None:
            raise BadRequest(detail="User not found")

        await self._db.users.update_one(
            {"_id": doc["_id"]}, {"$set": {"is_verified": True}}
        )
        return _to_user(doc)

    async def login(
        self, email: str, password: str, client_ip: str | None = None
    ) -> User:
        attempts = Attempts("login", email, client_ip)
        await attempts.spend()

        doc = await self._db.users.find_one({"email": email})

        if doc is None or not doc.get("password"):
            raise Unauthorized(detail="Invalid credentials")

        if not verify_password(password, doc["password"]):
            raise Unauthorized(detail="Invalid credentials")

        await attempts.succeed()

        if not doc.get("is_verified", True):
            raise Unauthorized(detail="Email not verified. Please check your inbox.")

        return _to_user(doc)

    async def find_or_create_oauth_user(
        self, email: str | None, provider: str, oauth_id: str
    ) -> User:
        """Sign in through an OAuth provider.

        `email` must be one the provider has verified, or None. It is what links
        the login to an existing account, so an unverified one would let anyone
        claim somebody else's.
        """
        identity = {"oauth_provider": provider, "oauth_id": oauth_id}
        doc = await self._db.users.find_one(identity)
        if doc is not None:
            return _to_user(doc)

        if email is not None:
            email = normalize_email(email)
            doc = await self._db.users.find_one({"email": email})
            if doc is not None:
                return await self._link(doc, identity)

        new_doc = {
            # Without a verified address the account still needs a unique one.
            "email": email or f"{oauth_id}@{provider}.invalid",
            "password": None,
            **identity,
            "is_paid": False,
            "is_verified": True,
            "stripe_customer_id": None,
            "created_at": datetime.now(UTC),
        }
        try:
            await self._db.users.insert_one(new_doc)
        except DuplicateKeyError:  # created by a concurrent request
            doc = await self._db.users.find_one({"email": new_doc["email"]})
            if doc is None:
                raise
            return await self._link(doc, identity)
        return _to_user(new_doc)

    async def _link(self, doc: dict[str, Any], identity: dict[str, str]) -> User:
        if not doc.get("is_verified", True):
            # Whoever registered this never proved the address is theirs; the
            # OAuth user just did. Drop the password, or that person could wait
            # for the account to be verified and then walk in.
            await self._db.users.update_one(
                {"_id": doc["_id"]},
                {"$set": {**identity, "password": None, "is_verified": True}},
            )
        return _to_user(doc)
