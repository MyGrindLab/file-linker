"""AsyncStorageClient against a tiny S3 lookalike, over real HTTP.

Checks what a faked client can't: that errors are told apart, that big files go
through in parts, and that neither direction holds the whole file in memory.
"""

import re
import threading
import tracemalloc
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, StreamingResponse
from starlette.routing import Route

from src.core.exceptions import FileNotFound, RangeNotSatisfiable, StorageUnavailable
from src.core.settings import settings
from src.infrastructure.storage.client import AsyncStorageClient

MB = 1024 * 1024
BIG = 100 * MB


class FakeS3:
    """Counts uploaded bytes instead of keeping them; serves zeros."""

    def __init__(self) -> None:
        self.sizes = {"big.mp4": BIG, "ten.txt": 10}
        self.calls: list[str] = []
        self.fail_part: int | None = None
        self.down = False

    def _error(self, code: str, status: int) -> Response:
        return Response(f"<Error><Code>{code}</Code></Error>", status)

    async def handle(self, request: Request) -> Response:
        if self.down:
            return self._error("AccessDenied", 403)
        key = request.path_params["key"]
        query = request.query_params
        if request.method == "GET":
            return self._get(key, request.headers.get("range"))
        if request.method == "DELETE":
            self.calls.append("abort" if "uploadId" in query else "delete")
            return Response(status_code=204)
        if request.method == "POST" and "uploads" in query:
            self.calls.append("create")
            return Response(
                "<InitiateMultipartUploadResult><UploadId>u1</UploadId>"
                "</InitiateMultipartUploadResult>"
            )
        if request.method == "POST":
            self.calls.append("complete")
            parts = re.findall(rb"<PartNumber>(\d+)</PartNumber>", await request.body())
            self.completed_parts = [int(p) for p in parts]
            return Response("<CompleteMultipartUploadResult/>")

        size = 0
        async for chunk in request.stream():
            size += len(chunk)
        if "partNumber" in query:
            self.calls.append("part")
            if int(query["partNumber"]) == self.fail_part:
                return self._error("AccessDenied", 403)
            self.sizes[key] = self.sizes.get(key, 0) + size
        else:
            self.calls.append("put")
            self.sizes[key] = size
        return Response(headers={"ETag": '"e"'})

    def _get(self, key: str, byte_range: str | None) -> Response:
        if key not in self.sizes:
            return self._error("NoSuchKey", 404)
        total = size = self.sizes[key]
        headers = {}
        if byte_range:
            first, last = byte_range.removeprefix("bytes=").split("-")
            start, end = int(first), min(int(last or total), total - 1)
            if start >= total:
                return self._error("InvalidRange", 416)
            size = end - start + 1
            headers["Content-Range"] = f"bytes {start}-{end}/{total}"

        async def zeros() -> AsyncIterator[bytes]:
            left = size
            while left:
                chunk = bytes(min(left, 64 * 1024))
                left -= len(chunk)
                yield chunk

        headers["Content-Length"] = str(size)
        return StreamingResponse(zeros(), 206 if byte_range else 200, headers)


class Zeros:
    """An upload of `size` bytes that is never in memory as a whole."""

    def __init__(self, size: int) -> None:
        self._left = size

    async def read(self, size: int = -1) -> bytes:
        chunk = bytes(min(size, self._left))
        self._left -= len(chunk)
        return chunk


@pytest.fixture
def s3(monkeypatch: pytest.MonkeyPatch) -> Iterator[FakeS3]:
    fake = FakeS3()
    route = Route(
        "/{bucket}/{key}", fake.handle, methods=["GET", "PUT", "POST", "DELETE"]
    )
    config = uvicorn.Config(
        Starlette(routes=[route]), port=0, log_level="critical", lifespan="off"
    )
    server = uvicorn.Server(config)
    started = threading.Event()
    real_startup = server.startup

    async def startup(*args: Any, **kwargs: Any) -> None:
        await real_startup(*args, **kwargs)
        started.set()

    monkeypatch.setattr(server, "startup", startup)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    assert started.wait(10)
    port = server.servers[0].sockets[0].getsockname()[1]
    monkeypatch.setattr(settings, "STORAGE_PATH", f"http://127.0.0.1:{port}")
    yield fake
    server.should_exit = True
    thread.join(10)


async def test_small_upload_is_a_single_put(s3: FakeS3) -> None:
    await AsyncStorageClient().upload("a.txt", Zeros(5))

    assert s3.calls == ["put"]
    assert s3.sizes["a.txt"] == 5


@pytest.mark.parametrize("size", [8 * MB, 16 * MB, 20 * MB])
async def test_large_upload_arrives_complete_in_parts(s3: FakeS3, size: int) -> None:
    await AsyncStorageClient().upload("a.mp4", Zeros(size))

    assert s3.sizes["a.mp4"] == size
    parts = s3.calls.count("part")
    assert s3.calls == ["create", *["part"] * parts, "complete"]
    assert s3.completed_parts == list(range(1, parts + 1))


async def test_failed_part_aborts_the_upload(s3: FakeS3) -> None:
    s3.fail_part = 2

    with pytest.raises(StorageUnavailable):
        await AsyncStorageClient().upload("a.mp4", Zeros(20 * MB))

    assert s3.calls[-1] == "abort"
    assert "complete" not in s3.calls


async def test_range_is_passed_through(s3: FakeS3) -> None:
    stored = await AsyncStorageClient().retrieve("ten.txt", "bytes=2-5")
    body = b"".join([c async for c in stored.chunks])
    await stored.close()

    assert stored.content_range == "bytes 2-5/10"
    assert len(body) == stored.size == 4


async def test_errors_are_told_apart(
    s3: FakeS3, monkeypatch: pytest.MonkeyPatch
) -> None:
    client = AsyncStorageClient()
    with pytest.raises(FileNotFound):
        await client.retrieve("missing.txt")
    with pytest.raises(RangeNotSatisfiable):
        await client.retrieve("ten.txt", "bytes=99-")
    s3.down = True
    with pytest.raises(StorageUnavailable):
        await client.retrieve("ten.txt")
    # Nothing listens there
    monkeypatch.setattr(settings, "STORAGE_PATH", "http://127.0.0.1:1")
    with pytest.raises(StorageUnavailable):
        await client.retrieve("ten.txt")


async def test_100_mb_never_sits_in_memory(s3: FakeS3) -> None:
    client = AsyncStorageClient()
    tracemalloc.start()
    try:
        stored = await client.retrieve("big.mp4")
        received = 0
        async for chunk in stored.chunks:
            received += len(chunk)
        await stored.close()
        _, download_peak = tracemalloc.get_traced_memory()

        tracemalloc.reset_peak()
        await client.upload("up.mp4", Zeros(BIG))
        _, upload_peak = tracemalloc.get_traced_memory()
    finally:
        tracemalloc.stop()

    assert received == BIG
    assert s3.sizes["up.mp4"] == BIG
    assert download_peak < 20 * MB
    assert upload_peak < 50 * MB
