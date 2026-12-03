"""Upload admission, body limits and a single bounded heavy-work lane."""
import threading
from starlette.formparsers import MultiPartException
from starlette.responses import JSONResponse

FILE_LIMIT = 500 * 1024 * 1024
TOTAL_LIMIT = 1024 * 1024 * 1024
HEAVY = threading.BoundedSemaphore(1)
_UPLOADS = threading.BoundedSemaphore(1)
# Dosya yükleyen uç noktalar: tek seferde bir yükleme, toplam gövde 1 GB ile sınırlı.
UPLOAD_PATHS = ("/api/index", "/api/index/jobs", "/api/library/documents")


class UploadGuard:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope["method"] != "POST" or scope["path"] not in UPLOAD_PATHS:
            return await self.app(scope, receive, send)
        if not _UPLOADS.acquire(blocking=False):
            return await JSONResponse({"detail": "Başka bir yükleme sürüyor; tamamlandıktan sonra yeniden deneyin."}, 429,
                                      headers={'Retry-After': '3'})(scope, receive, send)
        consumed = 0
        async def limited_receive():
            nonlocal consumed
            message = await receive()
            if message["type"] == "http.request":
                consumed += len(message.get("body", b""))
                # Allow multipart headers above the 1 GiB file-content budget.
                if consumed > TOTAL_LIMIT + 1024 * 1024:
                    # Starlette closes all multipart spool files on this exception.
                    raise MultiPartException("Toplam yükleme sınırı 1 GB.")
            return message
        try:
            await self.app(scope, limited_receive, send)
        finally:
            _UPLOADS.release()
