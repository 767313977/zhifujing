"""M6.7.6 B5：HistoricalReadGateway shadow runtime 接线。"""

from __future__ import annotations

import asyncio
import csv
from pathlib import Path

import pytest
from fastapi import FastAPI

from app.api import shadow_gateway as sg
from app.services.trend_engine.api_endpoint_inventory import API_ENDPOINT_CLASSIFICATION
from app.services.trend_engine.historical_read_gateway import STATUS_UNKNOWN

ROOT = Path(__file__).resolve().parents[1]
INVENTORY_CSV = ROOT / "reports/trend_engine/m675/02-api-route-inventory.csv"

FLAG = "M676_API_GATEWAY_SHADOW"


def _call(app, path: str, query: str = "") -> tuple[int, dict[str, str], bytes]:
    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "GET",
        "scheme": "http",
        "path": path,
        "raw_path": path.encode(),
        "query_string": query.encode(),
        "headers": [(b"host", b"testserver")],
        "client": ("127.0.0.1", 12345),
        "server": ("testserver", 80),
        "root_path": "",
    }
    messages: list[dict] = []

    async def receive():
        return {"type": "http.request", "body": b"", "more_body": False}

    async def send(message):
        messages.append(message)

    asyncio.run(app(scope, receive, send))
    start = next(message for message in messages if message["type"] == "http.response.start")
    body = b"".join(
        message.get("body", b"")
        for message in messages
        if message["type"] == "http.response.body"
    )
    headers = {key.decode(): value.decode() for key, value in start["headers"]}
    return int(start["status"]), headers, body


def _synthetic_app() -> FastAPI:
    app = FastAPI()
    app.add_middleware(sg.GatewayShadowMiddleware)

    @app.get("/historical")
    async def historical(trade_date: str | None = None) -> dict:
        return {"ok": True, "trade_date": trade_date}

    @app.get("/current")
    async def current() -> dict:
        return {"ok": True}

    return app


@pytest.fixture()
def sink() -> list[dict]:
    records: list[dict] = []
    sg.configure_sink(records.append)
    yield records
    sg.reset_sink()


def test_flag_off_emits_nothing(monkeypatch, sink) -> None:
    monkeypatch.delenv(FLAG, raising=False)
    app = _synthetic_app()
    status, _, body = _call(app, "/historical", "trade_date=2026-11-17")
    assert status == 200
    assert body == b'{"ok":true,"trade_date":"2026-11-17"}'
    assert sink == []


def test_flag_on_historical_route_records_raw_policy(monkeypatch, sink) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = _synthetic_app()
    # 合成路由不在盘点表 → UNKNOWN_UNVERIFIED（fail closed）
    _call(app, "/historical", "trade_date=2026-11-17")
    assert len(sink) == 1
    record = sink[0]
    assert record["status"] == STATUS_UNKNOWN
    assert record["shadow"] is True
    assert record["response_changed"] is False
    assert record["formal_report_allowed"] is False


def test_registered_historical_endpoint_is_allowed_raw(sink) -> None:
    record = sg.build_shadow_record(
        endpoint_id="market.overview",
        mode=API_ENDPOINT_CLASSIFICATION["market.overview"],
        params={"trade_date": ["2026-11-17"]},
        http_status=200,
        duration_ms=1.5,
    )
    assert record["status"] == "ALLOWED"
    assert record["allowed"] is True
    assert record["pit_verified"] is False
    assert record["formal_report_allowed"] is False
    assert record["as_of"] == "2026-11-17"
    assert "NON_PIT_RAW_HISTORY" in record["flags"]


def test_current_only_with_historical_param_is_flagged() -> None:
    record = sg.build_shadow_record(
        endpoint_id="admin.status",
        mode="CURRENT_SNAPSHOT_ONLY",
        params={"trade_date": ["2026-11-17"]},
        http_status=200,
        duration_ms=1.0,
    )
    assert record["status"] == "ALLOWED_DEGRADED"
    assert "HISTORICAL_QUERY_UNSUPPORTED" in record["diagnostics"]


