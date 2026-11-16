"""M6.7.4 B2：research_backtest 服务级准入（CLI 之外的第二道门）。"""

from __future__ import annotations

import ast
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app.models import Base, StockDaily, TradeCalendar
from app.services import research_backtest as rb
from app.services.trend_engine.pit_guard import (
    PIT_POLICY_VERSION,
    ResearchMode,
    evaluate_backtest_eligibility,
)

D0 = date(2026, 1, 5)
D1 = D0 + timedelta(days=1)


@pytest.fixture()
def session():
    engine = create_engine("sqlite://", future=True)
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add_all(TradeCalendar(trade_date=day) for day in (D0, D1))
        db.add(
            StockDaily(
                trade_date=D0,
                code="000001",
                name="测试",
                open=10.0,
                high=10.1,
                low=9.9,
                close=10.0,
                pct_chg=0.0,
                amount=1e8,
            )
        )
        db.add(
            StockDaily(
                trade_date=D1,
                code="000001",
                name="测试",
                open=10.2,
                high=10.5,
                low=10.1,
                close=10.4,
                pct_chg=4.0,
                amount=1e8,
            )
        )
        db.commit()
        yield db


def _signals() -> list[rb.Signal]:
    return [rb.Signal("000001", D0)]


def test_library_default_is_exploratory_and_cannot_produce_formal(session):
    result = rb.run_signals(session, _signals(), strategy="t", horizons=(1,))
    assert result.research_mode == ResearchMode.NON_PIT_EXPLORATORY.value
    assert result.formal_report_allowed is False
    assert result.research_eligibility["status"] == "NON_PIT_EXPLORATORY"
    with pytest.raises(Exception):
        rb.require_formal_backtest(result)


def test_strict_mode_blocks_before_reading_market_data():
    """守卫必须在读行情前执行：空库（无表）也应先抛准入错误。"""
    engine = create_engine("sqlite://", future=True)
    with Session(engine) as empty:
        with pytest.raises(Exception) as exc:
            rb.run_signals(
                empty,
                _signals(),
                strategy="t",
                research_mode=ResearchMode.STRICT_PIT,
                as_of_date="2026-01-05",
                known_at="2026-01-05",
            )
        assert "STATUS_SOURCE_MISSING" in str(exc.value)


def test_forged_eligibility_cannot_upgrade_formal(session):
    forged = {
        "mode": "STRICT_PIT",
        "status": "PASS",
        "eligible": True,
        "formal_report_allowed": True,
        "reasons": [],
        "policy_version": PIT_POLICY_VERSION,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "as_of_date": "2026-01-05",
        "known_at": "2026-01-05",
    }
    result = rb.run_signals(
        session,
        _signals(),
        strategy="t",
        horizons=(1,),
        research_mode=ResearchMode.STRICT_PIT,
        eligibility=forged,
        as_of_date="2026-01-05",
        known_at="2026-01-05",
        status_quality="VERIFIED",
    )
    # 内部重算通过（上下文齐全）时，伪造结构本身不会降级；但只要内部不通过就绝不能升级
    assert result.formal_report_allowed is True  # 合法证据 + 合法上下文

    # 内部证据不足时，无论外部 token 怎么写，strict 都必须在读行情前阻断
    with pytest.raises(Exception) as exc:
        rb.run_signals(
            session,
            _signals(),
            strategy="t",
            horizons=(1,),
            research_mode=ResearchMode.STRICT_PIT,
            eligibility=forged,
            as_of_date="2026-01-05",
            known_at="2026-01-05",
            status_quality=None,
        )
    assert "STATUS_SOURCE_MISSING" in str(exc.value)


def test_forged_eligible_without_context_is_rejected(session):
    forged = {
        "mode": "STRICT_PIT",
        "status": "PASS",
        "eligible": True,
        "formal_report_allowed": True,
        "reasons": [],
        "policy_version": PIT_POLICY_VERSION,
        "evaluated_at": datetime.now(timezone.utc).isoformat(),
        "as_of_date": None,
        "known_at": None,
    }
    with pytest.raises(Exception):
        rb.run_signals(
            session,
            _signals(),
            strategy="t",
            research_mode=ResearchMode.STRICT_PIT,
            eligibility=forged,
        )


