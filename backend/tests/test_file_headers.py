import uuid

import httpx
import pytest

from tests.conftest import FakeDB, FakeStorage

from src.core.legal import TERMS_VERSION
from src.domain.services.file import FileService
from src.domain.services.password import crypt_password

PAYLOAD = b"<script>alert(document.domain)</script>"


async def _upload(client: httpx.AsyncClient, name: str, body: bytes, mime: str) -> str:
    resp = await client.post(
        "/api/file/upload/",
        files={"file": (name, body, mime)},
        data={"terms_version": TERMS_VERSION},
    )
    assert resp.status_code == 200, resp.text
    return str(resp.json()["value"]).rsplit("/view/", 1)[1]


def _assert_hardened(resp: httpx.Response) -> None:
    assert resp.headers["x-content-type-options"] == "nosniff"
    assert "sandbox" in resp.headers["content-security-policy"]


async def test_html_upload_is_served_as_inline_text_plain_with_security_headers(
    client: httpx.AsyncClient, storage: type[FakeStorage]
) -> None:
    short_id = await _upload(client, "x.html", PAYLOAD, "text/html")

    resp = await client.get(f"/api/file/{short_id}/")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    _assert_hardened(resp)
    assert resp.headers["content-disposition"].startswith("inline")
    assert "filename*=UTF-8''x.html" in resp.headers["content-disposition"]
    assert resp.content == PAYLOAD
    stored = [ct for _, ct in storage.objects.values()]
    assert stored
    assert all(ct != "text/html" for ct in stored)


async def test_xml_upload_is_served_as_inline_text_plain_with_security_headers(
    client: httpx.AsyncClient, storage: type[FakeStorage]
) -> None:
    body = b"<?xml version='1.0'?><x:script xmlns:x='http://www.w3.org/1999/xhtml'/>"
    short_id = await _upload(client, "x.xml", body, "application/xml")

    resp = await client.get(f"/api/file/{short_id}/")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    _assert_hardened(resp)
    assert resp.headers["content-disposition"].startswith("inline")
    assert "filename*=UTF-8''x.xml" in resp.headers["content-disposition"]
    assert resp.content == body
    stored = [ct for _, ct in storage.objects.values()]
    assert stored
    assert all("xml" not in ct and ct != "text/html" for ct in stored)


async def test_legacy_html_object_stored_as_text_html_is_still_served_as_text_plain(
    client: httpx.AsyncClient, db: FakeDB, storage: type[FakeStorage]
) -> None:
    key = f"{uuid.uuid4()}.html"
    await db.files.insert_one(
        {"filename": key, "short_id": "legacy1", "original_filename": "old.html"}
    )
    storage.objects[key] = (PAYLOAD, "text/html")

    resp = await client.get("/api/file/legacy1/")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    _assert_hardened(resp)
    assert resp.content == PAYLOAD


@pytest.mark.parametrize(
    ("name", "mime", "expected"),
    [
        ("a.png", "image/png", "image/png"),
        ("a.pdf", "application/pdf", "application/pdf"),
    ],
)
async def test_png_and_pdf_keep_their_type_with_security_headers(
    client: httpx.AsyncClient, name: str, mime: str, expected: str
) -> None:
    short_id = await _upload(client, name, b"data", mime)

    resp = await client.get(f"/api/file/{short_id}/")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == expected
    _assert_hardened(resp)


async def test_unknown_extension_fallback_is_octet_stream_attachment(
    client: httpx.AsyncClient, db: FakeDB, storage: type[FakeStorage]
) -> None:
    await db.files.insert_one({"filename": "abc.exe"})
    storage.objects["abc.exe"] = (b"<svg onload=alert(1)/>", "application/x-msdownload")

    resp = await client.get("/api/file/abc.exe/")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == "application/octet-stream"
    assert resp.headers["content-disposition"].startswith("attachment")
    _assert_hardened(resp)


async def test_password_protected_file_without_header_returns_423(
    client: httpx.AsyncClient, db: FakeDB, storage: type[FakeStorage]
) -> None:
    key = f"{uuid.uuid4()}.txt"
    await db.files.insert_one(
        {
            "filename": key,
            "short_id": "locked1",
            "original_filename": "s.txt",
            "password_hash": crypt_password("secret123"),
        }
    )
    storage.objects[key] = (b"secret", "text/plain; charset=utf-8")

    resp = await client.get("/api/file/locked1/")

    assert resp.status_code == 423


TEXT = "text/plain; charset=utf-8"


@pytest.mark.parametrize(
    ("ext", "expected"),
    [
        ("png", ("image/png", False)),
        ("jpg", ("image/jpeg", False)),
        ("jpeg", ("image/jpeg", False)),
        ("gif", ("image/gif", False)),
        ("webp", ("image/webp", False)),
        ("mp4", ("video/mp4", False)),
        ("webm", ("video/webm", False)),
        ("ogg", ("video/ogg", False)),
        ("mov", ("video/quicktime", False)),
        ("pdf", ("application/pdf", False)),
        ("html", (TEXT, False)),
        ("xml", (TEXT, False)),
        ("txt", (TEXT, False)),
        ("log", (TEXT, False)),
        ("csv", (TEXT, False)),
        ("json", (TEXT, False)),
        ("HTML", (TEXT, False)),
        (".PNG", ("image/png", False)),
        (".html", (TEXT, False)),
        ("svg", (TEXT, False)),
        ("exe", ("application/octet-stream", True)),
        ("", ("application/octet-stream", True)),
    ],
)
def test_safe_content_type_mapping(ext: str, expected: tuple[str, bool]) -> None:
    assert FileService.safe_content_type(ext) == expected


