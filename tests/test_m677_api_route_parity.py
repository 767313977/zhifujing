"""M6.7.7 B6：API 静态/运行时 route parity。"""

from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.api import shadow_gateway as sg  # noqa: E402
from app.main import app  # noqa: E402
from app.services.trend_engine import api_route_registry as registry  # noqa: E402
from scripts import m677_route_reconciliation as reconciliation  # noqa: E402


def _runtime_table() -> dict[str, dict]:
    return reconciliation.runtime_routes()


def test_static_ast_matches_runtime_table() -> None:
    static = reconciliation.static_routes()
    runtime = _runtime_table()
    assert len(runtime) == 160
    assert set(static) == set(runtime)
    assert all(runtime[endpoint_id]["path"].startswith("/api/") for endpoint_id in runtime)


def test_every_runtime_route_is_classified() -> None:
    runtime = _runtime_table()
    classifications = {
        endpoint_id: registry.classify_endpoint_id(endpoint_id) for endpoint_id in runtime
    }
    assert registry.UNKNOWN_UNVERIFIED not in classifications.values()
    counts = Counter(classifications.values())
    assert counts[registry.CURRENT_SNAPSHOT_ONLY] == 110
    assert counts["HISTORICAL_RAW_DISPLAY"] == 50


def test_route_parity_has_no_gap_or_exclusion() -> None:
    parity = registry.route_parity(set(_runtime_table()))
    assert parity["runtime_not_registered"] == []
    assert parity["registered_not_runtime"] == []
    assert parity["excluded"] == {}
    assert parity["valid"] is True


def test_runtime_only_reasons_are_explicit() -> None:
    expected = {
        "main.health": "OPERATIONAL_HEALTH",
        "main.health_head": "OPERATIONAL_HEALTH_HEAD",
        "main.ready": "OPERATIONAL_READINESS",
        "market.sentiment_next_day_view": "AUXILIARY_ROUTER_RECEIVER",
    }
    for endpoint_id, reason in expected.items():
        assert registry.reason_for(endpoint_id) == reason
        assert endpoint_id in registry.RUNTIME_ONLY_ENDPOINTS


def test_unregistered_endpoint_still_fails_closed() -> None:
    assert registry.classify_endpoint_id("ghost.endpoint") == registry.UNKNOWN_UNVERIFIED
    assert registry.reason_for("ghost.endpoint") == "UNREGISTERED"


def test_no_duplicate_path_method_pairs() -> None:
    pairs = []
    for endpoint_id, entry in _runtime_table().items():
        for method in entry["methods"]:
            pairs.append((entry["path"], method))
    duplicates = [pair for pair, count in Counter(pairs).items() if count > 1]
    assert duplicates == []


def test_endpoint_ids_are_unique() -> None:
    ids = [sg.route_endpoint_id(route) for route in _flatten(app.routes) if route.path.startswith("/api/")]
    assert len(ids) == len(set(ids))


def test_new_route_would_be_detected_as_drift() -> None:
    runtime = set(_runtime_table())
    runtime.add("ghost.new_route")
    parity = registry.route_parity(runtime)
    assert parity["runtime_not_registered"] == ["ghost.new_route"]
    assert parity["valid"] is False


def test_static_scan_ignores_middleware_and_exception_handlers() -> None:
    static = reconciliation.static_routes()
    assert "main.cache_headers" not in static
    assert "main.research_write_boundary" not in static
    assert "main.external_fetch_blocked_handler" not in static


def _flatten(routes):
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from _flatten(included.routes)
        elif getattr(route, "path", ""):
            yield route
