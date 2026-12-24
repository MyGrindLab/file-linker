from collections.abc import AsyncIterator, Awaitable, Callable
from dataclasses import dataclass


@dataclass
class StoredFile:
    """An open storage object. Read `chunks`, then always `close()`."""

    chunks: AsyncIterator[bytes]
    size: int  # of what `chunks` yields, so of the range when one was asked for
    close: Callable[[], Awaitable[None]]
    content_range: str | None = None  # set only when part of the file is served


@dataclass
class FileDownload:
    filename: str
    content_type: str
    as_attachment: bool
    stored: StoredFile


@dataclass(frozen=True)
class Uploader:
    """Who sent an upload, for the abuse record. Never goes into a response."""

    ip: str
    user_agent: str
    terms_version: str | None  # what the form said; None if the field was absent