# --------------------------------------------------------------------------
# KAN-73: widened allowlist
# --------------------------------------------------------------------------

OCTET = "application/octet-stream"

EXPECTED_INLINE_MEDIA = {
    "jpg": "image/jpeg", "jpeg": "image/jpeg", "png": "image/png",
    "gif": "image/gif", "webp": "image/webp", "avif": "image/avif",
    "bmp": "image/bmp", "ico": "image/x-icon",
    "mp4": "video/mp4", "m4v": "video/mp4", "webm": "video/webm",
    "ogg": "video/ogg", "mov": "video/quicktime",
    "mp3": "audio/mpeg", "m4a": "audio/mp4", "aac": "audio/aac",
    "wav": "audio/wav", "flac": "audio/flac", "oga": "audio/ogg",
    "opus": "audio/ogg",
    "pdf": "application/pdf",
}  # fmt: skip
EXPECTED_TEXT = {
    "txt", "log", "csv", "tsv", "json", "xml", "html", "htm", "md", "markdown",
    "yaml", "yml", "toml", "ini", "conf", "sql", "srt", "vtt", "css", "svg",
    "c", "h", "cpp", "hpp", "cs", "java", "go", "rs", "kt", "swift",
}  # fmt: skip
EXPECTED_ATTACHMENT = {
    "heic", "heif", "tif", "tiff", "mkv", "avi", "wmv", "3gp", "docx", "xlsx",
    "pptx", "odt", "ods", "odp", "epub", "zip", "7z", "rar", "tar", "gz", "tgz",
    "bz2", "xz",
}  # fmt: skip
EXPECTED_ALLOWED = set(EXPECTED_INLINE_MEDIA) | EXPECTED_TEXT | EXPECTED_ATTACHMENT


def _expected(ext: str) -> tuple[str, bool]:
    if ext in EXPECTED_INLINE_MEDIA:
        return EXPECTED_INLINE_MEDIA[ext], False
    if ext in EXPECTED_TEXT:
        return TEXT, False
    return OCTET, True


def test_allowlist_is_pinned_to_the_literal_list() -> None:
    # Keep in sync with ALLOWED_EXTENSIONS in frontend/src/utils/fileTypes.test.js.
    assert dict(FileService.INLINE_MEDIA) == EXPECTED_INLINE_MEDIA
    assert set(FileService.TEXT) == EXPECTED_TEXT
    assert set(FileService.ATTACHMENT) == EXPECTED_ATTACHMENT
    assert set(FileService.ALLOWED) == EXPECTED_ALLOWED
    assert len(EXPECTED_ALLOWED) == 21 + 30 + 23


def test_allowlist_tables_do_not_overlap() -> None:
    assert not set(FileService.INLINE_MEDIA) & FileService.TEXT
    assert not set(FileService.INLINE_MEDIA) & FileService.ATTACHMENT
    assert not FileService.TEXT & FileService.ATTACHMENT


@pytest.mark.parametrize("ext", sorted(EXPECTED_ALLOWED))
def test_safe_content_type_for_every_allowed_extension(ext: str) -> None:
    assert FileService.safe_content_type(ext) == _expected(ext)
    assert FileService.safe_content_type(ext.upper()) == _expected(ext)
    assert FileService.safe_content_type(f".{ext}") == _expected(ext)


@pytest.mark.parametrize("ext", ["exe", "docm", "rtf", "py", "bogus", "mp3x"])
def test_safe_content_type_unknown_is_octet_stream_attachment(ext: str) -> None:
    assert FileService.safe_content_type(ext) == (OCTET, True)


@pytest.mark.parametrize(
    ("name", "body", "content_type", "attachment"),
    [
        ("song.mp3", b"ID3", "audio/mpeg", False),
        ("pic.svg", b"<svg onload=alert(1)/>", TEXT, False),
        ("doc.docx", b"PK\x03\x04", OCTET, True),
        ("pack.zip", b"PK\x03\x04", OCTET, True),
        ("readme.md", b"# hi", TEXT, False),
    ],
)
async def test_new_types_are_served_with_safe_headers(
    client: httpx.AsyncClient,
    name: str,
    body: bytes,
    content_type: str,
    attachment: bool,
) -> None:
    short_id = await _upload(client, name, body, "application/octet-stream")

    resp = await client.get(f"/api/file/{short_id}/")

    assert resp.status_code == 200
    assert resp.headers["content-type"] == content_type
    disposition = resp.headers["content-disposition"]
    assert disposition.startswith("attachment" if attachment else "inline")
    assert f"filename*=UTF-8''{name}" in disposition
    _assert_hardened(resp)
    assert resp.content == body
