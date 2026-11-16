"""M6.7.3 B9：端到端 16 条链路。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.schemas import StockDailyRow
from app.services import data_revision as dr
from app.services.patterns import build_return_chain_bars, has_missing_amount, has_missing_volume
from app.services.trend_engine import cache_identity as ci
from app.services.trend_engine import price_series
from app.services.trend_engine.coverage import DatasetCoverage, check_coverage
from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility
from app.services.trend_engine.pricing import (
    EXECUTION_POLICY,
    SIGNAL_POLICY,
    PriceDomainViolation,
)
from app.services.trend_engine.trade_sim import DailyBar, SimConfig, simulate
from app.services.trend_engine.universe import SecurityRef, build_historical_universe


def _rows(count: int = 5, **overrides) -> list[dict]:
    start = date(2026, 1, 5)
    rows = []
    for index in range(count):
        row = {
            "date": start + timedelta(days=index),
            "open": 10.0 + index * 0.01,
            "high": 10.5 + index * 0.01,
            "low": 9.5 + index * 0.01,
            "close": 10.2 + index * 0.01,
            "volume": 1000.0,
            "amount": 10200.0,
            "pct_chg": 0.1,
        }
        row.update(overrides)
        rows.append(row)
    return rows


def test_01_raw_to_metadata_to_trend() -> None:
    bars = build_return_chain_bars(_rows(), "600000")
    assert price_series.ensure_series_domain(bars, SIGNAL_POLICY).price_domain.value == "SYNTHETIC_RETURN_CHAIN"


def test_02_synthetic_allowed_for_research() -> None:
    bars = build_return_chain_bars(_rows(), "600000")
    assert float(bars.close[-1]) > 0
    assert bars.price_metadata["is_estimated"] is True


def test_03_synthetic_execution_rejected() -> None:
    bars = build_return_chain_bars(_rows(), "600000")
    with pytest.raises(PriceDomainViolation):
        price_series.ensure_series_domain(bars, EXECUTION_POLICY)


def test_04_unknown_cache_rejected() -> None:
    with pytest.raises(ci.CacheIdentityError):
        ci.build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="abc",
            params={"w": 1},
            price_domain="UNKNOWN",
            data_revision="r1",
            algorithm_version="a1",
            pit_policy_version="pit-1",
        )


def test_05_missing_revision_no_cache(monkeypatch) -> None:
    class _State:
        ready = False
        reason = "missing"

    monkeypatch.setattr(dr, "status", lambda session: _State())
    with pytest.raises(ci.CacheIdentityUnavailable):
        ci.resolve_db_identity(object())


def test_06_strict_pit_blocked_without_source() -> None:
    result = evaluate_backtest_eligibility(mode="STRICT_PIT", as_of_date="2026-09-30", known_at="2026-10-01")
    assert result.eligible is False
    assert result.status == "PIT_UNVERIFIED"


def test_07_current_snapshot_blocked_for_strict() -> None:
    result = evaluate_backtest_eligibility(mode="CURRENT_SNAPSHOT_ONLY")
    assert result.eligible is False


def test_08_unknown_universe_blocks_formal() -> None:
    decision = build_historical_universe(
        securities=[SecurityRef("600000")],
        as_of_date="2026-09-30",
        known_at="2026-10-01",
        repository=None,
        universe_revision="u-1",
    )
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-09-30",
        known_at="2026-10-01",
        status_quality="VERIFIED",
        universe_decision=decision,
    )
    assert result.eligible is False


def test_09_outside_coverage() -> None:
    coverage = DatasetCoverage("stock_concept", None, date(2025, 3, 5), date(2026, 9, 28), 384)
    assert check_coverage(date(2025, 1, 1), coverage)["status"] == "OUTSIDE_COVERAGE"


def test_10_no_coverage_data() -> None:
    empty = DatasetCoverage("stock_concept", None, None, None, 0)
    assert check_coverage(date(2026, 1, 5), empty)["status"] == "NO_COVERAGE_DATA"


def test_11_volume_zero_vs_missing() -> None:
    zero = build_return_chain_bars(_rows(1, volume=0.0), "600000")
    missing = build_return_chain_bars(_rows(1, volume=None), "600000")
    assert has_missing_volume(zero) is False
    assert has_missing_volume(missing) is True


def test_12_amount_zero_vs_missing() -> None:
    zero = build_return_chain_bars(_rows(1, amount=0.0), "600000")
    missing = build_return_chain_bars(_rows(1, amount=None), "600000")
    assert has_missing_amount(zero) is False
    assert has_missing_amount(missing) is True


def test_13_public_api_schema_unchanged() -> None:
    assert "price_domain" not in StockDailyRow.model_fields


def test_14_disposable_db_commit_and_rollback(tmp_path) -> None:
    db = tmp_path / "e2e.db"
    engine = create_engine(f"sqlite:///{db.as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE stock_daily (trade_date DATE, code TEXT)")
    with Session(engine) as session:
        dr.install(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-09-30','600000')"))
        session.commit()
        committed = session.execute(text("SELECT revision FROM data_revision WHERE domain='stock_daily'")).scalar_one()
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-10-01','600000')"))
        session.rollback()
        after_rollback = session.execute(
            text("SELECT revision FROM data_revision WHERE domain='stock_daily'")
        ).scalar_one()
    assert committed == 1
    assert after_rollback == committed


def test_15_revision_change_causes_cache_miss(tmp_path) -> None:
    db = tmp_path / "cache.db"
    engine = create_engine(f"sqlite:///{db.as_posix()}")
    with engine.begin() as connection:
        connection.exec_driver_sql("CREATE TABLE stock_daily (trade_date DATE, code TEXT)")
    with Session(engine) as session:
        dr.install(session)
        first = ci.resolve_db_identity(session)
        session.execute(text("INSERT INTO stock_daily VALUES ('2026-09-30','600000')"))
        session.commit()
        second = ci.resolve_db_identity(session)
    assert first != second


def test_16_same_input_is_deterministic(monkeypatch) -> None:
    class _State:
        ready = True
        identity = ("db", ("p", 1, 1), "u")
        version = (("stock_daily", 1),)
        reason = ""

    monkeypatch.setattr(dr, "status", lambda session: _State())
    left = ci.build_guarded_feature_key(
        object(), params={"w": 20}, price_domain="SYNTHETIC_RETURN_CHAIN", algorithm_version="a1"
    )
    right = ci.build_guarded_feature_key(
        object(), params={"w": 20}, price_domain="SYNTHETIC_RETURN_CHAIN", algorithm_version="a1"
    )
    assert left == right


def test_ledger_identity_holds_with_missing_amount() -> None:
    day = date(2026, 1, 5)
    bars = {day: DailyBar(open=10.0, high=10.5, low=9.5, close=10.2, pct=2.0, amount=None, volume=1e6)}
    result = simulate(
        bars_by_code={"600000": bars},
        calendar=[day],
        signals=[],
        config=SimConfig(signal_price_mode="RAW_APPROX"),
    )
    for _day, cash, value, equity in result.ledger:
        assert round(cash + value, 6) == pytest.approx(equity, abs=1e-6)
