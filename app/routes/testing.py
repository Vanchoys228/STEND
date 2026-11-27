import asyncio
import json
import os
from datetime import UTC, datetime
from time import perf_counter
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import JSONResponse, Response

from app.config import INSTANCE_ID, MAX_ECHO_BYTES

router = APIRouter(prefix="/api", tags=["Experiments"])


def identity():
    return {"instance_id": INSTANCE_ID, "pid": os.getpid()}


@router.get("/fast")
async def fast():
    return {
        "ok": True,
        "endpoint": "fast",
        **identity(),
        "timestamp": datetime.now(UTC).isoformat().replace("+00:00", "Z"),
    }


@router.get("/delay")
async def delay(ms: Annotated[int, Query(ge=0, le=10000)] = 500):
    start = perf_counter()
    remaining = ms / 1000
    while remaining > 0:
        await asyncio.sleep(remaining)
        remaining = ms / 1000 - (perf_counter() - start)
    return {
        "requested_ms": ms,
        "elapsed_ms": (perf_counter() - start) * 1000,
        **identity(),
    }


@router.get("/cpu")
async def cpu(ms: Annotated[int, Query(ge=1, le=2000)] = 100):
    start = perf_counter()
    iterations, checksum = 0, 1
    # Intentional event-loop blocking: this is the experiment, not production practice.
    while perf_counter() - start < ms / 1000:
        checksum = (checksum * 1664525 + 1013904223) & 0xFFFFFFFF
        iterations += 1
    return {
        "requested_ms": ms,
        "elapsed_ms": (perf_counter() - start) * 1000,
        "iterations": iterations,
        "checksum": checksum,
        **identity(),
    }


@router.get(
    "/status/{code}",
    responses={c: {"description": "Simulated status"} for c in [400, 429, 500, 503]},
)
async def status(code: Literal["200", "400", "429", "500", "503"]):
    code = int(code)
    return JSONResponse(
        {"ok": code == 200, "status_code": code, "simulated": True, **identity()},
        status_code=code,
    )


@router.get(
    "/payload",
    response_class=Response,
    responses={200: {"content": {"text/plain": {}}}},
)
async def payload(kb: Annotated[int, Query(ge=1, le=1024)] = 100):
    return Response(b"x" * (kb * 1024), media_type="text/plain")


def reject_constant(value):
    raise ValueError("Non-finite JSON number")


@router.post(
    "/echo",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {
                "application/json": {
                    "schema": {},
                    "example": {"message": "Hello, lab!"},
                }
            },
        }
    },
    responses={
        400: {"description": "Invalid JSON"},
        413: {"description": "Body exceeds 64 KiB"},
        415: {"description": "Expected application/json"},
    },
)
async def echo(request: Request):
    if (
        request.headers.get("content-type", "").split(";")[0].strip().lower()
        != "application/json"
    ):
        raise HTTPException(415, "Content-Type must be application/json")
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_ECHO_BYTES:
            raise HTTPException(413, "JSON body exceeds 65536 bytes")
        body.extend(chunk)
    try:
        data = json.loads(body, parse_constant=reject_constant)
        # Also rejects overflow such as 1e999 that cannot be serialized as strict JSON.
        json.dumps(data, allow_nan=False, ensure_ascii=False).encode("utf-8")
    except (ValueError, UnicodeError, RecursionError):
        raise HTTPException(400, "Body must contain valid finite JSON") from None
    return {"data": data, **identity()}
