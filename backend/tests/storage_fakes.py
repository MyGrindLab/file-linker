"""What the in-memory storage fakes return from `retrieve()`."""

from collections.abc import AsyncIterator

from src.core.exceptions import RangeNotSatisfiable
from src.domain.dataclasses.file import StoredFile


def stored_file(body: bytes, byte_range: str | None = None) -> StoredFile:
    """Behaves like S3 for a single `bytes=` range."""
    total = len(body)
    content_range = None
    if byte_range:
        first, last = byte_range.removeprefix("bytes=").split("-")
        start = int(first) if first else max(total - int(last), 0)
        end = min(int(last), total - 1) if first and last else total - 1
        if start >= total:
            raise RangeNotSatisfiable
        content_range = f"bytes {start}-{end}/{total}"
        body = body[start : end + 1]

    async def chunks() -> AsyncIterator[bytes]:
        yield body

    async def close() -> None:
        pass

    return StoredFile(chunks(), len(body), close, content_range)
