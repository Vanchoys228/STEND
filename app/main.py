import json
import logging
import os
import platform
import sys
from pathlib import Path
from time import perf_counter
from uuid import uuid4

from fastapi import FastAPI
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from app.config import INSTANCE_ID, SERVICE_NAME, VERSION
from app.routes.testing import router

STARTED = perf_counter()
ROOT = Path(__file__).parent
logger = logging.getLogger("lab.access")
logger.setLevel(logging.INFO)
if not logger.handlers:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)


class AccessLog:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        start, status_code = perf_counter(), 500
        request_id = str(uuid4())

        async def capture(message):
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                message["headers"] = list(message["headers"]) + [
                    (b"x-request-id", request_id.encode()),
                    (b"x-instance-id", INSTANCE_ID.encode("ascii", errors="replace")),
                    (b"x-worker-pid", str(os.getpid()).encode()),
                ]
            await send(message)

        try:
            await self.app(scope, receive, capture)
        finally:
            elapsed = perf_counter() - start
            route = getattr(scope.get("route"), "path", "unmatched")
            if scope["path"].startswith("/static/"):
                route = "/static"
            logger.info(
                json.dumps(
                    {
                        "event": "http_request",
                        "request_id": request_id,
                        "method": scope["method"],
                        "route": route,
                        "status": status_code,
                        "duration_ms": round(elapsed * 1000, 3),
                        "instance_id": INSTANCE_ID,
                        "pid": os.getpid(),
                    }
                )
            )


app = FastAPI(title=SERVICE_NAME, version=VERSION)
app.add_middleware(AccessLog)
app.include_router(router)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.exception_handler(Exception)
async def unexpected_error(request, exc):
    return JSONResponse(
        {"detail": "Internal server error", "instance_id": INSTANCE_ID}, status_code=500
    )


@app.get("/", include_in_schema=False)
async def index():
    return FileResponse(ROOT / "templates" / "index.html")


@app.get("/health", tags=["Service"])
async def health():
    return {"status": "ok", "instance_id": INSTANCE_ID}


@app.get("/api/info", tags=["Service"])
async def info():
    return {
        "service_name": SERVICE_NAME,
        "version": VERSION,
        "instance_id": INSTANCE_ID,
        "pid": os.getpid(),
        "python_version": platform.python_version(),
        "uptime_seconds": round(perf_counter() - STARTED, 3),
    }
