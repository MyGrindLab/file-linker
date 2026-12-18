"""Streaming downloads, body limits, storage keys, outages and the cleanup job."""

from collections.abc import AsyncIterator, Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import FakeStorageClient

from src.core.exceptions import StorageUnavailable
from src.core.settings import settings
from src.domain.services.file import _B62
from src.infrastructure.scheduler.cleanup import cleanup_expired_files

UploadFn = Callable[..., Awaitable[str]]
BODY = b"0123456789"


@pytest.mark.parametrize(
    ("header", "content", "content_range"),
    [
        ("bytes=2-5", b"2345", "bytes 2-5/10"),
        ("bytes=7-", b"789", "bytes 7-9/10"),
        ("bytes=-3", b"789", "bytes 7-9/10"),
    ],
)
async def test_range_request_returns_206(
    client: AsyncClient,
    upload_file: UploadFn,
    header: str,
    content: bytes,
    content_range: str,
) -> None:
    short_id = await upload_file(client, content=BODY)

    response = await client.get(f"/api/file/{short_id}/", headers={"Range": header})

    assert response.status_code == 206
    assert response.content == content
    assert response.headers["content-range"] == content_range
    assert response.headers["content-length"] == str(len(content))


@pytest.mark.parametrize(
    "headers",
    [
        {},
        {"Range": "bytes=0-1,4-5"},
        {"Range": "lines=1-2"},
        {"Range": "bytes=2-5", "If-Range": '"old"'},
    ],
)
async def test_anything_but_a_plain_range_gets_the_whole_file(
    client: AsyncClient, upload_file: UploadFn, headers: dict[str, str]
) -> None:
    short_id = await upload_file(client, content=BODY)

    response = await client.get(f"/api/file/{short_id}/", headers=headers)

    assert response.status_code == 200
    assert response.content == BODY
    assert response.headers["accept-ranges"] == "bytes"


async def test_range_past_the_end_is_416(
    client: AsyncClient, upload_file: UploadFn
) -> None:
    short_id = await upload_file(client, content=BODY)
    response = await client.get(
        f"/api/file/{short_id}/", headers={"Range": "bytes=99-"}
    )
    assert response.status_code == 416


async def test_storage_outage_is_not_a_404(
    client: AsyncClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short_id = await upload_file(client)

    async def broken(*args: Any) -> None:
        raise StorageUnavailable

    monkeypatch.setattr(fake_storage, "retrieve", broken)

    assert (await client.get(f"/api/file/{short_id}/")).status_code == 503


async def test_storage_key_cannot_be_used_or_derived(
    client: AsyncClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client)
    key = (await db.files.find_one({"short_id": short_id}))["filename"]

    decoded = 0
    for char in short_id:
        decoded = decoded * 62 + _B62.index(char)
    assert f"{decoded:032x}" != key.split(".")[0].replace("-", "")
    assert (await client.get(f"/api/file/{key}/")).status_code == 404


async def test_object_without_a_record_is_not_served(
    client: AsyncClient, fake_storage: FakeStorageClient
) -> None:
    fake_storage.objects["orphan.txt"] = (b"x", "text/plain")
    assert (await client.get("/api/file/orphan.txt/")).status_code == 404


async def test_link_from_before_short_ids_still_works(
    client: AsyncClient,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    fake_storage.objects["old.txt"] = (b"x", "text/plain")
    await db.files.insert_one({"filename": "old.txt"})
    assert (await client.get("/api/file/old.txt/")).status_code == 200


@pytest.mark.parametrize("chunked", [True, False])
async def test_oversized_body_is_refused_before_it_is_read(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch, chunked: bool
) -> None:
    monkeypatch.setattr(settings, "ANON_MAX_SIZE_BYTES", 10)
    mb = 1024 * 1024
    sent = 0

    async def body() -> AsyncIterator[bytes]:
        nonlocal sent
        yield (
            b'--b\r\nContent-Disposition: form-data; name="file"; filename="a.txt"'
            b"\r\n\r\n"
        )
        for _ in range(50):
            sent += 1
            yield bytes(mb)

    headers = {"Content-Type": "multipart/form-data; boundary=b"}
    if not chunked:
        headers["Content-Length"] = str(50 * mb)

    response = await client.post("/api/file/upload/", content=body(), headers=headers)

    assert response.status_code == 413
    assert response.json() == {"error": "File Too Large"}
    assert sent <= (3 if chunked else 0)


async def _expire(db: AsyncIOMotorDatabase, short_id: str) -> str:  # type: ignore[type-arg]
    past = datetime.now(UTC) - timedelta(seconds=1)
    await db.files.update_one({"short_id": short_id}, {"$set": {"expires_at": past}})
    key: str = (await db.files.find_one({"short_id": short_id}))["filename"]
    return key


async def test_cleanup_removes_only_expired_files(
    client: AsyncClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    kept = await upload_file(client)
    await _expire(db, await upload_file(client))

    await cleanup_expired_files(db, fake_storage)  # type: ignore[arg-type]

    assert [f["short_id"] async for f in db.files.find()] == [kept]
    assert len(fake_storage.objects) == 1


async def test_cleanup_keeps_the_record_until_storage_deletes_the_object(
    client: AsyncClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stuck = await _expire(db, await upload_file(client))
    await _expire(db, await upload_file(client))
    real_delete = fake_storage.delete

    async def flaky(filename: str) -> None:
        if filename == stuck:
            raise StorageUnavailable
        await real_delete(filename)

    with monkeypatch.context() as patch:
        patch.setattr(fake_storage, "delete", flaky)
        await cleanup_expired_files(db, fake_storage)  # type: ignore[arg-type]
    # One failure doesn't stop the rest
    assert [f["filename"] async for f in db.files.find()] == [stuck]

    await cleanup_expired_files(db, fake_storage)  # type: ignore[arg-type]
    assert await db.files.count_documents({}) == 0
    assert fake_storage.objects == {}


async def test_cleanup_drops_the_record_when_the_object_is_already_gone(
    client: AsyncClient,
    upload_file: UploadFn,
    fake_storage: FakeStorageClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    await _expire(db, await upload_file(client))
    fake_storage.objects.clear()

    await cleanup_expired_files(db, fake_storage)  # type: ignore[arg-type]

    assert await db.files.count_documents({}) == 0
