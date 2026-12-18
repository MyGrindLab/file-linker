import logging
from datetime import UTC, datetime

from apscheduler.schedulers.asyncio import AsyncIOScheduler
from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.exceptions import FileNotFound
from src.core.settings import settings
from src.infrastructure.storage.client import AsyncStorageClient

logger = logging.getLogger(__name__)


async def cleanup_expired_files(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    storage: AsyncStorageClient,
) -> None:
    """Delete expired files, each record only once its object is really gone.

    Every worker runs this; deleting the same file twice is harmless.
    """
    deleted = failed = 0

    async for record in db.files.find(
        {"expires_at": {"$lt": datetime.now(UTC), "$ne": None}}
    ):
        try:
            await storage.delete(record.get("filename", ""))
        except FileNotFound:
            pass
        except Exception:
            # Keep the record: it is the only thing that knows the object exists,
            # and the next run retries it.
            logger.warning("Failed to delete %s from S3", record.get("filename"))
            failed += 1
            continue

        await db.files.delete_one({"_id": record["_id"]})
        deleted += 1

    if deleted or failed:
        logger.info("Cleanup: removed %d expired file(s), %d failed", deleted, failed)


def create_scheduler(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    storage: AsyncStorageClient,
) -> AsyncIOScheduler:
    scheduler = AsyncIOScheduler()
    scheduler.add_job(
        cleanup_expired_files,
        "interval",
        args=[db, storage],
        hours=settings.CLEANUP_INTERVAL_HOURS,
    )
    return scheduler
