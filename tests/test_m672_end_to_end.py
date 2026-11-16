"""M6.7.2 B10：跨模块端到端链路（12 条）。"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.schemas import StockDailyRow
from app.services.patterns import MissingBarValue, build_return_chain_bars
from app.services.trend_engine import cache_identity as ci
from app.services.trend_engine import price_series
from app.services.trend_engine.coverage import DatasetCoverage, check_coverage
from app.services.trend_engine.pit_guard import evaluate_backtest_eligibility
from app.services.trend_engine.pricing import (
    EXECUTION_POLICY,
    SIGNAL_POLICY,
    PriceDomain,
    PriceDomainViolation,
    PriceSeriesMetadata,
    describe_price_domain,
)
from app.services.trend_engine.security_status import current_name_heuristic
from app.services.trend_engine.trade_sim import DailyBar, SimConfig, simulate
from app.services.trend_engine.universe import SecurityRef, build_historical_universe


def _rows(closes: list[float]) -> list[dict]:
    rows = []
    start = date(2026, 1, 5)
    previous = closes[0]
    for index, close in enumerate(closes):
        pct = 0.0 if index == 0 else round((close / previous - 1) * 100, 4)
        rows.append(
            {
                "date": start + timedelta(days=index),
                "open": close,
                "high": close,
                "low": close,
                "close": close,
                "volume": 1000.0,
                "amount": close * 1000.0,
                "pct_chg": pct,
            }
        )
        previous = close
    return rows


def test_01_daily_bars_to_signal_metadata() -> None:
    bars = build_return_chain_bars(_rows([10.0, 10.2, 10.4]), "600000")
    assert price_series.ensure_series_domain(bars, SIGNAL_POLICY).price_domain is PriceDomain.SYNTHETIC_RETURN_CHAIN


def test_02_synthetic_display_label_is_explicit() -> None:
    label = describe_price_domain(PriceSeriesMetadata(price_domain=PriceDomain.SYNTHETIC_RETURN_CHAIN))
    assert "收益链合成" in label["display_label"]
    assert "前复权" not in label["display_label"]


def test_03_synthetic_execution_rejected() -> None:
    bars = build_return_chain_bars(_rows([10.0, 10.1]), "600000")
    with pytest.raises(PriceDomainViolation):
        price_series.ensure_series_domain(bars, EXECUTION_POLICY)


def test_04_unknown_domain_cache_rejected() -> None:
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


def test_05_missing_revision_fails_closed(monkeypatch) -> None:
    class _State:
        ready = False
        reason = "missing"

    from app.services import data_revision

    monkeypatch.setattr(data_revision, "status", lambda session: _State())
    with pytest.raises(ci.CacheIdentityUnavailable):
        ci.resolve_db_identity(object())


def test_06_current_name_is_not_historical() -> None:
    heuristic = current_name_heuristic("ST某某")
    assert heuristic["historical_usable"] is False
    result = evaluate_backtest_eligibility(mode="CURRENT_SNAPSHOT_ONLY")
    assert result.status == "PIT_UNVERIFIED"


def test_07_universe_unknown_blocks_strict() -> None:
    decision = build_historical_universe(
        securities=[SecurityRef("600000")],
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        repository=None,
        universe_revision="u-1",
    )
    result = evaluate_backtest_eligibility(
        mode="STRICT_PIT",
        as_of_date="2026-11-13",
        known_at="2026-11-14",
        status_quality="VERIFIED",
        universe_decision=decision,
    )
    assert result.eligible is False


def test_08_concept_before_coverage() -> None:
    coverage = DatasetCoverage("stock_concept", None, date(2025, 3, 5), date(2026, 9, 28), 384)
    assert check_coverage(date(2025, 1, 1), coverage)["status"] == "OUTSIDE_COVERAGE"


def test_09_missing_return_is_not_zero() -> None:
    with pytest.raises(MissingBarValue):
        build_return_chain_bars([_rows([10.0])[0], {**_rows([10.0])[0], "pct_chg": None}], "600000")


def test_10_execution_ledger_identity_holds() -> None:
    day = date(2026, 1, 5)
    bars = {day: DailyBar(open=10.0, high=10.5, low=9.5, close=10.2, pct=2.0, amount=1e8, volume=1e6)}
    result = simulate(
        bars_by_code={"600000": bars},
        calendar=[day],
        signals=[],
        config=SimConfig(signal_price_mode="RAW_APPROX"),
    )
    for _day, cash, value, equity in result.ledger:
        assert round(cash + value, 6) == pytest.approx(equity, abs=1e-6)


def test_11_public_schema_unchanged() -> None:
    assert "price_domain" not in StockDailyRow.model_fields


def test_12_cache_key_is_deterministic(monkeypatch) -> None:
    class _State:
        ready = True
        identity = ("db", ("p", 1, 2), "u")
        version = (("stock_daily", 1),)
        reason = ""

    from app.services import data_revision

    monkeypatch.setattr(data_revision, "status", lambda session: _State())
    left = ci.build_guarded_feature_key(
        object(), params={"w": 20}, price_domain="SYNTHETIC_RETURN_CHAIN", algorithm_version="a1"
    )
    right = ci.build_guarded_feature_key(
        object(), params={"w": 20}, price_domain="SYNTHETIC_RETURN_CHAIN", algorithm_version="a1"
    )
    assert left == right
