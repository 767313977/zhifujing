"""M6.7.7 B7：Shadow Gateway streaming / disconnect / 异常隔离。"""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse

from app.api import shadow_gateway as sg

FLAG = "M676_API_GATEWAY_SHADOW"


def _scope(path: str, query: str = "", method: str = "GET") -> dict:
    return {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": method,
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 1),
        "server": ("testserver", 80),
        "root_path": "",
    }


def _call(app, scope: dict, body: bytes = b"") -> list[dict]:
    messages: list[dict] = []
    sent = False
    never = asyncio.Event()

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body, "more_body": False}
        # 流式响应会并发监听 disconnect；不能让 receive 立即返回，否则忙循环。
        await never.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    return messages


def _streaming_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/stream")
    async def stream():
        async def chunks():
            for index in range(3):
                yield f"chunk-{index}\n".encode()

        return StreamingResponse(chunks(), media_type="text/plain")

    @app.get("/boom")
    async def boom():
        raise RuntimeError("business boom")

    @app.get("/after")
    async def after():
        return JSONResponse({"ok": True})

    return app


def test_streaming_response_passes_through_unchanged(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    records: list[dict] = []
    sg.configure_sink(records.append)
    try:
        messages = _call(_streaming_app(), _scope("/stream"))
    finally:
        sg.reset_sink()
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert body == b"chunk-0\nchunk-1\nchunk-2\n"
    assert any(m["type"] == "http.response.start" for m in messages)
    assert records and records[0]["status"] == "UNKNOWN_UNVERIFIED"


def test_exception_before_response_propagates_unchanged(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    records: list[dict] = []
    sg.configure_sink(records.append)
    try:
        with pytest.raises(RuntimeError, match="business boom"):
            _call(_streaming_app(), _scope("/boom"))
    finally:
        sg.reset_sink()
    assert records == []


def test_exception_after_response_not_swallowed(monkeypatch) -> None:
    """响应发出后再抛错的 app：shadow 不吞异常、不修改已发响应。"""
    monkeypatch.setenv(FLAG, "1")
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/late")
    async def late():
        raise RuntimeError("after routing")

    with pytest.raises(RuntimeError, match="after routing"):
        _call(app, _scope("/late"))


def _streaming_app_echo() -> FastAPI:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.post("/echo")
    async def echo(request: Request):
        body = await request.body()
        return {"size": len(body)}

    return app


def test_shadow_does_not_consume_request_stream(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    scope = _scope("/echo", method="POST")
    messages = _call(_streaming_app_echo(), scope, body=b"abcdef")
    body = b"".join(m.get("body", b"") for m in messages if m["type"] == "http.response.body")
    assert json.loads(body) == {"size": 6}


def test_diagnostic_sink_full_failure_isolated(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")

    def broken(_record):
        raise MemoryError("sink full")

    sg.configure_sink(broken)
    try:
        messages = _call(_streaming_app(), _scope("/after"))
    finally:
        sg.reset_sink()
    status = next(m["status"] for m in messages if m["type"] == "http.response.start")
    assert status == 200


def test_no_extra_headers_added(monkeypatch) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    baseline = _call(_streaming_app(), _scope("/after"))
    monkeypatch.setenv(FLAG, "1")
    shadowed = _call(_streaming_app(), _scope("/after"))
    base_headers = next(m["headers"] for m in baseline if m["type"] == "http.response.start")
    shadow_headers = next(m["headers"] for m in shadowed if m["type"] == "http.response.start")
    assert base_headers == shadow_headers
