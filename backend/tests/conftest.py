import os
from collections.abc import AsyncIterator
from typing import Any

# Outside DEBUG the app refuses to import without real secrets.
os.environ["DEBUG"] = "true"

# The image sets PROMETHEUS_MULTIPROC_DIR but only its CMD creates the dir, so
# `make test-backend` (which bypasses CMD) needs it made before the app runs.
if _prom_dir := os.environ.get("PROMETHEUS_MULTIPROC_DIR"):
    os.makedirs(_prom_dir, exist_ok=True)

import httpx
import pytest
from bson import ObjectId
from fastapi import FastAPI

from tests.storage_fakes import stored_file

from src.api.file import file_router
from src.core.exceptions import FileNotFound
from src.core.handlers import add_exception_handlers
from src.core.settings import settings
from src.domain.dataclasses.file import StoredFile
from src.infrastructure.database.mongo import get_db


class _Inserted:
    def __init__(self, inserted_id: Any) -> None:
        self.inserted_id = inserted_id


class FakeFiles:
    def __init__(self) -> None:
        self.docs: list[dict[str, Any]] = []

    async def insert_one(self, doc: dict[str, Any]) -> _Inserted:
        doc = {"_id": ObjectId(), **doc}
        self.docs.append(doc)
        return _Inserted(doc["_id"])

    async def find_one(self, query: dict[str, Any]) -> dict[str, Any] | None:
        for doc in self.docs:
            if all(doc.get(k) == v for k, v in query.items()):
                return doc
        return None


class FakeDB:
    def __init__(self) -> None:
        self.files = FakeFiles()
        self.upload_audit = FakeFiles()


class FakeStorage:
    """Dict-backed stand-in for AsyncStorageClient (shared across instances)."""

    objects: dict[str, tuple[bytes, str]] = {}

    async def upload(self, filename: str, source: Any, content_type: str) -> None:
        self.objects[filename] = (await source.read(), content_type)

    async def retrieve(
        self, filename: str, byte_range: str | None = None
    ) -> StoredFile:
        if filename not in self.objects:
            raise FileNotFound()
        return stored_file(self.objects[filename][0], byte_range)


@pytest.fixture
def db() -> FakeDB:
    return FakeDB()


@pytest.fixture
def storage(monkeypatch: pytest.MonkeyPatch) -> type[FakeStorage]:
    FakeStorage.objects = {}
    monkeypatch.setattr("src.domain.services.file.AsyncStorageClient", FakeStorage)
    return FakeStorage


@pytest.fixture
async def client(
    db: FakeDB, storage: type[FakeStorage], monkeypatch: pytest.MonkeyPatch
) -> AsyncIterator[httpx.AsyncClient]:
    monkeypatch.setattr(settings, "DEBUG", True)
    app = FastAPI()
    app.include_router(file_router, prefix="/api")
    add_exception_handlers(app)
    app.dependency_overrides[get_db] = lambda: db
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as c:
        yield c
