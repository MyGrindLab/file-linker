"""Regression tests for the pre-existing upload/retrieve paths."""

from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta

import pytest
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient

from src.core.legal import TERMS_VERSION
from src.core.settings import settings

TERMS = {"terms_version": TERMS_VERSION}


async def test_anonymous_upload_succeeds_and_returns_view_link(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": ("sample.txt", b"hello world", "text/plain")},
        data=TERMS,
    )

    assert response.status_code == 200, response.text
    link = response.json()["value"]
    assert link.startswith(f"{settings.DOMAIN}/view/")
    short_id = link.rsplit("/", 1)[-1]
    assert short_id


async def test_upload_disallowed_extension_returns_400(client: AsyncClient) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": ("malware.exe", b"binary", "application/octet-stream")},
        data=TERMS,
    )

    assert response.status_code == 400


async def test_upload_oversized_returns_413(
    client: AsyncClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "ANON_MAX_SIZE_BYTES", 5)

    response = await client.post(
        "/api/file/upload/",
        files={"file": ("big.txt", b"too many bytes", "text/plain")},
        data=TERMS,
    )

    assert response.status_code == 413


async def test_upload_with_password_while_anonymous_returns_401(
    client: AsyncClient,
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": ("secret.txt", b"content", "text/plain")},
        data={**TERMS, "password": "abcd1234"},
    )

    assert response.status_code == 401


async def test_authenticated_upload_with_password_sets_has_password(
    client_a: AuthedClient,
) -> None:
    upload_response = await client_a.client.post(
        "/api/file/upload/",
        files={"file": ("secret.txt", b"content", "text/plain")},
        data={**TERMS, "password": "abcd1234"},
    )
    assert upload_response.status_code == 200, upload_response.text
    short_id = upload_response.json()["value"].rsplit("/", 1)[-1]

    list_response = await client_a.client.get("/api/file/my/")
    item = next(i for i in list_response.json()["items"] if i["short_id"] == short_id)
    assert item["has_password"] is True


async def test_retrieve_returns_bytes_content_type_and_disposition(
    client: AsyncClient,
) -> None:
    upload_response = await client.post(
        "/api/file/upload/",
        files={"file": ("sample.txt", b"hello world", "text/plain")},
        data=TERMS,
    )
    short_id = upload_response.json()["value"].rsplit("/", 1)[-1]

    response = await client.get(f"/api/file/{short_id}/")

    assert response.status_code == 200
    assert response.content == b"hello world"
    assert response.headers["content-type"].startswith("text/plain")
    assert (
        response.headers["content-disposition"] == "inline; filename*=UTF-8''sample.txt"
    )


async def test_retrieve_unknown_short_id_returns_404(client: AsyncClient) -> None:
    response = await client.get("/api/file/does-not-exist/")
    assert response.status_code == 404


async def test_retrieve_expired_link_returns_410(
    client: AsyncClient,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    upload_file: Callable[..., Awaitable[str]],
) -> None:
    short_id = await upload_file(client)
    await db.files.update_one(
        {"short_id": short_id},
        {"$set": {"expires_at": datetime.now(UTC) - timedelta(seconds=1)}},
    )
    response = await client.get(f"/api/file/{short_id}/")
    assert response.status_code == 410


async def test_retrieve_not_yet_expired_link_still_serves(
    client: AsyncClient,
    upload_file: Callable[..., Awaitable[str]],
) -> None:
    # Anonymous uploads always get an expires_at in the future.
    short_id = await upload_file(client)
    response = await client.get(f"/api/file/{short_id}/")
    assert response.status_code == 200


REJECTED_NAMES = [
    "a.exe", "a.msi", "a.bat", "a.cmd", "a.sh", "a.ps1", "a.js", "a.vbs",
    "a.jar", "a.apk", "a.dmg", "a.docm", "a.xlsm", "a.pptm", "a.doc", "a.rtf",
    "a.py", "a.iso", "report.pdf.exe", "pdf", ".json", "file.", ".env", "a.EXE",
]  # fmt: skip


@pytest.mark.parametrize("name", REJECTED_NAMES)
async def test_upload_rejects_unsupported_names_with_message(
    client: AsyncClient, name: str
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": (name, b"data", "application/octet-stream")},
        data=TERMS,
    )

    assert response.status_code == 400
    assert response.json()["error"] == "This file type isn't supported."


@pytest.mark.parametrize("name", ["evil.exe.pdf", "PHOTO.JPG", "song.MP3", "a.b.docx"])
async def test_upload_accepts_names_by_last_extension_case_insensitive(
    client: AsyncClient, name: str
) -> None:
    response = await client.post(
        "/api/file/upload/",
        files={"file": (name, b"data", "application/octet-stream")},
        data=TERMS,
    )

    assert response.status_code == 200, response.text
