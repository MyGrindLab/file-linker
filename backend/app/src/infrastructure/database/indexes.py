import logging

from motor.motor_asyncio import AsyncIOMotorDatabase
from pymongo.errors import DuplicateKeyError

from src.domain.schemas.email import normalize_email

logger = logging.getLogger(__name__)


async def _normalize_stored_emails(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    """Bring emails saved before normalization to the form lookups now use."""
    query = {"email": {"$regex": r"[A-Z]|^\s|\s$"}}
    async for user in db.users.find(query, {"email": 1}):
        email = normalize_email(user["email"])
        clash = await db.users.find_one({"email": email, "_id": {"$ne": user["_id"]}})
        if clash is None:
            try:
                await db.users.update_one(
                    {"_id": user["_id"]}, {"$set": {"email": email}}
                )
                continue
            except DuplicateKeyError:
                pass
        # Which account to keep is a human's decision, so leave both untouched.
        # Ids only: emails don't belong in logs.
        logger.error(
            "User %s has the same email as another account, ignoring case. "
            "It can't sign in with a password until the two are resolved.",
            user["_id"],
        )


async def ensure_indexes(db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
    """Create the indexes. Safe to run on every start, from several workers."""
    await db.files.create_index("short_id", unique=True, sparse=True)
    await db.files.create_index([("user_id", 1), ("uploaded_at", -1)])

    # Mongo's TTL monitor removes a record once purge_at passes; null (a
    # permanent file still online) is never removed.
    await db.upload_audit.create_index("purge_at", expireAfterSeconds=0)
    await db.upload_audit.create_index("short_id")
    await db.upload_audit.create_index("file_id")  # FileService._retire_audit

    await db.reports.create_index("short_id")

    await _normalize_stored_emails(db)
    try:
        await db.users.create_index("email", unique=True)
    except DuplicateKeyError:
        # Refusing to start would take the whole site down over old data.
        logger.error(
            "users.email has duplicates, so its unique index was NOT created and "
            "concurrent sign-ups can still add more. Resolve them and restart."
        )
