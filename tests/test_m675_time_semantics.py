"""M6.7.5 B3：历史时间与 PIT 语义契约。"""

from __future__ import annotations

from datetime import date, datetime

import pytest

from app.services.trend_engine import time_semantics as ts


def _dt(text: str) -> datetime:
    return datetime.fromisoformat(text)


def test_naive_datetime_is_rejected() -> None:
    with pytest.raises(ts.TimeSemanticsError):
        ts.parse_aware("2026-01-05T10:00:00", field_name="known_at")
    with pytest.raises(ts.TimeSemanticsError):
        ts.parse_aware(datetime(2026, 1, 5, 10, 0), field_name="known_at")


def test_aware_datetime_is_accepted_and_timezone_converted() -> None:
    parsed = ts.parse_aware("2026-01-05T10:00:00+00:00")
    assert parsed.tzinfo is not None
    converted = ts.to_timezone(parsed, "Asia/Shanghai")
    assert converted.hour == 18
    with pytest.raises(ts.TimeSemanticsError):
        ts.to_timezone(parsed, "Mars/Olympus")


def test_announcement_cannot_be_backfilled() -> None:
    facts = ts.TimeFacts(
        announced_at=_dt("2026-01-10T00:00:00+00:00"),
        known_at=_dt("2026-01-05T00:00:00+00:00"),
        ingested_at=_dt("2026-01-11T00:00:00+00:00"),
    )
    verdict = ts.validate_time_facts(facts)
    assert "KNOWN_BEFORE_ANNOUNCED" in verdict["flags"]
    assert verdict["valid"] is False


def test_effective_and_known_are_independent() -> None:
    facts = ts.TimeFacts(
        effective_at=_dt("2026-02-01T00:00:00+00:00"),
        announced_at=_dt("2026-01-10T00:00:00+00:00"),
        known_at=_dt("2026-01-11T00:00:00+00:00"),
        ingested_at=_dt("2026-01-12T00:00:00+00:00"),
        as_of=_dt("2026-01-20T00:00:00+00:00"),
        as_of_precision=ts.AsOfPrecision.TRADING_CLOSE,
        trading_date=date(2026, 1, 20),
        calendar_version="cal-1",
    )
    verdict = ts.validate_time_facts(facts)
    # 生效在未来（合法），但 as_of 时刻还看不到 → 明确标记
    assert "EFFECTIVE_AFTER_AS_OF" in verdict["flags"]
    assert verdict["pit_verified"] is True


def test_missing_known_at_is_pit_unverified() -> None:
    verdict = ts.validate_time_facts(ts.TimeFacts(as_of=_dt("2026-01-20T00:00:00+00:00")))
    assert verdict["status"] == ts.STATUS_PIT_UNVERIFIED
    assert verdict["pit_verified"] is False


def test_as_of_precision_and_trading_date_are_required() -> None:
    facts = ts.TimeFacts(as_of=_dt("2026-01-20T00:00:00+00:00"), known_at=_dt("2026-01-19T00:00:00+00:00"))
    flags = ts.validate_time_facts(facts)["flags"]
    assert "AS_OF_PRECISION_MISSING" in flags
    assert "CALENDAR_VERSION_MISSING" in flags


def test_range_is_double_closed() -> None:
    window = ts.normalize_range(date(2026, 1, 5), date(2026, 1, 7))
    assert window.contains(date(2026, 1, 5))
    assert window.contains(date(2026, 1, 7))
    assert not window.contains(date(2026, 1, 8))
    with pytest.raises(ts.TimeSemanticsError):
        ts.normalize_range(date(2026, 1, 7), date(2026, 1, 5))


def test_future_factor_cannot_be_used() -> None:
    with pytest.raises(ts.TimeSemanticsError):
        ts.require_factor_known_at(
            _dt("2026-02-01T00:00:00+00:00"), _dt("2026-01-20T00:00:00+00:00")
        )
    ts.require_factor_known_at(_dt("2026-01-01T00:00:00+00:00"), _dt("2026-01-20T00:00:00+00:00"))


def test_require_time_contract_blocks_invalid_only() -> None:
    ok = ts.TimeFacts(
        announced_at=_dt("2026-01-01T00:00:00+00:00"),
        known_at=_dt("2026-01-02T00:00:00+00:00"),
        ingested_at=_dt("2026-01-03T00:00:00+00:00"),
    )
    assert ts.require_time_contract(ok)["pit_verified"] is True

    bad = ts.TimeFacts(
        announced_at=_dt("2026-01-10T00:00:00+00:00"),
        known_at=_dt("2026-01-05T00:00:00+00:00"),
    )
    with pytest.raises(ts.TimeSemanticsError):
        ts.require_time_contract(bad)


def test_describe_as_of_is_explicit() -> None:
    payload = ts.describe_as_of(ts.AsOfPrecision.TRADING_CLOSE, date(2026, 1, 5))
    assert payload["precision"] == "TRADING_CLOSE"
    assert payload["timezone"] == "Asia/Shanghai"
    assert "收盘" in payload["meaning"]
