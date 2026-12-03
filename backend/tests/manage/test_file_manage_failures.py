"""Failure paths for replace/delete: storage errors must never strand an S3
object, and expired records can't be written to."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient, FakeStorageClient

UploadFn = Callable[..., Awaitable[str]]


class StorageDown(Exception):
    pass


async def test_delete_keeps_record_active_when_s3_delete_fails(
    client_a: AuthedClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short_id = await upload_file(client_a.client)
    key = (await db.files.find_one({"short_id": short_id}))["filename"]

    real_delete = fake_storage.delete

    async def failing_delete(filename: str, bucket: str | None = None) -> None:
        raise StorageDown

    monkeypatch.setattr(fake_storage, "delete", failing_delete)

    # The in-process transport re-raises app exceptions; a real server sends 500.
    with pytest.raises(StorageDown):
        await client_a.client.delete(f"/api/file/{short_id}/")

    record = await db.files.find_one({"short_id": short_id})
    assert record.get("is_active", True) is True
    assert key in fake_storage.objects

    # Once storage recovers, the owner can retry and the delete completes.
    monkeypatch.setattr(fake_storage, "delete", real_delete)
    response = await client_a.client.delete(f"/api/file/{short_id}/")
    assert response.status_code == 204
    assert key not in fake_storage.objects


async def test_delete_succeeds_when_s3_object_already_gone(
    client_a: AuthedClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)
    key = (await db.files.find_one({"short_id": short_id}))["filename"]
    del fake_storage.objects[key]

    response = await client_a.client.delete(f"/api/file/{short_id}/")

    assert response.status_code == 204
    record = await db.files.find_one({"short_id": short_id})
    assert record["is_active"] is False


async def test_replace_content_on_expired_link_returns_410(
    client_a: AuthedClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client, content=b"original")
    await db.files.update_one(
        {"short_id": short_id},
        {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}},
    )
    key = (await db.files.find_one({"short_id": short_id}))["filename"]

    response = await client_a.client.put(
        f"/api/file/{short_id}/content/",
        files={"file": ("new.txt", b"new content", "text/plain")},
    )

    assert response.status_code == 410
    assert fake_storage.objects[key][0] == b"original"


async def test_replace_content_removes_new_object_when_db_update_fails(
    client_a: AuthedClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short_id = await upload_file(client_a.client, filename="a.txt", content=b"old")
    old_key = (await db.files.find_one({"short_id": short_id}))["filename"]

    async def failing_update(*args: Any, **kwargs: Any) -> None:
        raise StorageDown

    # Patch the collection class: attribute access may build a new wrapper.
    monkeypatch.setattr(type(db.files), "update_one", failing_update)

    with pytest.raises(StorageDown):
        await client_a.client.put(
            f"/api/file/{short_id}/content/",
            files={"file": ("b.png", b"\x89PNG new", "image/png")},
        )

    # Only the original object remains, and it is untouched.
    assert set(fake_storage.objects) == {old_key}
    assert fake_storage.objects[old_key][0] == b"old"
