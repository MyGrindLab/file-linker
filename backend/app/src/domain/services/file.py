import logging
import re
import uuid as uuid_lib
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from bson import ObjectId
from fastapi import UploadFile
from motor.motor_asyncio import AsyncIOMotorDatabase

from src.core.exceptions import (
    BadRequest,
    FileNotFound,
    FileTooLarge,
    Forbidden,
    Gone,
    Locked,
    NotFound,
    PreconditionRequired,
    Unauthorized,
)
from src.core.legal import AUDIT_RETENTION_DAYS, TERMS_VERSION
from src.core.rate_limit import Attempts
from src.core.settings import settings
from src.domain.dataclasses.file import FileDownload, Uploader
from src.domain.schemas.file import FileInfo, FileList
from src.domain.schemas.link import Link
from src.domain.schemas.user import User
from src.domain.services.password import crypt_password, verify_password
from src.infrastructure.storage.client import AsyncStorageClient

logger = logging.getLogger(__name__)

_B62 = "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz"

# One plain byte range. Anything else is ignored and gets the whole file, which
# the HTTP spec allows.
_BYTE_RANGE = re.compile(r"bytes=(\d+-\d*|-\d+)")


def _uuid_to_base62(uid: uuid_lib.UUID) -> str:
    n = uid.int
    result = []
    while n:
        result.append(_B62[n % 62])
        n //= 62
    return "".join(reversed(result))


def _new_storage_key(extension: str) -> str:
    """Random, and unrelated to the public short_id, which must not reveal it."""
    return f"{uuid_lib.uuid4()}.{extension}"


def _audit_purge_at(expires_at: datetime | None) -> datetime | None:
    """When an upload record may go: AUDIT_RETENTION_DAYS after its file does.

    None for permanent files; delete/replace set it then (see _retire_audit).
    """
    if expires_at is None:
        return None
    return expires_at + timedelta(days=AUDIT_RETENTION_DAYS)


_CONSENT_REQUIRED = "Please accept the Terms of Service to upload."


