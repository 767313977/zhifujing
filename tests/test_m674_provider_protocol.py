"""M6.7.4 B9：PIT / Universe Provider 协议与 FakeProvider 隔离。"""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from app.services.trend_engine import provider_protocol as pp


def _authz(budget: int = 5) -> pp.ProviderAuthorization:
    return pp.ProviderAuthorization(
        allowed_purposes=frozenset({"research_seed"}),
        allowed_datasets=frozenset({"security_status", "historical_universe"}),
        allowed_storage=frozenset({"memory"}),
        request_budget=budget,
    )


def _status(**overrides) -> pp.SecurityStatusRecord:
    base = pp.SecurityStatusRecord(
        security_id="600000",
        status_type="ST",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        announced_at="2025-12-25T00:00:00+00:00",
        known_at="2025-12-26T00:00:00+00:00",
        ingested_at="2025-12-26T01:00:00+00:00",
        source_id="fixture_source",
        source_record_id="status-1",
        revision=1,
    )
    return pp.SecurityStatusRecord(**{**base.__dict__, **overrides})


def _universe(**overrides) -> pp.UniverseRecord:
    base = pp.UniverseRecord(
        security_id="600000",
        universe_type="INDEX",
        state="INCLUDED",
        effective_from=date(2026, 1, 1),
        effective_to=None,
        known_at="2025-12-31T00:00:00+00:00",
        source_id="fixture_source",
        evidence_id="evidence-1",
        revision=1,
    )
    return pp.UniverseRecord(**{**base.__dict__, **overrides})


def _provider(budget: int = 5) -> pp.FakeProvider:
    return pp.FakeProvider(
        authorization=_authz(budget),
        coverage=pp.Coverage("security_status", date(2026, 1, 1), date(2026, 12, 31)),
        status_records=[_status()],
        universe_records=[_universe()],
    )


def _request(**overrides) -> pp.ProviderRequest:
    base = {
        "purpose": "research_seed",
        "dataset": "security_status",
        "storage": "memory",
        "security_id": "600000",
        "as_of_date": date(2026, 3, 1),
        "known_at": "2026-03-01T00:00:00+00:00",
    }
    base.update(overrides)
    return pp.ProviderRequest(**base)


def test_fake_provider_declares_no_network() -> None:
    provider = _provider()
    caps = provider.capabilities()
    assert caps["network"] is False
    assert caps["fixture"] is True


def test_fake_provider_has_no_network_client_imports() -> None:
    source = Path(pp.__file__).read_text(encoding="utf-8")
    for forbidden in ("import requests", "import httpx", "urllib.request", "socket", "http.client"):
        assert forbidden not in source


def test_zero_budget_rejects_before_any_fetch() -> None:
    provider = _provider(budget=0)
    with pytest.raises(pp.BudgetExceeded):
        provider.fetch_security_status(_request())
    assert provider.calls == 0


def test_unauthorized_purpose_dataset_storage_are_rejected() -> None:
    provider = _provider()
    with pytest.raises(pp.AuthorizationError):
        provider.fetch_security_status(_request(purpose="marketing"))
    with pytest.raises(pp.AuthorizationError):
        provider.fetch_security_status(_request(dataset="sector_member"))
    with pytest.raises(pp.AuthorizationError):
        provider.fetch_security_status(_request(storage="disk"))


def test_outside_coverage_is_explicit() -> None:
    provider = _provider()
    with pytest.raises(pp.CoverageError):
        provider.fetch_security_status(_request(as_of_date=date(2027, 5, 1)))
    assert pp.check_coverage(date(2026, 5, 1), provider.coverage)["status"] == "IN_COVERAGE"
    verdict = pp.check_coverage(date(2027, 5, 1), provider.coverage)
    assert verdict["status"] == "OUTSIDE_COVERAGE" and verdict["covered"] is False


def test_effective_date_and_known_at_are_separate() -> None:
    record = _status(effective_from=date(2026, 2, 1), known_at="2025-12-26T00:00:00+00:00")
    assert pp.validate_security_status(record)["valid"] is True
    backfilled = _status(announced_at="2026-01-10T00:00:00+00:00", known_at="2026-01-01T00:00:00+00:00")
    assert "KNOWN_BEFORE_ANNOUNCED" in pp.validate_security_status(backfilled)["flags"]


def test_missing_source_identity_is_rejected() -> None:
    assert "SOURCE_IDENTITY_MISSING" in pp.validate_security_status(_status(source_id=None))["flags"]
    assert "SOURCE_IDENTITY_MISSING" in pp.validate_universe(_universe(evidence_id=None))["flags"]


def test_future_effective_record_is_not_returned() -> None:
    provider = _provider()
    provider.status_records = [_status(effective_from=date(2026, 6, 1))]
    with pytest.raises(pp.PayloadInvalid):
        provider.fetch_security_status(_request(as_of_date=date(2026, 3, 1)))


def test_idempotent_repeat_fetch() -> None:
    provider = _provider()
    first = provider.fetch_security_status(_request())
    second = provider.fetch_security_status(_request())
    assert [item.__dict__ for item in first] == [item.__dict__ for item in second]
    assert len(provider.log) == 1


def test_supersedes_chain_and_cycle_detection() -> None:
    original = _status(source_record_id="a", revision=1)
    correction = _status(source_record_id="b", revision=2, supersedes="a", status_type="NORMAL")
    heads = pp.resolve_supersedes([original, correction])
    assert heads["a"].source_record_id == "b"
    assert pp.pick_current([original, correction])["b"].status_type == "NORMAL"

    cyclic_a = _status(source_record_id="a", supersedes="b")
    cyclic_b = _status(source_record_id="b", supersedes="a")
    with pytest.raises(pp.PayloadInvalid):
        pp.resolve_supersedes([cyclic_a, cyclic_b])

    with pytest.raises(pp.PayloadInvalid):
        pp.resolve_supersedes([_status(source_record_id="c", supersedes="missing")])


def test_fixture_payload_never_gets_formal_pass() -> None:
    provider = _provider()
    verdict = provider.validate_payload([_status()])
    assert verdict["valid"] is True
    assert verdict["quality_status"] == pp.QUALITY_FIXTURE
    assert verdict["formal_report_allowed"] is False


def test_universe_records_validate_and_fetch() -> None:
    provider = _provider()
    records = provider.fetch_historical_universe(
        _request(dataset="historical_universe", security_id=None)
    )
    assert records and records[0].universe_type == "INDEX"
    assert pp.validate_universe(_universe(state="MAYBE"))["valid"] is False


def test_fake_provider_satisfies_protocol() -> None:
    assert isinstance(_provider(), pp.ProviderAdapter)
