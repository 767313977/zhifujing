"""M6.7.4 B3：研究产物血缘 manifest 与正式报告门禁。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.services.trend_engine import artifact_manifest as am

EXPLORATORY_REASONS = {
    "data_revision": "revision 未安装（探索运行）",
    "db_identity": "revision 不可用",
    "price_domain": "尚未接入复权因子",
    "as_of_date": "探索运行未固定 as_of",
    "known_at": "探索运行未固定 known_at",
    "universe_revision": "无历史 universe",
    "coverage_window": "无覆盖窗口",
}


def _exploratory() -> am.ArtifactManifest:
    return am.build_manifest(
        artifact_id="bt-001",
        artifact_type="backtest_json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={
            "mode": "NON_PIT_EXPLORATORY",
            "status": "NON_PIT_EXPLORATORY",
            "eligible": True,
            "formal_report_allowed": False,
        },
        params={"top": 20},
        unknown_reasons=EXPLORATORY_REASONS,
    )


def _formal() -> am.ArtifactManifest:
    return am.build_manifest(
        artifact_id="bt-002",
        artifact_type="backtest_json",
        research_mode="STRICT_PIT",
        formal_report_allowed=True,
        quality_status="PASS",
        eligibility_result={
            "mode": "STRICT_PIT",
            "status": "PASS",
            "eligible": True,
            "formal_report_allowed": True,
        },
        code_sha="a" * 40,
        branch="feat/test",
        price_domain="VERIFIED_QFQ",
        price_series_metadata={"adjustment_type": "FORWARD", "factor_version": "v1"},
        data_revision="rev-42",
        db_identity="DBHASH-ABC",
        dataset_ids=["stock_daily"],
        provider_ids=["fixture"],
        as_of_date="2026-09-30",
        known_at="2026-10-01",
        universe_revision="u-1",
        coverage_window={"start": "2026-01-01", "end": "2026-09-30"},
        algorithm_version="algo-1",
        params={"top": 20},
        pit_policy_version="pit-1",
    )


def test_defaults_are_explicit_unknown_and_flagged() -> None:
    manifest = am.build_manifest(
        artifact_id="x",
        artifact_type="csv",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
    )
    verdict = am.validate_manifest(manifest)
    assert verdict["valid"] is False
    assert any(flag.startswith("UNKNOWN_WITHOUT_REASON") for flag in verdict["flags"])
    assert manifest.data_revision == am.DATA_REVISION_UNKNOWN
    assert manifest.price_domain == am.UNKNOWN


def test_exploratory_manifest_with_reasons_is_valid() -> None:
    verdict = am.validate_manifest(_exploratory())
    assert verdict["valid"] is True, verdict["flags"]
    assert verdict["formal_report_allowed"] is False


def test_formal_manifest_complete_is_valid() -> None:
    verdict = am.validate_manifest(_formal())
    assert verdict["valid"] is True, verdict["flags"]
    am.require_formal_manifest(_formal())


def test_formal_without_identity_is_rejected() -> None:
    manifest = am.build_manifest(
        artifact_id="x",
        artifact_type="backtest_json",
        research_mode="STRICT_PIT",
        formal_report_allowed=True,
        quality_status="PASS",
        eligibility_result={"formal_report_allowed": True},
        price_domain="VERIFIED_QFQ",
        price_series_metadata={"adjustment_type": "FORWARD"},
        universe_revision="u-1",
        coverage_window={"start": "2026-01-01", "end": "2026-09-30"},
        params={},
        pit_policy_version="pit-1",
    )
    verdict = am.validate_manifest(manifest)
    assert verdict["valid"] is False
    assert "FORMAL_DATA_REVISION_UNKNOWN" in verdict["flags"]
    assert "FORMAL_DB_IDENTITY_UNKNOWN" in verdict["flags"]
    with pytest.raises(am.ManifestError):
        am.require_formal_manifest(manifest)


def test_formal_without_eligible_result_is_rejected() -> None:
    base = _formal()
    payload = base.as_dict()
    payload["eligibility_result"] = {"formal_report_allowed": False}
    payload["artifact_hash"] = am.manifest_hash(payload)
    verdict = am.validate_manifest(payload)
    assert "FORMAL_WITHOUT_ELIGIBLE_RESULT" in verdict["flags"]


def test_absolute_paths_are_rejected() -> None:
    with pytest.raises(am.ManifestError):
        am.build_manifest(
            artifact_id="x",
            artifact_type="json",
            research_mode="NON_PIT_EXPLORATORY",
            formal_report_allowed=False,
            quality_status="NON_PIT_EXPLORATORY",
            eligibility_result={},
            db_identity=r"C:\Users\someone\data\b1_research.db",
        )


def test_formal_write_is_blocked_and_leaves_no_file(tmp_path: Path) -> None:
    target = tmp_path / "formal" / "report.json"
    with pytest.raises(am.ManifestError):
        am.write_artifact(target, {"a": 1}, _exploratory(), formal=True)
    assert not target.exists()
    assert not target.with_name(target.name + ".manifest.json").exists()


def test_exploratory_write_creates_sidecar_with_matching_hash(tmp_path: Path) -> None:
    target = tmp_path / "out" / "bt.json"
    result = am.write_artifact(target, {"horizon": 5, "mean": 1.2}, _exploratory())
    sidecar = Path(result["manifest"])
    assert target.exists() and sidecar.exists()
    data = json.loads(sidecar.read_text(encoding="utf-8"))
    body = target.read_text(encoding="utf-8")
    import hashlib

    assert data["artifact_hash"] == hashlib.sha256(body.encode("utf-8")).hexdigest().upper()
    verdict = am.validate_manifest(data)
    assert verdict["valid"] is True, verdict["flags"]


def test_manifest_hash_is_deterministic_and_params_sensitive() -> None:
    first = am.build_manifest(
        artifact_id="x",
        artifact_type="json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
        params={"a": 1},
        unknown_reasons=EXPLORATORY_REASONS,
        created_at="2026-11-16T00:00:00+00:00",
    )
    second = am.build_manifest(
        artifact_id="x",
        artifact_type="json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
        params={"a": 1},
        unknown_reasons=EXPLORATORY_REASONS,
        created_at="2026-11-16T00:00:00+00:00",
    )
    assert first.artifact_hash == second.artifact_hash
    changed = am.build_manifest(
        artifact_id="x",
        artifact_type="json",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="NON_PIT_EXPLORATORY",
        eligibility_result={"formal_report_allowed": False},
        params={"a": 2},
        unknown_reasons=EXPLORATORY_REASONS,
        created_at="2026-11-16T00:00:00+00:00",
    )
    assert changed.artifact_hash != first.artifact_hash
    assert changed.params_hash != first.params_hash


def test_tampered_sidecar_is_detected(tmp_path: Path) -> None:
    target = tmp_path / "bt.json"
    result = am.write_artifact(target, {"x": 1}, _exploratory())
    data = json.loads(Path(result["manifest"]).read_text(encoding="utf-8"))
    data["quality_status"] = "PASS"
    verdict = am.validate_manifest(data)
    assert verdict["valid"] is False
    assert "MANIFEST_SIGNATURE_MISMATCH" in verdict["flags"]
