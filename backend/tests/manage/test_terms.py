"""Terms of Service consent, the upload audit trail, and what must never leak."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from bson import ObjectId
from httpx import ASGITransport, AsyncClient
from mongomock_motor import AsyncMongoMockClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from main import app
from tests.manage.conftest import AuthedClient, FakeStorageClient

from src.core.legal import AUDIT_RETENTION_DAYS, TERMS_VERSION
from src.core.security import create_access_token
from src.domain.schemas.file import FileInfo
from src.infrastructure.database.indexes import ensure_indexes
from src.infrastructure.database.mongo import get_db

CONSENT_MESSAGE = "Please accept the Terms of Service to upload."
TERMS = {"terms_version": TERMS_VERSION}
FILE = {"file": ("a.txt", b"hello", "text/plain")}
NINETY_DAYS = timedelta(days=AUDIT_RETENTION_DAYS)
CLIENT_IP = "127.0.0.1"  # httpx's ASGITransport default client address


def _utc(value: datetime) -> datetime:
    """mongomock hands datetimes back naive; they are UTC."""
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _near(value: datetime | None, expected: datetime) -> bool:
    assert value is not None
    return abs(_utc(value) - expected) < timedelta(seconds=30)


async def _user_without_terms(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    *,
    version: str | None = None,
    is_paid: bool = False,
) -> tuple[AsyncClient, str]:
    doc: dict[str, Any] = {
        "email": "old@example.com",
        "password": None,
        "oauth_provider": None,
        "oauth_id": None,
        "is_paid": is_paid,
        "stripe_customer_id": None,
        "created_at": datetime.now(UTC),
    }
    if version is not None:
        doc["terms_version"] = version
    user_id = str((await db.users.insert_one(doc)).inserted_id)
    ac = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test",
        headers={
            "Authorization": f"Bearer {create_access_token(user_id, is_paid)}",
            "User-Agent": "pytest-agent",
        },
    )
    return ac, user_id


# --- upload: anonymous -------------------------------------------------------


@pytest.mark.parametrize("data", [{}, {"terms_version": "2020-01-01"}])
async def test_anonymous_upload_without_current_terms_returns_428(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
    data: dict[str, str],
) -> None:
    response = await client.post("/api/file/upload/", files=FILE, data=data)

    assert response.status_code == 428
    assert response.json() == {"error": CONSENT_MESSAGE}
    assert fake_storage.objects == {}
    assert await db.files.count_documents({}) == 0
    assert await db.upload_audit.count_documents({}) == 0


async def test_anonymous_upload_with_terms_writes_audit_record(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files=FILE,
        data=TERMS,
        headers={"User-Agent": "x" * 600},
    )

    assert response.status_code == 200, response.text
    short_id = response.json()["value"].rsplit("/", 1)[-1]
    record = await db.files.find_one({"short_id": short_id})
    audit = await db.upload_audit.find_one({"short_id": short_id})
    assert audit is not None
    assert audit["file_id"] == record["_id"]
    assert audit["user_id"] is None
    assert audit["event"] == "upload"
    assert audit["storage_key"] == record["filename"]
    assert audit["original_filename"] == "a.txt"
    assert audit["size_bytes"] == 5
    assert audit["uploader_ip"] == CLIENT_IP
    assert audit["uploader_user_agent"] == "x" * 512
    assert audit["terms_version"] == TERMS_VERSION
    assert audit["terms_accepted_via"] == "form"
    assert _utc(audit["purge_at"]) == _utc(record["expires_at"]) + NINETY_DAYS


async def test_disallowed_extension_without_consent_is_still_400(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": ("malware.exe", b"binary", "application/octet-stream")},
    )

    assert response.status_code == 400


# --- upload: signed in -------------------------------------------------------


async def test_accepted_account_uploads_without_the_field(
    client_a: AuthedClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    response = await client_a.client.post("/api/file/upload/", files=FILE)

    assert response.status_code == 200, response.text
    audit = await db.upload_audit.find_one({})
    assert audit["terms_accepted_via"] == "account"
    assert audit["user_id"] == client_a.user_id
    assert audit["terms_version"] == TERMS_VERSION


@pytest.mark.parametrize("stale", [None, "2020-01-01"])
async def test_ticking_the_box_records_acceptance_on_the_account(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
    stale: str | None,
) -> None:
    ac, user_id = await _user_without_terms(db, version=stale)
    async with ac:
        bare = await ac.post("/api/file/upload/", files=FILE)
        assert bare.status_code == 428
        assert bare.json() == {"error": CONSENT_MESSAGE}

        response = await ac.post("/api/file/upload/", files=FILE, data=TERMS)

    assert response.status_code == 200, response.text
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    assert user["terms_version"] == TERMS_VERSION
    assert _near(user["terms_accepted_at"], datetime.now(UTC))
    assert user["terms_accepted_ip"] == CLIENT_IP
    audit = await db.upload_audit.find_one({})
    assert audit["terms_accepted_via"] == "form"
    assert audit["uploader_user_agent"] == "pytest-agent"


# --- purge_at rules ----------------------------------------------------------


async def test_pro_upload_has_no_purge_until_deleted(
    client_a_paid: AuthedClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    response = await client_a_paid.client.post("/api/file/upload/", files=FILE)
    short_id = response.json()["value"].rsplit("/", 1)[-1]
    assert (await db.files.find_one({"short_id": short_id}))["expires_at"] is None
    assert (await db.upload_audit.find_one({}))["purge_at"] is None

    deleted = await client_a_paid.client.delete(f"/api/file/{short_id}/")

    assert deleted.status_code == 204
    audit = await db.upload_audit.find_one({})
    assert _near(audit["purge_at"], datetime.now(UTC) + NINETY_DAYS)


async def test_delete_never_extends_an_earlier_purge(
    client_a: AuthedClient,
    upload_file: Callable[..., Awaitable[str]],
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)
    soon = datetime.now(UTC) + timedelta(days=1)
    await db.upload_audit.update_one({}, {"$set": {"purge_at": soon}})

    await client_a.client.delete(f"/api/file/{short_id}/")

    audit = await db.upload_audit.find_one({})
    assert _near(audit["purge_at"], soon)


# --- replace -----------------------------------------------------------------


async def test_replace_without_current_terms_returns_428_and_touches_nothing(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    ac, _ = await _user_without_terms(db, version="2020-01-01")
    async with ac:
        uploaded = await ac.post("/api/file/upload/", files=FILE, data=TERMS)
        short_id = uploaded.json()["value"].rsplit("/", 1)[-1]
        # Stale again, as if the Terms changed after the first upload.
        await db.users.update_many({}, {"$set": {"terms_version": "2020-01-01"}})
        objects_before = dict(fake_storage.objects)

        response = await ac.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.txt", b"new", "text/plain")},
        )

    assert response.status_code == 428
    assert response.json() == {"error": CONSENT_MESSAGE}
    assert fake_storage.objects == objects_before
    assert await db.upload_audit.count_documents({}) == 1


async def test_replace_of_unknown_file_is_404_before_the_consent_check(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    ac, _ = await _user_without_terms(db)
    async with ac:
        response = await ac.put("/api/file/nope/content/", files=FILE)

    assert response.status_code == 404


async def test_replace_on_permanent_file_caps_old_record_and_leaves_new_open(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    ac, _ = await _user_without_terms(db, version=TERMS_VERSION, is_paid=True)
    async with ac:
        uploaded = await ac.post("/api/file/upload/", files=FILE)
        short_id = uploaded.json()["value"].rsplit("/", 1)[-1]
        assert (await db.upload_audit.find_one({}))["purge_at"] is None

        response = await ac.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.txt", b"new", "text/plain")},
        )

    assert response.status_code == 200, response.text
    old = await db.upload_audit.find_one({"event": "upload"})
    new = await db.upload_audit.find_one({"event": "replace"})
    assert _near(old["purge_at"], datetime.now(UTC) + NINETY_DAYS)
    assert new["original_filename"] == "b.txt"
    assert new["terms_accepted_via"] == "account"
    assert new["file_id"] == old["file_id"]
    # The permanent file is still live, so its new record has no purge date.
    assert new["purge_at"] is None


async def test_replace_on_expiring_file_sets_purge_from_expiry(
    client_a: AuthedClient,
    upload_file: Callable[..., Awaitable[str]],
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)
    record = await db.files.find_one({"short_id": short_id})

    response = await client_a.client.put(
        f"/api/file/{short_id}/content/",
        files={"file": ("b.txt", b"new", "text/plain")},
        data=TERMS,
    )

    assert response.status_code == 200, response.text
    new = await db.upload_audit.find_one({"event": "replace"})
    assert _utc(new["purge_at"]) == _utc(record["expires_at"]) + NINETY_DAYS
    # Capped, never extended: the old record is due no later than its own date.
    old = await db.upload_audit.find_one({"event": "upload"})
    assert _utc(old["purge_at"]) <= _utc(record["expires_at"]) + NINETY_DAYS


# --- _discard_upload ---------------------------------------------------------


async def test_failed_file_insert_discards_storage_object_and_audit(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class DbDown(Exception):
        pass

    class BrokenFiles:
        async def insert_one(self, *args: object, **kwargs: object) -> None:
            raise DbDown

    class DbProxy:
        files = BrokenFiles()

        def __getattr__(self, name: str) -> Any:
            return getattr(db, name)

    app.dependency_overrides[get_db] = lambda: DbProxy()

    with pytest.raises(DbDown):
        await client.post("/api/file/upload/", files=FILE, data=TERMS)

    assert fake_storage.objects == {}
    assert await db.upload_audit.count_documents({}) == 0


class _DbDown(Exception):
    pass


class _BrokenAudit:
    async def insert_one(self, *args: object, **kwargs: object) -> None:
        raise _DbDown


def _db_with_broken_audit(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> Any:
    class DbProxy:
        upload_audit = _BrokenAudit()

        def __getattr__(self, name: str) -> Any:
            return getattr(db, name)

    return DbProxy()


async def test_failed_audit_insert_on_upload_discards_storage_object(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    ac, user_id = await _user_without_terms(db)
    app.dependency_overrides[get_db] = lambda: _db_with_broken_audit(db)

    async with ac:
        with pytest.raises(_DbDown):
            await ac.post("/api/file/upload/", files=FILE, data=TERMS)

    assert fake_storage.objects == {}
    assert await db.files.count_documents({}) == 0
    # The upload failed, so the account was not marked as having accepted.
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    assert "terms_version" not in user


async def test_failed_audit_insert_on_replace_keeps_old_content(
    client_a: AuthedClient,
    upload_file: Callable[..., Awaitable[str]],
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    short_id = await upload_file(client_a.client)
    record = await db.files.find_one({"short_id": short_id})
    objects_before = dict(fake_storage.objects)
    app.dependency_overrides[get_db] = lambda: _db_with_broken_audit(db)

    with pytest.raises(_DbDown):
        await client_a.client.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.txt", b"new", "text/plain")},
            data=TERMS,
        )

    # The new object is removed and the link still serves the old content.
    assert fake_storage.objects == objects_before
    after = await db.files.find_one({"short_id": short_id})
    assert after["filename"] == record["filename"]


def _db_with_broken_users(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> Any:
    """Every users.update_one fails; reads (auth) still work."""

    class BrokenUsers:
        async def update_one(self, *args: object, **kwargs: object) -> None:
            raise _DbDown

        def __getattr__(self, name: str) -> Any:
            return getattr(db.users, name)

    class DbProxy:
        users = BrokenUsers()

        def __getattr__(self, name: str) -> Any:
            return getattr(db, name)

    return DbProxy()


async def test_failed_consent_save_does_not_fail_a_live_upload(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    ac, user_id = await _user_without_terms(db)
    app.dependency_overrides[get_db] = lambda: _db_with_broken_users(db)

    async with ac:
        response = await ac.post("/api/file/upload/", files=FILE, data=TERMS)

    assert response.status_code == 200, response.text
    assert await db.files.count_documents({}) == 1
    audit = await db.upload_audit.find_one({})
    assert audit["terms_accepted_via"] == "form"
    assert "Failed to record Terms acceptance" in caplog.text
    user = await db.users.find_one({"_id": ObjectId(user_id)})
    assert "terms_version" not in user


async def test_failed_consent_save_on_replace_still_caps_old_records(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    ac, _ = await _user_without_terms(db, version="2020-01-01", is_paid=True)
    async with ac:
        uploaded = await ac.post("/api/file/upload/", files=FILE, data=TERMS)
        short_id = uploaded.json()["value"].rsplit("/", 1)[-1]
        # Stale again, so the replace has a form acceptance to save.
        await db.users.update_many({}, {"$set": {"terms_version": "2020-01-01"}})
        app.dependency_overrides[get_db] = lambda: _db_with_broken_users(db)

        response = await ac.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.txt", b"new", "text/plain")},
            data=TERMS,
        )

    assert response.status_code == 200, response.text
    old = await db.upload_audit.find_one({"event": "upload"})
    assert _near(old["purge_at"], datetime.now(UTC) + NINETY_DAYS)


# --- indexes -----------------------------------------------------------------


async def test_upload_audit_and_reports_indexes() -> None:
    mongo: AsyncMongoMockClient = AsyncMongoMockClient()
    database = mongo["idx"]
    await ensure_indexes(database)

    audit = await database.upload_audit.index_information()
    by_key = {tuple(v["key"][0]): v for v in audit.values()}
    assert by_key[("purge_at", 1)]["expireAfterSeconds"] == 0
    assert ("short_id", 1) in by_key
    assert ("file_id", 1) in by_key
    reports = await database.reports.index_information()
    assert ("short_id", 1) in {tuple(v["key"][0]) for v in reports.values()}


# --- no leaks ----------------------------------------------------------------

SECRET_KEYS = {"uploader_ip", "uploader_user_agent", "terms_accepted_ip"}


def _scan(value: object, path: str = "$") -> list[str]:
    """Paths of forbidden keys or of the client IP anywhere in a JSON value."""
    found: list[str] = []
    if isinstance(value, dict):
        for key, item in value.items():
            if key in SECRET_KEYS:
                found.append(f"{path}.{key}")
            found += _scan(item, f"{path}.{key}")
    elif isinstance(value, list):
        for i, item in enumerate(value):
            found += _scan(item, f"{path}[{i}]")
    elif isinstance(value, str) and CLIENT_IP in value:
        found.append(path)
    return found


async def test_no_response_leaks_uploader_data(
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    fake_storage: FakeStorageClient,
) -> None:
    ac, _ = await _user_without_terms(db)
    async with ac:
        upload = await ac.post("/api/file/upload/", files=FILE, data=TERMS)
        short_id = upload.json()["value"].rsplit("/", 1)[-1]
        mine = await ac.get("/api/file/my/")
        replaced = await ac.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.txt", b"new", "text/plain")},
        )
        me = await ac.get("/api/user/me/")

    for response in (upload, mine, replaced, me):
        assert response.status_code == 200, response.text
        assert _scan(response.json()) == [], response.text
        assert CLIENT_IP not in response.text
    assert me.json()["terms_version"] == TERMS_VERSION
    assert me.json()["terms_accepted_at"] is not None


def test_file_info_exposes_only_the_allowlisted_fields() -> None:
    assert set(FileInfo.model_fields) == {
        "short_id",
        "original_filename",
        "size_bytes",
        "uploaded_at",
        "expires_at",
        "has_password",
        "is_active",
        "link",
    }
