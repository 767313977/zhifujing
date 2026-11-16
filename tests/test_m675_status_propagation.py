"""M6.7.5 B15：状态在 API / CLI / scheduler / artifact 间的传播。"""

from __future__ import annotations

import json
from datetime import date

from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import historical_read_gateway as gw
from app.services.trend_engine import scheduler_temporal as st
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine.time_semantics import AsOfPrecision


def test_unknown_status_is_never_success_anywhere() -> None:
    assert sc.exit_code_for("UNKNOWN_NEW_STATE") != 0
    assert cc.exit_code_for_status("UNKNOWN_NEW_STATE") != 0
    decision = gw.evaluate_policy(
        gw.HistoricalReadContext(endpoint_id="x", query_mode=gw.QueryMode.UNKNOWN_UNVERIFIED)
    )
    assert decision.allowed is False
    assert st.completion_status(st.JOB_STATUS_FAILED)["success"] is False


def test_api_shadow_diagnostics_are_preserved() -> None:
    decision = gw.evaluate_policy(
        gw.HistoricalReadContext(
            endpoint_id="patterns.hits",
            query_mode=gw.QueryMode.HISTORICAL_RAW_DISPLAY,
            as_of=date(2026, 9, 30),
            as_of_precision=AsOfPrecision.TRADING_CLOSE,
        )
    )
    assert decision.formal_report_allowed is False
    assert "NON_PIT_RAW_HISTORY" in decision.diagnostics


def test_cli_and_job_exit_codes_agree() -> None:
    assert cc.exit_code_for_status(sc.PIT_UNVERIFIED) == 4
    assert st.completion_status(st.JOB_STATUS_PARTIAL)["exit_code"] == 3
    assert st.completion_status(st.JOB_STATUS_FAILED)["exit_code"] == 6


def test_manifest_failure_maps_to_integrity() -> None:
    result = cc.result_from_exception(am.ManifestError("bad manifest"))
    assert result.exit_code == 6
    assert result.category == sc.CATEGORY_INTEGRITY


def test_authorization_is_not_retryable() -> None:
    assert sc.category_for("AUTHORIZATION_REQUIRED") == sc.CATEGORY_AUTHORIZATION
    assert sc.describe_status(sc.DATA_REVISION_UNKNOWN)["retryable"] is True
    assert sc.describe_status(sc.PIT_UNVERIFIED)["retryable"] is False
    assert sc.category_for("AUTHORIZATION_REQUIRED") != sc.CATEGORY_RETRYABLE_TRANSIENT


def test_diagnostic_summary_is_sanitized() -> None:
    summary = sc.diagnostic_summary(
        ["PASS", sc.PIT_UNVERIFIED, sc.DATA_QUALITY_INVALID],
        context="endpoint=patterns.hits",
    )
    text = json.dumps(summary, ensure_ascii=False)
    assert "C:\\" not in text and "/home/" not in text
    assert "token" not in text.lower()
    assert summary["worst_status"] == sc.DATA_QUALITY_INVALID
    assert summary["exit_code"] == 6


def test_diagnostic_id_is_stable_and_short() -> None:
    first = sc.diagnostic_id("req-1", "patterns.hits", status=sc.PIT_UNVERIFIED)
    second = sc.diagnostic_id("req-1", "patterns.hits", status=sc.PIT_UNVERIFIED)
    assert first == second
    assert first.startswith("diag-") and len(first) == 21
    assert first != sc.diagnostic_id("req-2", "patterns.hits", status=sc.PIT_UNVERIFIED)
    assert "C:\\" not in first


def test_gateway_retryable_vs_terminal() -> None:
    current = gw.evaluate_policy(
        gw.HistoricalReadContext(endpoint_id="funds.overview", query_mode=gw.QueryMode.CURRENT_SNAPSHOT_ONLY)
    )
    assert current.allowed is True  # 可继续（展示）
    blocked = gw.evaluate_policy(
        gw.HistoricalReadContext(
            endpoint_id="future.pit",
            query_mode=gw.QueryMode.HISTORICAL_PIT_DISPLAY,
            as_of=date(2026, 9, 30),
            as_of_precision=AsOfPrecision.TRADING_CLOSE,
        )
    )
    assert blocked.allowed is False
    assert "KNOWN_AT_REQUIRED" in blocked.reasons
