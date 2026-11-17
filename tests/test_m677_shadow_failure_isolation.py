"""M6.7.7 B7：Shadow 失败隔离、慢 sink、并发与挂载子应用。"""

from __future__ import annotations

import asyncio
import contextvars
import threading
import time

import pytest
from fastapi import FastAPI, Request

from app.api import shadow_gateway as sg

FLAG = "M676_API_GATEWAY_SHADOW"
REQUEST_ID = contextvars.ContextVar("request_id", default="unset")


def _scope(path: str) -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": b"",
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
        "root_path": "",
    }


def _call(app, path: str, *, on_start=None) -> list[dict]:
    messages: list[dict] = []
    sent = False
    never = asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": b"", "more_body": False}
        await never.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.start" and on_start is not None:
            on_start()
        messages.append(message)

    asyncio.run(app(_scope(path), receive, send))
    return messages


def _app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/api/probe")
    async def probe() -> dict:
        return {"ok": True}

    @app.get("/api/ctx")
    async def ctx() -> dict:
        return {"request_id": REQUEST_ID.get()}

    return app


@pytest.fixture(autouse=True)
def _reset_sink():
    sg.reset_sink()
    yield
    sg.reset_sink()


def test_slow_sink_does_not_delay_response_start(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    started: list[float] = []
    begin = time.perf_counter()

    def slow(_record):
        time.sleep(0.3)

    sg.configure_sink(slow)
    _call(_app(), "/api/probe", on_start=lambda: started.append(time.perf_counter() - begin))
    assert started and started[0] < 0.25


def test_unavailable_sink_failure_is_isolated(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")

    def unavailable(_record):
        raise ConnectionError("sink unavailable")

    sg.configure_sink(unavailable)
    messages = _call(_app(), "/api/probe")
    assert next(m["status"] for m in messages if m["type"] == "http.response.start") == 200


def test_contextvars_propagate_to_handler(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    REQUEST_ID.set("ctx-123")
    messages = _call(_app(), "/api/ctx")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert b"ctx-123" in body


def test_concurrent_requests_all_diagnosed(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    records: list[dict] = []
    lock = threading.Lock()

    def sink(record):
        with lock:
            records.append(record)

    sg.configure_sink(sink)

    def worker():
        messages = _call(_app(), "/api/probe")
        assert next(m["status"] for m in messages if m["type"] == "http.response.start") == 200

    threads = [threading.Thread(target=worker) for _ in range(8)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert len(records) == 8
    assert {record["endpoint_id"] for record in records} == {
        "test_m677_shadow_failure_isolation.probe"
    }


def test_mounted_subapp_does_not_break_response(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    sub = FastAPI()

    @sub.get("/ping")
    async def ping() -> dict:
        return {"pong": True}

    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)
    app.mount("/api/sub", sub)
    messages = _call(app, "/api/sub/ping")
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert status == 200
    assert b"pong" in body


def test_request_state_not_modified(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/api/state")
    async def state(request: Request) -> dict:
        return {"has_shadow": hasattr(request.state, "shadow")}

    messages = _call(app, "/api/state")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert b'"has_shadow":false' in body