def test_stale_and_policy_mismatch_eligibility_is_rejected():
    stale = rb.EligibilityResult(
        mode="STRICT_PIT",
        status="PASS",
        eligible=True,
        formal_report_allowed=True,
        policy_version=PIT_POLICY_VERSION,
        evaluated_at=(datetime.now(timezone.utc) - timedelta(hours=6)).isoformat(),
        as_of_date="2026-01-05",
        known_at="2026-01-05",
    )
    resolved = rb.resolve_research_eligibility(
        research_mode=ResearchMode.STRICT_PIT,
        eligibility=stale,
        as_of_date="2026-01-05",
        known_at="2026-01-05",
        status_quality="VERIFIED",
    )
    assert resolved.eligible is False
    assert "ELIGIBILITY_STALE" in resolved.reasons

    old_policy = rb.EligibilityResult(
        mode="STRICT_PIT",
        status="PASS",
        eligible=True,
        formal_report_allowed=True,
        policy_version="pit-0",
        evaluated_at=datetime.now(timezone.utc).isoformat(),
        as_of_date="2026-01-05",
        known_at="2026-01-05",
    )
    resolved = rb.resolve_research_eligibility(
        research_mode=ResearchMode.STRICT_PIT,
        eligibility=old_policy,
        as_of_date="2026-01-05",
        known_at="2026-01-05",
        status_quality="VERIFIED",
    )
    assert resolved.eligible is False
    assert "ELIGIBILITY_POLICY_MISMATCH" in resolved.reasons


def test_context_mismatch_is_rejected():
    current = rb.EligibilityResult(
        mode="STRICT_PIT",
        status="PASS",
        eligible=True,
        formal_report_allowed=True,
        policy_version=PIT_POLICY_VERSION,
        evaluated_at=datetime.now(timezone.utc).isoformat(),
        as_of_date="2026-01-05",
        known_at="2026-01-05",
    )
    resolved = rb.resolve_research_eligibility(
        research_mode=ResearchMode.STRICT_PIT,
        eligibility=current,
        as_of_date="2026-02-01",
        known_at="2026-01-05",
        status_quality="VERIFIED",
    )
    assert resolved.eligible is False
    assert "ELIGIBILITY_CONTEXT_MISMATCH" in resolved.reasons


def test_exploratory_result_cannot_be_promoted_by_require_formal(session):
    result = rb.run_signals(
        session, _signals(), strategy="t", horizons=(1,), research_mode="NON_PIT_EXPLORATORY"
    )
    with pytest.raises(Exception) as exc:
        rb.require_formal_backtest(result)
    assert "NON_PIT_EXPLORATORY_MODE" in str(exc.value)


def test_unknown_research_mode_is_not_eligible():
    resolved = rb.resolve_research_eligibility(research_mode="TOTALLY_UNKNOWN")
    assert resolved.eligible is False
    assert resolved.formal_report_allowed is False
    assert "UNKNOWN_RESEARCH_MODE" in resolved.reasons


def test_run_signals_signature_exposes_guard_parameters():
    source = Path(rb.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    func = next(
        node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == "run_signals"
    )
    names = {arg.arg for arg in func.args.kwonlyargs}
    for required in ("research_mode", "eligibility", "as_of_date", "known_at", "status_quality"):
        assert required in names
    body = ast.get_source_segment(source, func) or ""
    assert "resolve_research_eligibility(" in body
    assert "require_backtest_eligible(" in body


def test_grade_result_always_carries_eligibility(session):
    result = rb.run_signals(session, _signals(), strategy="t", horizons=(1,))
    for key in ("mode", "status", "eligible", "formal_report_allowed", "policy_version", "evaluated_at"):
        assert key in result.research_eligibility
    assert result.research_eligibility["evaluated_at"]


def test_eligibility_evaluated_at_is_fresh():
    result = evaluate_backtest_eligibility(
        mode=ResearchMode.STRICT_PIT, as_of_date="2026-01-05", known_at="2026-01-05", status_quality="VERIFIED"
    )
    assert result.evaluated_at
    assert result.is_stale(max_age_seconds=3600) is False
