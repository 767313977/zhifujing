"""M6.7.5 B5：全部 API 端点的 shadow validation（不改变响应）。"""

from __future__ import annotations

import csv
from pathlib import Path

from app.services.trend_engine import historical_read_gateway as gw
from app.services.trend_engine.time_semantics import AsOfPrecision

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "reports/trend_engine/m675/02-api-route-inventory.csv"


def _rows() -> list[dict]:
    return list(csv.DictReader(INVENTORY.open(encoding="utf-8")))


def test_inventory_registered_completely() -> None:
    rows = _rows()
    assert len(rows) == 156
    gw.register_inventory(rows)
    for row in rows:
        assert gw.policy_for(row["endpoint_id"]) is not gw.QueryMode.UNKNOWN_UNVERIFIED


def test_every_endpoint_shadow_decision_is_non_formal() -> None:
    rows = _rows()
    gw.register_inventory(rows)
    for row in rows:
        historical = row["target_classification"] == "HISTORICAL_RAW_DISPLAY"
        kwargs = {}
        if historical:
            kwargs = {
                "as_of": __import__("datetime").date(2026, 9, 30),
                "as_of_precision": AsOfPrecision.TRADING_CLOSE,
            }
        payload = gw.shadow_evaluate(row["endpoint_id"], **kwargs)
        assert payload["shadow"] is True
        assert payload["response_changed"] is False
        assert payload["formal_report_allowed"] is False
        assert payload["mode"] == row["target_classification"]


def test_historical_endpoints_are_never_pit() -> None:
    rows = [row for row in _rows() if row["target_classification"] == "HISTORICAL_RAW_DISPLAY"]
    gw.register_inventory(_rows())
    for row in rows:
        payload = gw.shadow_evaluate(
            row["endpoint_id"],
            as_of=__import__("datetime").date(2026, 9, 30),
            as_of_precision=AsOfPrecision.TRADING_CLOSE,
        )
        assert payload["pit_verified"] is False
        assert "NON_PIT_RAW_HISTORY" in payload["diagnostics"]


def test_current_snapshot_endpoints_without_date_are_allowed() -> None:
    rows = [row for row in _rows() if row["target_classification"] == "CURRENT_SNAPSHOT_ONLY"]
    gw.register_inventory(_rows())
    for row in rows:
        payload = gw.shadow_evaluate(row["endpoint_id"])
        assert payload["allowed"] is True
        assert payload["status"] == gw.STATUS_ALLOWED


def test_api_layer_does_not_import_gateway_yet() -> None:
    """B5 是 shadow：API 尚未接线，确保没有意外改变响应。"""
    for path in (ROOT / "backend/app/api").glob("*.py"):
        source = path.read_text(encoding="utf-8")
        assert "historical_read_gateway" not in source
        assert "HistoricalReadContext" not in source


def test_endpoint_ids_are_unique() -> None:
    rows = _rows()
    ids = [row["endpoint_id"] for row in rows]
    assert len(ids) == len(set(ids))
