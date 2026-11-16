"""M6.7.4 B11：质量状态、故障分类与传播全链路。"""

from __future__ import annotations

import json

from app.services.trend_engine import status_codes as sc


def test_every_required_status_is_registered_and_categorized() -> None:
    required = [
        "PIT_UNVERIFIED",
        "NOT_BACKTEST_ELIGIBLE",
        "OUTSIDE_COVERAGE",
        "NO_COVERAGE_DATA",
        "PRICE_DOMAIN_UNKNOWN",
        "PRICE_DOMAIN_UNAVAILABLE",
        "CACHE_IDENTITY_INCOMPLETE",
        "DATA_REVISION_UNKNOWN",
        "VOLUME_MISSING",
        "AMOUNT_MISSING",
        "DATA_QUALITY_INVALID",
        "NON_PIT_EXPLORATORY",
    ]
    for status in required:
        assert status in sc.STATUS_REGISTRY, status
        assert sc.category_for(status) != sc.CATEGORY_OK, status


def test_unknown_status_is_never_success() -> None:
    info = sc.describe_status("SOMETHING_NEW")
    assert info["known"] is False
    assert info["formal_report_allowed"] is False
    assert sc.category_for("SOMETHING_NEW") == sc.CATEGORY_DATA_GAP
    assert sc.exit_code_for("SOMETHING_NEW") != 0


def test_exit_codes_distinguish_failure_classes() -> None:
    # M6.7.5 §14.2 契约：0/2/3/4/5/6
    assert sc.exit_code_for("PASS") == 0
    assert sc.exit_code_for("IN_COVERAGE") == 0
    assert sc.exit_code_for("PARAMETER_ERROR") == 2
    assert sc.exit_code_for(sc.PIT_UNVERIFIED) == 4
    assert sc.exit_code_for(sc.DATA_QUALITY_INVALID) == 6
    assert sc.exit_code_for("AUTHORIZATION_REQUIRED") == 5
    assert sc.exit_code_for(sc.CACHE_IDENTITY_INCOMPLETE) == 3
    assert sc.exit_code_for(sc.OUTSIDE_COVERAGE) == 3


def test_retryable_and_non_retryable_are_separated() -> None:
    assert sc.describe_status(sc.CACHE_IDENTITY_INCOMPLETE)["retryable"] is True
    assert sc.describe_status(sc.DATA_REVISION_UNKNOWN)["retryable"] is True
    assert sc.describe_status(sc.PIT_UNVERIFIED)["retryable"] is False
    assert sc.describe_status(sc.DATA_QUALITY_INVALID)["retryable"] is False


def test_worst_status_propagation() -> None:
    assert sc.propagate_statuses(["PASS", "PASS"]) == "PASS"
    assert sc.propagate_statuses(["PASS", sc.VOLUME_MISSING]) == sc.VOLUME_MISSING
    assert sc.propagate_statuses([]) == "UNKNOWN"


def test_diagnostic_summary_has_no_paths_or_tokens() -> None:
    summary = sc.diagnostic_summary(
        ["PASS", sc.PIT_UNVERIFIED, sc.DATA_QUALITY_INVALID],
        context="m674-e2e",
    )
    text = json.dumps(summary, ensure_ascii=False)
    assert "C:\\" not in text and "/Users/" not in text
    assert "token" not in text.lower()
    assert summary["worst_status"] == sc.DATA_QUALITY_INVALID
    assert summary["exit_code"] == 6
    assert all("next_action" in item for item in summary["items"])


def test_formal_report_gate_rejects_all_non_pass_states() -> None:
    for status in sc.STATUS_REGISTRY:
        if status in {"PASS", "IN_COVERAGE"}:
            assert sc.formal_report_allowed(status) is True
        else:
            assert sc.formal_report_allowed(status) is False, status


def test_backtest_result_carries_status_through_serialization() -> None:
    from datetime import date

    from sqlalchemy import create_engine
    from sqlalchemy.orm import Session

    from app.models import Base, TradeCalendar
    from app.services import research_backtest as rb

    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as session:
        session.add(TradeCalendar(trade_date=date(2026, 1, 5)))
        session.commit()
        result = rb.run_signals(session, [rb.Signal("000001", date(2026, 1, 5))], strategy="t")
    payload = json.loads(json.dumps(result.research_eligibility, ensure_ascii=False))
    assert payload["status"] == "NON_PIT_EXPLORATORY"
    assert payload["formal_report_allowed"] is False
    assert result.formal_report_allowed is False


def test_pit_guard_status_matches_registry() -> None:
    from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility

    result = evaluate_backtest_eligibility(mode="STRICT_PIT")
    assert result.status in sc.STATUS_REGISTRY
    assert sc.formal_report_allowed(result.status) is False
    assert sc.exit_code_for(result.status) != 0
