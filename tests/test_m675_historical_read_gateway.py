"""M6.7.5 B4：Historical Read Gateway 策略与绕过测试。"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.services.trend_engine import historical_read_gateway as gw
from app.services.trend_engine.time_semantics import AsOfPrecision


def _ctx(**overrides) -> gw.HistoricalReadContext:
    base = {
        "endpoint_id": "patterns.hits",
        "query_mode": gw.QueryMode.HISTORICAL_RAW_DISPLAY,
        "as_of": date(2026, 9, 30),
        "as_of_precision": AsOfPrecision.TRADING_CLOSE,
        "known_at": None,
        "data_revision": None,
        "price_domain": None,
        "pit_policy_version": None,
        "timezone_name": "Asia/Shanghai",
    }
    base.update(overrides)
    return gw.HistoricalReadContext(**base)


def test_current_snapshot_with_date_is_degraded_not_silent() -> None:
    decision = gw.evaluate_policy(
        _ctx(query_mode=gw.QueryMode.CURRENT_SNAPSHOT_ONLY, endpoint_id="funds.overview")
    )
    assert decision.allowed is True
    assert decision.status == gw.STATUS_ALLOWED_DEGRADED
    assert "HISTORICAL_QUERY_UNSUPPORTED" in decision.diagnostics
    assert decision.formal_report_allowed is False


def test_raw_history_allowed_but_never_pit() -> None:
    decision = gw.evaluate_policy(_ctx())
    assert decision.allowed is True
    assert decision.pit_verified is False
    assert decision.formal_report_allowed is False
    assert "NON_PIT_RAW_HISTORY" in decision.diagnostics


def test_raw_history_without_as_of_is_blocked() -> None:
    decision = gw.evaluate_policy(_ctx(as_of=None))
    assert decision.allowed is False
    assert "HISTORICAL_MODE_WITHOUT_AS_OF" in decision.reasons


def test_pit_display_requires_full_evidence() -> None:
    decision = gw.evaluate_policy(
        _ctx(query_mode=gw.QueryMode.HISTORICAL_PIT_DISPLAY, endpoint_id="future.pit")
    )
    assert decision.allowed is False
    for reason in (
        "KNOWN_AT_REQUIRED",
        "DATA_REVISION_REQUIRED",
        "PRICE_DOMAIN_REQUIRED",
        "PIT_POLICY_REQUIRED",
    ):
        assert reason in decision.reasons

    allowed = gw.evaluate_policy(
        _ctx(
            query_mode=gw.QueryMode.HISTORICAL_PIT_DISPLAY,
            endpoint_id="future.pit",
            known_at=datetime.fromisoformat("2026-09-30T08:00:00+00:00"),
            data_revision="rev-1",
            price_domain="VERIFIED_QFQ",
            pit_policy_version="pit-1",
        )
    )
    assert allowed.allowed is True
    assert allowed.pit_verified is True
    assert allowed.formal_report_allowed is False


def test_known_at_after_as_of_is_blocked() -> None:
    decision = gw.evaluate_policy(
        _ctx(
            query_mode=gw.QueryMode.HISTORICAL_PIT_DISPLAY,
            known_at=datetime.fromisoformat("2026-10-05T08:00:00+00:00"),
            data_revision="rev-1",
            price_domain="VERIFIED_QFQ",
            pit_policy_version="pit-1",
        )
    )
    assert decision.allowed is False
    assert "KNOWN_AFTER_AS_OF" in decision.reasons


def test_invalid_timezone_is_blocked() -> None:
    decision = gw.evaluate_policy(_ctx(timezone_name=""))
    assert decision.allowed is False
    assert "TIMEZONE_MISSING" in decision.reasons


def test_unknown_endpoint_and_mode_fail_closed() -> None:
    assert gw.policy_for("not.registered") is gw.QueryMode.UNKNOWN_UNVERIFIED
    decision = gw.evaluate_policy(_ctx(endpoint_id="not.registered", query_mode=gw.QueryMode.UNKNOWN_UNVERIFIED))
    assert decision.allowed is False
    assert decision.status == gw.STATUS_UNKNOWN

    unknown_mode = gw.evaluate_policy(_ctx(query_mode="SOMETHING_ELSE"))
    assert unknown_mode.allowed is False
    assert "UNKNOWN_QUERY_MODE" in unknown_mode.reasons


def test_formal_research_requires_eligibility() -> None:
    blocked = gw.evaluate_policy(
        _ctx(query_mode=gw.QueryMode.FORMAL_RESEARCH, endpoint_id="research.formal")
    )
    assert blocked.allowed is False
    assert "FORMAL_RESEARCH_WITHOUT_ELIGIBILITY" in blocked.reasons

    allowed = gw.evaluate_policy(
        _ctx(
            query_mode=gw.QueryMode.FORMAL_RESEARCH,
            endpoint_id="research.formal",
            eligibility={"eligible": True, "formal_report_allowed": True},
        )
    )
    assert allowed.allowed is True
    assert allowed.formal_report_allowed is True


def test_require_read_allowed_raises() -> None:
    with pytest.raises(gw.ReadNotAllowed):
        gw.require_read_allowed(_ctx(query_mode=gw.QueryMode.UNKNOWN_UNVERIFIED))
    assert gw.require_read_allowed(_ctx()).allowed is True


def test_shadow_never_changes_response() -> None:
    payload = gw.shadow_evaluate("patterns.hits", as_of=date(2026, 9, 30), as_of_precision=AsOfPrecision.TRADING_CLOSE)
    assert payload["shadow"] is True
    assert payload["response_changed"] is False
    assert payload["formal_report_allowed"] is False
