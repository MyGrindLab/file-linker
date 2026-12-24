import logging
from datetime import UTC, datetime

from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.exceptions import NotFound
from src.domain.schemas.report import ReportCreate, ReportReason

logger = logging.getLogger(__name__)


class ReportService:
    def __init__(self, db: AsyncIOMotorDatabase) -> None:  # type: ignore[type-arg]
        self._db = db

    async def create(
        self, short_id: str, body: ReportCreate, ip: str, user_agent: str
    ) -> None:
        """File an abuse report.

        Works for expired, deleted and password-protected files alike, and tells
        the reporter nothing about the file. A short_id we never issued is 404.
        """
        record = await self._db.files.find_one({"short_id": short_id}, {"_id": 1})
        if record is None:
            # Expired files leave the collection; their upload record stays.
            record = await self._db.upload_audit.find_one(
                {"short_id": short_id}, {"file_id": 1}
            )
            file_id = record.get("file_id") if record else None
        else:
            file_id = record["_id"]
        if record is None:
            raise NotFound(detail="File not found")

        result = await self._db.reports.insert_one(
            {
                "short_id": short_id,
                "file_id": file_id,
                "reason": body.reason.value,
                "details": body.details,
                "reporter_email": body.reporter_email,
                "reporter_ip": ip,
                "reporter_user_agent": user_agent,
                "created_at": datetime.now(UTC),
                "status": "open",
            }
        )

        # Ids only: reporter details don't belong in logs.
        if body.reason is ReportReason.CSAM:
            logger.warning("CSAM report %s for file %s", result.inserted_id, short_id)
        else:
            logger.info(
                "%s report %s for file %s", body.reason, result.inserted_id, short_id
            )
