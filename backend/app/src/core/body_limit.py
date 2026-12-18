from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from src.core.exceptions import FileTooLarge
from src.core.settings import settings

# Room for the multipart framing and form fields around the file itself.
_OVERHEAD_BYTES = 1024 * 1024


class BodyLimitMiddleware:
    """Refuse oversized request bodies before they are written to disk.

    The framework spools an upload to a temp file before the endpoint can check
    its size. This caps it earlier, at the largest size the caller could be
    allowed; the endpoint still enforces the exact limit of their plan.
    """

    def __init__(self, app: ASGIApp) -> None:
        self._app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return

        headers = Headers(scope=scope)
        limit = _OVERHEAD_BYTES + (
            settings.PAID_MAX_SIZE_BYTES
            if "authorization" in headers
            else settings.ANON_MAX_SIZE_BYTES
        )

        declared = headers.get("content-length", "")
        if declared.isdigit() and int(declared) > limit:
            error = FileTooLarge()
            response = JSONResponse({"error": error.detail}, error.status_code)
            await response(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            # A chunked body declares no length, so count it as it arrives.
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise FileTooLarge()
            return message

        await self._app(scope, limited_receive, send)