def test_malformed_date_is_recorded_without_raising() -> None:
    record = sg.build_shadow_record(
        endpoint_id="market.overview",
        mode="HISTORICAL_RAW_DISPLAY",
        params={"trade_date": ["not-a-date"]},
        http_status=200,
        duration_ms=1.0,
    )
    assert "MALFORMED_DATE" in record["flags"]
    assert record["as_of"] is None
    # 无 as_of 的 RAW 必须被拒绝（不静默冒充）
    assert record["status"] == "BLOCKED"


def test_response_and_headers_unchanged_when_enabled(monkeypatch, sink) -> None:
    app = _synthetic_app()
    monkeypatch.delenv(FLAG, raising=False)
    baseline = _call(app, "/current")
    monkeypatch.setenv(FLAG, "1")
    shadowed = _call(app, "/current")
    assert baseline == shadowed
    assert len(sink) == 1
    assert sink[0]["http_status"] == baseline[0]


def test_policy_exception_does_not_change_response(monkeypatch, sink) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = _synthetic_app()

    def boom(_context):
        raise RuntimeError("policy exploded")

    monkeypatch.setattr(sg, "evaluate_policy", boom)
    status, _, body = _call(app, "/current")
    assert status == 200
    assert body == b'{"ok":true}'
    assert sink[0]["flags"] == ["SHADOW_EVALUATION_FAILED"]
    assert sink[0]["status"] == STATUS_UNKNOWN
    assert sink[0]["diagnostic_id"].startswith("diag-")


def test_sink_exception_does_not_change_response(monkeypatch) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = _synthetic_app()

    def broken_sink(_record):
        raise RuntimeError("sink down")

    sg.configure_sink(broken_sink)
    try:
        status, _, body = _call(app, "/current")
    finally:
        sg.reset_sink()
    assert status == 200
    assert body == b'{"ok":true}'


def test_diagnostic_has_no_path_or_secret_leak(monkeypatch, sink) -> None:
    monkeypatch.setenv(FLAG, "1")
    app = _synthetic_app()
    _call(app, "/historical", "trade_date=2026-11-17&token=SECRET-VALUE")
    serialized = repr(sink[0])
    assert "SECRET-VALUE" not in serialized
    assert "C:\\" not in serialized
    assert "/historical" not in serialized


def test_inventory_registry_matches_audited_csv() -> None:
    rows = list(csv.DictReader(INVENTORY_CSV.open(encoding="utf-8")))
    from_csv = {row["endpoint_id"]: row["target_classification"] for row in rows}
    assert API_ENDPOINT_CLASSIFICATION == from_csv
    assert len(API_ENDPOINT_CLASSIFICATION) == len(from_csv)


def test_runtime_routes_are_covered_and_drift_is_detected() -> None:
    from app.main import app

    def flatten(routes):
        for route in routes:
            included = getattr(route, "original_router", None)
            if included is not None:
                yield from flatten(included.routes)
            elif getattr(route, "path", ""):
                yield route

    api_routes = [route for route in flatten(app.routes) if route.path.startswith("/api/")]
    runtime_ids = {sg.route_endpoint_id(route) for route in api_routes}
    registered = set(API_ENDPOINT_CLASSIFICATION) | set(
        __import__(
            "app.services.trend_engine.api_route_registry",
            fromlist=["RUNTIME_ONLY_ENDPOINTS"],
        ).RUNTIME_ONLY_ENDPOINTS
    )
    # M6.7.7 B6：4 个运行时专有路由已登记；新增任何未登记 id 仍会让本测试失败。
    assert runtime_ids - registered == set()
    assert set(API_ENDPOINT_CLASSIFICATION) <= runtime_ids
    modes = [API_ENDPOINT_CLASSIFICATION[identifier] for identifier in runtime_ids & set(API_ENDPOINT_CLASSIFICATION)]
    assert set(modes) == {"CURRENT_SNAPSHOT_ONLY", "HISTORICAL_RAW_DISPLAY"}
    assert modes.count("HISTORICAL_RAW_DISPLAY") == 50


def test_health_endpoint_shadow_record(monkeypatch, sink) -> None:
    from app.main import app

    monkeypatch.setenv(FLAG, "1")
    status, _, _ = _call(app, "/api/health")
    assert status == 200
    assert len(sink) == 1
    assert sink[0]["endpoint_id"] == "main.health"
    assert sink[0]["status"] == "ALLOWED"
    assert sink[0]["mode"] == "CURRENT_SNAPSHOT_ONLY"
    assert sink[0]["response_changed"] is False
