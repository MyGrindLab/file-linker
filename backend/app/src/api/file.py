from typing import Annotated
from urllib.parse import quote

from fastapi import Depends, File, Form, Header, Query, Request, UploadFile
from fastapi.responses import StreamingResponse
from fastapi.routing import APIRouter
from motor.motor_asyncio import AsyncIOMotorDatabase
from starlette.types import Receive, Scope, Send

from src.core.legal import user_agent
from src.core.rate_limit import client_ip
from src.core.security import get_current_user, get_optional_user, rate_limit
from src.domain.dataclasses.file import StoredFile, Uploader
from src.domain.schemas.file import FileInfo, FileList, FilePasswordSet
from src.domain.schemas.link import Link
from src.domain.schemas.report import ReportCreate
from src.domain.schemas.user import User
from src.domain.services.file import FileService
from src.domain.services.report import ReportService
from src.infrastructure.database.mongo import get_db

file_router = APIRouter(tags=["Files"], prefix="/file")

# The Terms version the uploader ticked. Optional: signed-in users who accepted
# the current version on their account needn't send it.
TermsVersionForm = Annotated[str | None, Form(max_length=32)]


def _uploader(request: Request, terms_version: str | None) -> Uploader:
    return Uploader(
        ip=client_ip(request),
        user_agent=user_agent(request),
        terms_version=terms_version,
    )


class _StoredFileResponse(StreamingResponse):
    """Streams a stored file and closes it, also when the client hangs up."""

    def __init__(self, stored: StoredFile, media_type: str) -> None:
        super().__init__(
            stored.chunks,
            status_code=206 if stored.content_range else 200,
            media_type=media_type,
        )
        self.headers["Content-Length"] = str(stored.size)
        self.headers["Accept-Ranges"] = "bytes"
        if stored.content_range:
            self.headers["Content-Range"] = stored.content_range
        self._stored = stored

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            await self._stored.close()


@file_router.post("/upload/", name="Upload file")
async def upload_file(
    request: Request,
    file: UploadFile = File(...),
    password: Annotated[str | None, Form(min_length=4, max_length=128)] = None,
    terms_version: TermsVersionForm = None,
    user: User | None = Depends(get_optional_user(limit=1, interval=60)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> Link:
    service = FileService()
    return await service.upload(
        file, db, user, _uploader(request, terms_version), password
    )


# NOTE: must be registered before GET /{short_id}/, otherwise that route
# would match "/my/" and swallow this one.
@file_router.get("/my/", name="List my files")
async def list_my_files(
    limit: Annotated[int, Query(ge=1, le=100)] = 20,
    offset: Annotated[int, Query(ge=0)] = 0,
    user: User = Depends(get_current_user(limit=5, interval=20)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> FileList:
    service = FileService()
    return await service.list_files(db, user, limit, offset)


@file_router.put("/{short_id}/content/", name="Replace file content")
async def replace_file_content(
    request: Request,
    short_id: str,
    file: UploadFile = File(...),
    terms_version: TermsVersionForm = None,
    user: User = Depends(get_current_user(limit=5, interval=20)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> FileInfo:
    service = FileService()
    return await service.replace_content(
        short_id, file, db, user, _uploader(request, terms_version)
    )


@file_router.put("/{short_id}/password/", name="Set file password", status_code=204)
async def set_file_password(
    short_id: str,
    body: FilePasswordSet,
    user: User = Depends(get_current_user(limit=5, interval=20)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> None:
    service = FileService()
    await service.set_password(short_id, body.password, db, user)


@file_router.delete(
    "/{short_id}/password/", name="Remove file password", status_code=204
)
async def remove_file_password(
    short_id: str,
    user: User = Depends(get_current_user(limit=5, interval=20)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> None:
    service = FileService()
    await service.remove_password(short_id, db, user)


@file_router.delete("/{short_id}/", name="Delete file", status_code=204)
async def delete_file(
    short_id: str,
    user: User = Depends(get_current_user(limit=5, interval=20)),
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> None:
    service = FileService()
    await service.delete(short_id, db, user)


@file_router.post(
    "/{short_id}/report/",
    name="Report file",
    status_code=202,
    # Keyed on the route template: 5 reports per 10 minutes across all files.
    dependencies=[Depends(rate_limit(limit=5, interval=600))],
)
async def report_file(
    request: Request,
    short_id: str,
    body: ReportCreate,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> dict[str, str]:
    service = ReportService(db)
    await service.create(short_id, body, client_ip(request), user_agent(request))
    return {"detail": "Report received"}


@file_router.get("/{short_id}/", name="Get file")
async def view_file(
    request: Request,
    short_id: str,
    x_file_password: Annotated[str | None, Header()] = None,
    range_header: Annotated[str | None, Header(alias="Range")] = None,
    if_range: Annotated[str | None, Header()] = None,
    db: AsyncIOMotorDatabase = Depends(get_db),  # type: ignore[type-arg]
) -> StreamingResponse:
    service = FileService()
    data = await service.retrieve(
        short_id,
        db,
        x_file_password,
        client_ip(request),
        # If-Range asks "only if unchanged", and we hand out nothing to compare
        # with. The whole file is always a correct answer.
        byte_range=None if if_range else range_header,
    )

    response = _StoredFileResponse(data.stored, media_type=data.content_type)
    encoded_filename = quote(data.filename, safe="")
    disposition = "attachment" if data.as_attachment else "inline"
    response.headers["Content-Disposition"] = (
        f"{disposition}; filename*=UTF-8''{encoded_filename}"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Content-Security-Policy"] = "sandbox"
    response.headers["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response
