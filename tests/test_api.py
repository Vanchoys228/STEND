import json
import os
from datetime import datetime

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

pytestmark = pytest.mark.anyio


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
async def client():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        yield client


async def test_fast(client):
    response = await client.get("/api/fast")
    assert response.status_code == 200
    data = response.json()
    assert data["ok"] is True
    assert data["endpoint"] == "fast"
    assert data["instance_id"] == os.getenv("INSTANCE_ID", "uvicorn-1")
    assert data["pid"] == os.getpid()
    assert datetime.fromisoformat(data["timestamp"]).tzinfo is not None


async def test_health_and_info(client):
    assert (await client.get("/health")).json()["status"] == "ok"
    data = (await client.get("/api/info")).json()
    assert data["pid"] == os.getpid()
    assert data["uptime_seconds"] >= 0
    assert data["python_version"]


async def test_delay(client):
    data = (await client.get("/api/delay?ms=10")).json()
    assert data["requested_ms"] == 10
    assert data["elapsed_ms"] >= 10
    assert (await client.get("/api/delay?ms=0")).status_code == 200


async def test_delay_does_not_block_fast(client):
    import asyncio

    delay_request = asyncio.create_task(client.get("/api/delay?ms=100"))
    await asyncio.sleep(0)
    assert (await client.get("/api/fast")).status_code == 200
    assert not delay_request.done()
    assert (await delay_request).status_code == 200


@pytest.mark.parametrize(
    "path",
    [
        "/api/delay?ms=-1",
        "/api/delay?ms=10001",
        "/api/delay?ms=abc",
        "/api/cpu?ms=0",
        "/api/cpu?ms=2001",
        "/api/payload?kb=0",
        "/api/payload?kb=1025",
        "/api/status/201",
    ],
)
async def test_parameter_validation(client, path):
    response = await client.get(path)
    assert response.status_code == 422
    assert "detail" in response.json()


async def test_cpu(client):
    data = (await client.get("/api/cpu?ms=5")).json()
    assert data["requested_ms"] == 5
    assert data["elapsed_ms"] >= 5
    assert data["iterations"] > 0


@pytest.mark.parametrize("code", [200, 400, 429, 500, 503])
async def test_status(client, code):
    response = await client.get(f"/api/status/{code}")
    assert response.status_code == code
    assert response.json()["status_code"] == code
    assert (await client.get("/health")).status_code == 200


@pytest.mark.parametrize("kb", [1, 100, 1024])
async def test_payload(client, kb):
    response = await client.get(f"/api/payload?kb={kb}")
    assert response.headers["content-type"].startswith("text/plain")
    assert len(response.content) == kb * 1024


@pytest.mark.parametrize(
    "data", [{"message": "<script>test</script>"}, [1, None], "Привет", 3, None]
)
async def test_echo(client, data):
    response = await client.post(
        "/api/echo",
        content=json.dumps(data),
        headers={"Content-Type": "application/json"},
    )
    assert response.status_code == 200
    assert response.json()["data"] == data


@pytest.mark.parametrize(
    "body", ["{broken", "", "NaN", '{"n": Infinity}', "1e999", '"\\ud800"']
)
async def test_invalid_json(client, body):
    assert (
        await client.post(
            "/api/echo", content=body, headers={"Content-Type": "application/json"}
        )
    ).status_code == 400


async def test_echo_limits(client):
    assert (await client.post("/api/echo", content="{}")).status_code == 415
    headers = {"Content-Type": "application/json"}
    assert (
        await client.post("/api/echo", content='"' + "x" * 65534 + '"', headers=headers)
    ).status_code == 200
    assert (
        await client.post("/api/echo", content='"' + "x" * 65535 + '"', headers=headers)
    ).status_code == 413

    async def chunks():
        for part in [b'"', b"x" * 65536, b'"']:
            yield part

    assert (
        await client.post("/api/echo", content=chunks(), headers=headers)
    ).status_code == 413


async def test_pages(client):
    assert "Uvicorn Load Testing Lab" in (await client.get("/")).text
    assert (await client.get("/docs")).status_code == 200
    assert (await client.get("/static/js/app.js")).status_code == 200


async def test_monitoring_removed(client):
    assert (await client.get("/metrics")).status_code == 404
    assert "metrics_scope" not in (await client.get("/api/info")).json()
    html = (await client.get("/")).text
    assert 'href="/metrics"' not in html
    assert "Prometheus" not in html


async def test_json_access_log(client, caplog):
    import logging

    with caplog.at_level(logging.INFO, logger="lab.access"):
        await client.get("/api/status/503?secret=private")
    record = json.loads(caplog.records[-1].message)
    assert record["route"] == "/api/status/{code}"
    assert record["status"] == 503
    assert record["pid"] == os.getpid()
    assert "private" not in caplog.text
