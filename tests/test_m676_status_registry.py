"""M6.7.6 B10：状态注册表分层与 fail-closed 行为。"""

from __future__ import annotations

import json

import pytest

from app.services.trend_engine import artifact_manifest as am
from app.services.trend_engine import scheduler_temporal as st
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine import status_registry as sr


def test_layers_are_distinct_and_counts_documented() -> None:
    assert len(sr.QUALITY_STATUSES) == 15
    assert len(sc.STATUS_CATEGORIES) == 17
    assert len(sr.DECISION_CATEGORIES) == 7
    assert len(sr.CLASSIFICATION_ONLY) == 2
    assert sr.CLASSIFICATION_ONLY == {sc.CATEGORY_AUTHORIZATION, sc.CATEGORY_PARAMETER}
    assert sr.layer_of("PASS") is sr.Layer.QUALITY
    assert sr.layer_of(sc.CATEGORY_AUTHORIZATION) is sr.Layer.DECISION
    assert sr.layer_of("ELIGIBLE") is sr.Layer.ELIGIBILITY
    assert sr.layer_of("SUCCESS") is sr.Layer.JOB
    assert sr.layer_of("NOT_A_STATUS") is sr.Layer.UNKNOWN


def test_registry_self_check_passes() -> None:
    verdict = sr.validate_registry()
    assert verdict["valid"] is True
    assert verdict["problems"] == []
    assert verdict["taxonomy_version"] == "m676-status-1"


def test_every_quality_status_has_owner_category_and_exit() -> None:
    for status in sr.QUALITY_STATUSES:
        descriptor = sr.describe(status)
        assert descriptor.owner
        assert descriptor.category in sr.FAILURE_CLASSES
        assert descriptor.exit_code in {0, 2, 3, 4, 5, 6}
        assert sr.layer_of(status) is sr.Layer.QUALITY


def test_unknown_status_is_rejected() -> None:
    with pytest.raises(sr.UnknownStatus):
        sr.describe("NOT_A_STATUS")
    with pytest.raises(sr.UnknownStatus):
        sr.require_known("NOT_A_STATUS")
    with pytest.raises(sr.UnknownStatus):
        sr.severity("NOT_A_STATUS")
    with pytest.raises(sr.UnknownStatus):
        sr.is_pass("NOT_A_STATUS")


def test_degraded_states_never_become_pass() -> None:
    # UNKNOWN 是 eligibility 的显式取值：允许被识别，但绝不算 PASS
    assert sr.is_pass("UNKNOWN") is False
    assert sr.describe("UNKNOWN").exit_code != 0
    for status in ("PARTIAL", sc.PIT_UNVERIFIED, "NOT_ELIGIBLE"):
        assert sr.is_pass(status) is False
    with pytest.raises(sr.UnknownStatus):
        sr.is_pass("NOT_A_STATUS")


def test_partial_and_unverified_are_not_formal() -> None:
    for status in ("PARTIAL", "NON_PIT_EXPLORATORY", sc.PIT_UNVERIFIED):
        assert sr.describe(status).formal_report_allowed is False
        assert sr.describe(status).exit_code != 0


def test_authorization_maps_to_5_not_data_gap() -> None:
    descriptor = sr.describe(sc.CATEGORY_AUTHORIZATION)
    assert descriptor.exit_code == 5
    assert descriptor.category == sc.CATEGORY_AUTHORIZATION
    assert descriptor.exit_code != 3


def test_parameter_and_integrity_never_zero() -> None:
    assert sr.describe(sc.CATEGORY_PARAMETER).exit_code == 2
    assert sr.describe(sc.DATA_QUALITY_INVALID).exit_code == 6
    # 内部错误不得被当作成功空数组
    assert sr.describe(sc.DATA_QUALITY_INVALID).category == sc.CATEGORY_INTEGRITY


def test_merge_takes_worst_and_empty_is_unknown() -> None:
    assert sr.merge_statuses([]) == "UNKNOWN"
    merged = sr.merge_statuses(["PASS", "PARTIAL", "PASS"])
    assert merged == "PARTIAL"
    assert sr.merge_statuses(["PASS", "IN_COVERAGE"]) == "PASS"
    assert sr.merge_statuses(["PARTIAL", sc.DATA_QUALITY_INVALID]) == sc.DATA_QUALITY_INVALID
    with pytest.raises(sr.UnknownStatus):
        sr.merge_statuses(["PASS", "NOT_A_STATUS"])


def test_transition_matrix_forbids_upgrade() -> None:
    assert sr.can_transition("PARTIAL", "PASS") is False
    assert sr.can_transition(sc.PIT_UNVERIFIED, "PASS") is False
    assert sr.can_transition("PASS", "PARTIAL") is True
    assert sr.can_transition("PARTIAL", "PARTIAL") is True
    assert sr.can_transition("PASS", "IN_COVERAGE") is True


def test_all_descriptors_are_json_serializable() -> None:
    for status in (
        list(sr.QUALITY_STATUSES)
        + list(sr.CLASSIFICATION_ONLY)
        + list(sr.ELIGIBILITY_RESULTS)
        + list(sr.JOB_STATUSES)
    ):
        payload = sr.describe(status).as_dict()
        json.dumps(payload, ensure_ascii=False)
        assert payload["value"] == status


def test_job_status_mapping_is_consistent() -> None:
    assert st.completion_status("SUCCESS")["exit_code"] == 0
    assert st.completion_status("PARTIAL")["exit_code"] != 0
    assert st.completion_status("FAILED")["exit_code"] == 6
    assert sr.describe("SUCCESS").exit_code == 0
    assert sr.describe("FAILED").exit_code == 6


def test_artifact_quality_status_must_come_from_quality_layer() -> None:
    manifest = am.build_manifest(
        artifact_id="art-1",
        artifact_type="backtest",
        research_mode="NON_PIT_EXPLORATORY",
        formal_report_allowed=False,
        quality_status="PASS",
    )
    assert manifest.quality_status in sr.QUALITY_STATUSES
    assert "AUTHORIZATION_REQUIRED" not in sr.QUALITY_STATUSES
    assert sr.layer_of("AUTHORIZATION_REQUIRED") is sr.Layer.DECISION


def test_old_statuses_still_readable() -> None:
    info = sc.describe_status("PASS")
    assert info["known"] is True
    legacy = sc.describe_status("AUTHORIZATION_REQUIRED")
    assert legacy["known"] is False
    assert sc.category_for("AUTHORIZATION_REQUIRED") == sc.CATEGORY_AUTHORIZATION
    assert sc.exit_code_for("AUTHORIZATION_REQUIRED") == 5


def test_eligibility_mapping() -> None:
    assert sr.describe("ELIGIBLE").formal_report_allowed is True
    assert sr.describe("ELIGIBLE").exit_code == 0
    assert sr.describe("NOT_ELIGIBLE").exit_code == 4
    assert sr.describe("NOT_ELIGIBLE").formal_report_allowed is False
