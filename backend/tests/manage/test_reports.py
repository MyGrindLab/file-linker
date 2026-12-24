"""Abuse reports: who can be reported, what is stored, what is logged."""

import logging
from collections.abc import Awaitable, Callable
from typing import Any

import pytest
from httpx import AsyncClient
from motor.motor_asyncio import AsyncIOMotorDatabase

from tests.manage.conftest import AuthedClient

UploadFn = Callable[..., Awaitable[str]]
REPORTER_EMAIL = "reporter@example.com"


async def _report(
    client: AsyncClient, short_id: str, **body: Any
) -> Any:
    body.setdefault("reason", "illegal")
    return await client.post(f"/api/file/{short_id}/report/", json=body)


async def test_report_of_active_file_is_accepted_and_stored(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)
    file_id = (await db.files.find_one({"short_id": short_id}))["_id"]

    response = await _report(
        client,
        short_id,
        reason="malware",
        details="  looks bad  ",
        reporter_email=REPORTER_EMAIL,
    )

    assert response.status_code == 202
    assert response.json() == {"detail": "Report received"}
    doc = await db.reports.find_one({})
    assert doc["short_id"] == short_id
    assert doc["file_id"] == file_id
    assert doc["reason"] == "malware"
    assert doc["details"] == "looks bad"
    assert doc["reporter_email"] == REPORTER_EMAIL
    assert doc["reporter_ip"] == "127.0.0.1"
    assert doc["status"] == "open"
    assert doc["created_at"] is not None


async def test_report_without_optional_fields_stores_none(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)

    response = await _report(client, short_id, details="   ")

    assert response.status_code == 202
    doc = await db.reports.find_one({})
    assert doc["details"] is None
    assert doc["reporter_email"] is None


async def test_report_of_password_protected_file_needs_no_password(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
) -> None:
    short_id = await upload_file(client_a.client, password="secret-pw")

    response = await _report(client, short_id)

    assert response.status_code == 202
    assert response.json() == {"detail": "Report received"}


async def test_report_of_deleted_file_is_accepted(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
) -> None:
    short_id = await upload_file(client_a.client)
    await client_a.client.delete(f"/api/file/{short_id}/")

    assert (await _report(client, short_id)).status_code == 202


async def test_report_of_hard_deleted_file_uses_the_upload_record(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
) -> None:
    short_id = await upload_file(client_a.client)
    file_id = (await db.files.find_one({"short_id": short_id}))["_id"]
    # What the cleanup job leaves behind once a file has expired.
    await db.files.delete_one({"short_id": short_id})

    response = await _report(client, short_id, reason="copyright")

    assert response.status_code == 202
    doc = await db.reports.find_one({})
    assert doc["file_id"] == file_id
    assert doc["short_id"] == short_id


async def test_report_of_unknown_file_returns_404(
    client: AsyncClient, db: AsyncIOMotorDatabase  # type: ignore[type-arg]
) -> None:
    response = await _report(client, "neverissued")

    assert response.status_code == 404
    assert await db.reports.count_documents({}) == 0


@pytest.mark.parametrize(
    "body",
    [
        {"reason": "spam"},
        {},
        {"reason": "other", "details": "x" * 2001},
        {"reason": "other", "reporter_email": "not-an-email"},
    ],
)
async def test_invalid_report_body_returns_422(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    body: dict[str, Any],
) -> None:
    short_id = await upload_file(client_a.client)

    response = await client.post(f"/api/file/{short_id}/report/", json=body)

    assert response.status_code == 422
    assert await db.reports.count_documents({}) == 0


async def test_details_at_the_limit_are_accepted(
    client: AsyncClient, client_a: AuthedClient, upload_file: UploadFn
) -> None:
    short_id = await upload_file(client_a.client)

    assert (await _report(client, short_id, details="x" * 2000)).status_code == 202


async def test_csam_report_is_logged_as_warning_with_ids_only(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    db: AsyncIOMotorDatabase,  # type: ignore[type-arg]
    caplog: pytest.LogCaptureFixture,
) -> None:
    short_id = await upload_file(client_a.client)

    with caplog.at_level(logging.INFO):
        response = await _report(
            client,
            short_id,
            reason="csam",
            details="private details",
            reporter_email=REPORTER_EMAIL,
        )

    assert response.status_code == 202
    report_id = (await db.reports.find_one({}))["_id"]
    records = [r for r in caplog.records if "report" in r.getMessage().lower()]
    assert len(records) == 1
    assert records[0].levelno == logging.WARNING
    message = records[0].getMessage()
    assert message == f"CSAM report {report_id} for file {short_id}"
    for private in ("127.0.0.1", REPORTER_EMAIL, "private details"):
        assert private not in caplog.text


async def test_other_reasons_log_at_info(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
    caplog: pytest.LogCaptureFixture,
) -> None:
    short_id = await upload_file(client_a.client)

    with caplog.at_level(logging.INFO):
        await _report(client, short_id, reason="sexual")

    records = [r for r in caplog.records if "report" in r.getMessage().lower()]
    assert [r.levelno for r in records] == [logging.INFO]


async def test_report_response_reveals_nothing_about_the_file(
    client: AsyncClient,
    client_a: AuthedClient,
    upload_file: UploadFn,
) -> None:
    short_id = await upload_file(client_a.client, filename="secret-name.txt")

    response = await _report(client, short_id)

    assert "secret-name" not in response.text
    assert short_id not in response.text
    assert response.json() == {"detail": "Report received"}