class FileService:
    # Upload allowlist. Only formats a browser renders without running script get
    # their real MIME and are served inline. svg and html are plain text: the
    # frontend previews through blob URLs, which take the app's origin, so live
    # markup there could run as us. Executables, scripts, macro/legacy Office
    # formats, rtf and disk images are left out on purpose.
    # The frontend mirrors these lists in frontend/src/utils/fileTypes.js.
    INLINE_MEDIA: dict[str, str] = {
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "png": "image/png",
        "gif": "image/gif",
        "webp": "image/webp",
        "avif": "image/avif",
        "bmp": "image/bmp",
        "ico": "image/x-icon",
        "mp4": "video/mp4",
        "m4v": "video/mp4",
        "webm": "video/webm",
        "ogg": "video/ogg",
        "mov": "video/quicktime",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "aac": "audio/aac",
        "wav": "audio/wav",
        "flac": "audio/flac",
        "oga": "audio/ogg",
        "opus": "audio/ogg",
        "pdf": "application/pdf",
    }
    TEXT: frozenset[str] = frozenset(
        {
            "txt", "log", "csv", "tsv", "json", "xml", "html", "htm", "md",
            "markdown", "yaml", "yml", "toml", "ini", "conf", "sql", "srt", "vtt",
            "css", "svg", "c", "h", "cpp", "hpp", "cs", "java", "go", "rs", "kt",
            "swift",
        }
    )  # fmt: skip
    ATTACHMENT: frozenset[str] = frozenset(
        {
            "heic", "heif", "tif", "tiff", "mkv", "avi", "wmv", "3gp", "docx",
            "xlsx", "pptx", "odt", "ods", "odp", "epub", "zip", "7z", "rar", "tar",
            "gz", "tgz", "bz2", "xz",
        }
    )  # fmt: skip
    ALLOWED: frozenset[str] = frozenset(INLINE_MEDIA) | TEXT | ATTACHMENT

    _TEXT_CONTENT_TYPE: str = "text/plain; charset=utf-8"
    _FALLBACK_CONTENT_TYPE: str = "application/octet-stream"

    @classmethod
    def safe_content_type(cls, extension: str) -> tuple[str, bool]:
        """Map an extension to (content_type, as_attachment) via a fixed allowlist.

        Unknown extensions (e.g. legacy stored keys) fall back to an
        octet-stream attachment.
        """
        ext = extension.lower().lstrip(".")
        if ext in cls.INLINE_MEDIA:
            return cls.INLINE_MEDIA[ext], False
        if ext in cls.TEXT:
            return cls._TEXT_CONTENT_TYPE, False
        return cls._FALLBACK_CONTENT_TYPE, True

    def __init__(self) -> None:
        self._storage = AsyncStorageClient()

    def _validate_extension(self, filename: str) -> str:
        """Return the lowercased last extension, or raise if it isn't allowed.

        Rejects names without a dot, dotfiles (".env"), and a trailing dot.
        """
        parts = filename.rsplit(".", 1)
        if len(parts) != 2 or not parts[0] or not parts[1]:
            raise BadRequest(detail="This file type isn't supported.")
        extension = parts[1].lower()
        if extension not in self.ALLOWED:
            raise BadRequest(detail="This file type isn't supported.")
        return extension

    def _tier_limits(self, user: User | None) -> tuple[int, int | None]:
        if user is None:
            return settings.ANON_MAX_SIZE_BYTES, settings.ANON_TTL_DAYS
        if user.is_paid:
            return settings.PAID_MAX_SIZE_BYTES, None  # permanent
        return settings.REGISTERED_MAX_SIZE_BYTES, settings.REGISTERED_TTL_DAYS

    @staticmethod
    def _is_expired(record: dict[str, Any]) -> bool:
        expires_at = record.get("expires_at")
        if expires_at is None:
            return False
        if expires_at.tzinfo is None:  # Mongo returns naive UTC datetimes
            expires_at = expires_at.replace(tzinfo=UTC)
        return bool(expires_at <= datetime.now(UTC))

    async def _owned(
        self,
        short_id: str,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
    ) -> dict[str, Any]:
        record = await db.files.find_one({"short_id": short_id, "user_id": user.id})
        if record is None or record.get("is_active", True) is False:
            raise NotFound(detail="File not found")
        return record

    @staticmethod
    async def _require_consent(
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User | None,
        uploader: Uploader,
    ) -> Literal["form", "account"]:
        """Raise 428 unless the current Terms were accepted; say how.

        Writes nothing: `_record_consent` saves a form acceptance on the account
        once the upload has succeeded.
        """
        if uploader.terms_version == TERMS_VERSION:
            return "form"
        if user is not None and user.terms_version == TERMS_VERSION:
            return "account"
        raise PreconditionRequired(detail=_CONSENT_REQUIRED)

    @staticmethod
    async def _record_consent(
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User | None,
        uploader: Uploader,
    ) -> None:
        """Save a form acceptance on the account, so signed-in users are asked
        only once per Terms version. Call only after the upload succeeded.

        Best effort: the file is already live and its upload record holds the
        acceptance, so a failure here must not turn a success into a 500 (the
        retry would duplicate the file). The user is just asked again next time.
        """
        if user is None or user.terms_version == TERMS_VERSION:
            return
        if uploader.terms_version != TERMS_VERSION:
            return
        try:
            await db.users.update_one(
                {"_id": ObjectId(user.id)},
                {
                    "$set": {
                        "terms_version": TERMS_VERSION,
                        "terms_accepted_at": datetime.now(UTC),
                        "terms_accepted_ip": uploader.ip,
                    }
                },
            )
        except Exception:
            logger.warning("Failed to record Terms acceptance for user %s", user.id)

    @staticmethod
    def _audit_doc(
        *,
        file_id: ObjectId,
        short_id: str,
        user: User | None,
        event: Literal["upload", "replace"],
        storage_key: str,
        original_filename: str,
        size_bytes: int,
        uploader: Uploader,
        accepted_via: Literal["form", "account"],
        expires_at: datetime | None,
    ) -> dict[str, Any]:
        return {
            "file_id": file_id,
            "short_id": short_id,
            "user_id": user.id if user else None,
            "event": event,
            "storage_key": storage_key,
            "original_filename": original_filename,
            "size_bytes": size_bytes,
            "uploader_ip": uploader.ip,
            "uploader_user_agent": uploader.user_agent,
            "terms_version": TERMS_VERSION,
            "terms_accepted_via": accepted_via,
            "created_at": datetime.now(UTC),
            "purge_at": _audit_purge_at(expires_at),
        }

    @staticmethod
    async def _retire_audit(
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        file_id: ObjectId,
        keep: ObjectId | None = None,
    ) -> None:
        """Start the retention clock on a file's upload records, now that the
        content they describe is gone. Never extends one already due sooner."""
        cutoff = datetime.now(UTC) + timedelta(days=AUDIT_RETENTION_DAYS)
        query: dict[str, Any] = {
            "file_id": file_id,
            "$or": [{"purge_at": None}, {"purge_at": {"$gt": cutoff}}],
        }
        if keep is not None:
            query["_id"] = {"$ne": keep}
        await db.upload_audit.update_many(query, {"$set": {"purge_at": cutoff}})

    async def _discard_upload(
        self,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        storage_key: str,
        audit_id: ObjectId,
    ) -> None:
        """Undo an upload whose records couldn't be written: the stored object
        and, if it got that far, its upload record. Best effort: the caller
        re-raises the original error either way."""
        try:
            await self._storage.delete(storage_key)
        except Exception:
            logger.warning("Failed to delete orphan %s from S3", storage_key)
        try:
            await db.upload_audit.delete_one({"_id": audit_id})
        except Exception:
            logger.warning("Failed to delete upload record %s", audit_id)

    async def upload(
        self,
        file: UploadFile,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User | None,
        uploader: Uploader,
        password: str | None = None,
    ) -> Link:
        if not file.filename:
            raise BadRequest(detail="No filename")

        password = password.strip() if password else None

        if password is not None and user is None:
            raise Unauthorized()

        extension = self._validate_extension(file.filename)

        max_size, ttl_days = self._tier_limits(user)

        size = file.size or 0
        if size > max_size:
            raise FileTooLarge()

        accepted_via = await self._require_consent(db, user, uploader)

        filename = _new_storage_key(extension)
        short_id = _uuid_to_base62(uuid_lib.uuid4())
        content_type, _ = self.safe_content_type(extension)
        file_id = ObjectId()
        now = datetime.now(UTC)
        expires_at = now + timedelta(days=ttl_days) if ttl_days is not None else None

        await self._storage.upload(filename, file, content_type)

        # The upload record goes in first: a live file must never lack one.
        audit_id = ObjectId()
        audit = self._audit_doc(
            file_id=file_id,
            short_id=short_id,
            user=user,
            event="upload",
            storage_key=filename,
            original_filename=file.filename,
            size_bytes=size,
            uploader=uploader,
            accepted_via=accepted_via,
            expires_at=expires_at,
        )

        # Anything failing from here on would orphan the stored object.
        try:
            await db.upload_audit.insert_one({"_id": audit_id, **audit})
            await db.files.insert_one(
                {
                    "_id": file_id,
                    "filename": filename,
                    "short_id": short_id,
                    "original_filename": file.filename,
                    "user_id": user.id if user else None,
                    "size_bytes": size,
                    "password_hash": crypt_password(password) if password else None,
                    "expires_at": expires_at,
                    "uploaded_at": now,
                }
            )
        except Exception:
            await self._discard_upload(db, filename, audit_id)
            raise

        await self._record_consent(db, user, uploader)

        return Link(value=f"{settings.DOMAIN}/view/{short_id}")

    async def retrieve(
        self,
        short_id: str,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        password: str | None = None,
        client_ip: str | None = None,
        byte_range: str | None = None,
    ) -> FileDownload:
        """Open a file for download. The caller must close `stored`."""
        record = await db.files.find_one({"short_id": short_id})
        if record is None:
            # Links from before short ids existed use the storage key.
            record = await db.files.find_one({"filename": short_id, "short_id": None})
        if record is None:
            raise NotFound(detail="File not found")

        if record.get("is_active", True) is False:
            raise Gone(detail="Link is no longer active")

        if self._is_expired(record):
            raise Gone(detail="Link has expired")

        if record.get("password_hash"):
            if password is None:
                raise Locked(detail="Password required")
            attempts = Attempts("file", str(record["_id"]), client_ip)
            await attempts.spend()
            if not verify_password(password, record["password_hash"]):
                raise Forbidden(detail="Invalid password")
            await attempts.succeed()

        if byte_range and not _BYTE_RANGE.fullmatch(byte_range):
            byte_range = None

        storage_key = record["filename"]
        try:
            stored = await self._storage.retrieve(storage_key, byte_range)
        except FileNotFound:
            raise NotFound(detail="File not found") from None
        extension = storage_key.rsplit(".", 1)[-1] if "." in storage_key else ""
        content_type, as_attachment = self.safe_content_type(extension)

        return FileDownload(
            filename=record.get("original_filename", storage_key),
            content_type=content_type,
            as_attachment=as_attachment,
            stored=stored,
        )

    async def list_files(
        self,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
        limit: int,
        offset: int,
    ) -> FileList:
        query = {"user_id": user.id, "is_active": {"$ne": False}}

        cursor = db.files.find(query).sort("uploaded_at", -1).skip(offset).limit(limit)
        items = [FileInfo.from_record(record) async for record in cursor]
        total = await db.files.count_documents(query)

        return FileList(items=items, total=total)

    async def replace_content(
        self,
        short_id: str,
        file: UploadFile,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
        uploader: Uploader,
    ) -> FileInfo:
        record = await self._owned(short_id, db, user)

        # The cleanup job deletes expired objects, so content written to an
        # expired record could vanish at any moment.
        if self._is_expired(record):
            raise Gone(detail="Link has expired")

        if not file.filename:
            raise BadRequest(detail="No filename")

        new_extension = self._validate_extension(file.filename)

        max_size, _ = self._tier_limits(user)

        size = file.size or 0
        if size > max_size:
            raise FileTooLarge()

        accepted_via = await self._require_consent(db, user, uploader)

        # Always a new key: until the record is updated, the link keeps serving
        # the old content, whole, whatever fails on the way.
        old_key = record["filename"]
        new_key = _new_storage_key(new_extension)
        content_type, _ = self.safe_content_type(new_extension)

        await self._storage.upload(new_key, file, content_type)

        # Recorded before the swap, so the new content is never live unrecorded.
        audit_id = ObjectId()
        audit = self._audit_doc(
            file_id=record["_id"],
            short_id=short_id,
            user=user,
            event="replace",
            storage_key=new_key,
            original_filename=file.filename,
            size_bytes=size,
            uploader=uploader,
            accepted_via=accepted_via,
            expires_at=record.get("expires_at"),
        )
        updated_fields = {
            "filename": new_key,
            "original_filename": file.filename,
            "size_bytes": size,
            "updated_at": datetime.now(UTC),
        }

        try:
            await db.upload_audit.insert_one({"_id": audit_id, **audit})
            await db.files.update_one({"_id": record["_id"]}, {"$set": updated_fields})
        except Exception:
            # The record still points at old_key; don't orphan the new object.
            await self._discard_upload(db, new_key, audit_id)
            raise

        # The old content is gone now; its records start their retention clock.
        await self._retire_audit(db, record["_id"], keep=audit_id)

        await self._record_consent(db, user, uploader)

        try:
            await self._storage.delete(old_key)
        except Exception:
            logger.warning("Failed to delete %s from S3", old_key)

        return FileInfo.from_record({**record, **updated_fields})

    async def set_password(
        self,
        short_id: str,
        password: str,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
    ) -> None:
        record = await self._owned(short_id, db, user)

        await db.files.update_one(
            {"_id": record["_id"]},
            {"$set": {"password_hash": crypt_password(password)}},
        )

    async def remove_password(
        self,
        short_id: str,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
    ) -> None:
        record = await self._owned(short_id, db, user)

        await db.files.update_one(
            {"_id": record["_id"]},
            {"$set": {"password_hash": None}},
        )

    async def delete(
        self,
        short_id: str,
        db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
        user: User,
    ) -> None:
        record = await self._owned(short_id, db, user)

        # Delete the object first and let a storage failure propagate: the record
        # then stays active and the owner can retry. Deactivating anyway would
        # strand the object, since cleanup only looks at expires_at.
        try:
            await self._storage.delete(record["filename"])
        except FileNotFound:
            pass  # already gone — nothing to strand

        await db.files.update_one(
            {"_id": record["_id"]},
            {"$set": {"is_active": False, "deactivated_at": datetime.now(UTC)}},
        )

        await self._retire_audit(db, record["_id"])
