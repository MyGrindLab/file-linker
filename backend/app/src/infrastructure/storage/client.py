import logging
from collections.abc import AsyncIterator, Iterator
from contextlib import AsyncExitStack, contextmanager, suppress
from typing import Any, Protocol

import aioboto3
from botocore.config import Config as BotoCoreConfig
from botocore.exceptions import BotoCoreError, ClientError

from src.core.exceptions import (
    FileNotFound,
    RangeNotSatisfiable,
    StorageUnavailable,
)
from src.core.settings import settings
from src.domain.dataclasses.file import StoredFile

logger = logging.getLogger(__name__)

# At most one part of an upload, or one chunk of a download, is in memory.
_PART_BYTES = 8 * 1024 * 1024
_CHUNK_BYTES = 64 * 1024


class AsyncReadable(Protocol):
    async def read(self, size: int = -1) -> bytes: ...


@contextmanager
def _storage_errors(action: str) -> Iterator[None]:
    """Tell "no such file" apart from storage being broken."""
    try:
        yield
    except ClientError as e:
        code = e.response.get("Error", {}).get("Code")
        if code in ("NoSuchKey", "404"):
            raise FileNotFound from e
        if code == "InvalidRange":
            raise RangeNotSatisfiable from e
        logger.exception("Storage refused to %s: %s", action, code)
        raise StorageUnavailable from e
    except BotoCoreError as e:
        logger.exception("Storage unreachable, could not %s", action)
        raise StorageUnavailable from e


class AsyncStorageClient:
    def __init__(self) -> None:
        self._session = aioboto3.Session()

    def _client(self) -> Any:
        return self._session.client(
            service_name="s3",
            endpoint_url=settings.STORAGE_PATH,
            aws_access_key_id=settings.STORAGE_USER,
            aws_secret_access_key=settings.STORAGE_PASS,
            config=BotoCoreConfig(
                signature_version="s3v4",
                connect_timeout=10,
                read_timeout=10,
                retries={"max_attempts": 3},
            ),
        )

    async def upload(
        self,
        filename: str,
        source: AsyncReadable,
        content_type: str = "application/octet-stream",
        bucket: str = settings.STORAGE_BUCKET,
    ) -> str:
        target = {"Bucket": bucket, "Key": filename}
        with _storage_errors("upload"):
            async with self._client() as s3:
                part = await source.read(_PART_BYTES)
                if len(part) < _PART_BYTES:
                    await s3.put_object(**target, Body=part, ContentType=content_type)
                else:
                    await self._upload_parts(s3, target, part, source, content_type)
        return filename

    # Not aioboto3's upload_fileobj: that one queues the whole file in memory.
    async def _upload_parts(
        self,
        s3: Any,
        target: dict[str, str],
        part: bytes,
        source: AsyncReadable,
        content_type: str,
    ) -> None:
        created = await s3.create_multipart_upload(**target, ContentType=content_type)
        upload = {**target, "UploadId": created["UploadId"]}
        done: list[dict[str, Any]] = []
        try:
            while part:
                number = len(done) + 1
                sent = await s3.upload_part(**upload, PartNumber=number, Body=part)
                receipt = {k: sent[k] for k in ("ETag", "ChecksumCRC32") if k in sent}
                done.append({**receipt, "PartNumber": number})
                part = await source.read(_PART_BYTES)
            await s3.complete_multipart_upload(
                **upload, MultipartUpload={"Parts": done}
            )
        except BaseException:  # cancellation too: unfinished parts use up space
            with suppress(Exception):
                await s3.abort_multipart_upload(**upload)
            raise

    async def retrieve(
        self,
        filename: str,
        byte_range: str | None = None,
        bucket: str = settings.STORAGE_BUCKET,
    ) -> StoredFile:
        """Open a file. The caller must `close()` the result."""
        request = {"Bucket": bucket, "Key": filename}
        if byte_range:
            request["Range"] = byte_range

        # The connection has to outlive this call, until the body has been sent.
        async with AsyncExitStack() as stack:
            with _storage_errors("read"):
                s3 = await stack.enter_async_context(self._client())
                response = await s3.get_object(**request)
            body = response["Body"]
            stack.callback(body.close)
            connection = stack.pop_all()

        async def chunks() -> AsyncIterator[bytes]:
            async for chunk in body.iter_chunks(_CHUNK_BYTES):
                yield chunk

        return StoredFile(
            chunks=chunks(),
            size=response["ContentLength"],
            content_range=response.get("ContentRange"),
            close=connection.aclose,
        )

    async def delete(
        self, filename: str, bucket: str = settings.STORAGE_BUCKET
    ) -> None:
        with _storage_errors("delete"):
            async with self._client() as s3:
                await s3.delete_object(Bucket=bucket, Key=filename)
