"""M6.7.7 B10：状态/CLI 分类 unknown 闭环。"""

from __future__ import annotations

import csv
from pathlib import Path

import pytest

from app.services.trend_engine import cli_classification as cli
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine import status_registry as sr

ROOT = Path(__file__).resolve().parents[1]
M676_CLI_INVENTORY = ROOT / "reports/trend_engine/m676/08-cli-full-inventory.csv"


def test_three_cli_unknowns_are_explicitly_classified() -> None:
    rows = list(csv.DictReader(M676_CLI_INVENTORY.open(encoding="utf-8")))
    unknown = [row["basename"] for row in rows if row["classification"] == "unknown"]
    assert sorted(unknown) == ["ifind_skill.py", "prod_readonly_audit.py", "rescan_patterns.py"]
    assert cli.remaining_unknown(unknown) == []
    assert cli.classify_script("prod_readonly_audit.py") == "diagnostics_audit"
    assert cli.classify_script("rescan_patterns.py") == "data_ingestion"
    assert cli.classify_script("ifind_skill.py") == "data_ingestion"


def test_every_cli_inventory_row_has_non_unknown_classification() -> None:
    rows = list(csv.DictReader(M676_CLI_INVENTORY.open(encoding="utf-8")))
    resolved = [
        row["basename"]
        for row in rows
        if row["classification"] == "unknown" and row["basename"] in cli.EXPLICIT_OVERRIDES
    ]
    assert len(resolved) == 3
    assert len(rows) == 125


def test_status_registry_has_no_unknown_descriptor() -> None:
    verdict = sr.validate_registry()
    assert verdict["valid"] is True
    for value in (
        list(sr.QUALITY_STATUSES)
        + list(sr.CLASSIFICATION_ONLY)
        + list(sr.ELIGIBILITY_RESULTS)
        + list(sr.JOB_STATUSES)
    ):
        assert sr.layer_of(value) is not sr.Layer.UNKNOWN


def test_unknown_status_still_fails_closed() -> None:
    with pytest.raises(sr.UnknownStatus):
        sr.describe("NOT_A_STATUS")
    assert sr.is_pass("UNKNOWN") is False
    assert sc.exit_code_for("NOT_A_STATUS") != 0


def test_alias_map_is_explicit_not_similarity_based() -> None:
    assert sc.category_for(sc.CATEGORY_AUTHORIZATION) == sc.CATEGORY_AUTHORIZATION
    assert sc.exit_code_for(sc.CATEGORY_AUTHORIZATION) == 5
    assert sc.category_for("AUTHORIZATION") == sc.CATEGORY_DATA_GAP
    assert "AUTHORIZATION" not in sr.CLASSIFICATION_ONLY


def test_deprecated_policy_has_no_silent_aliases() -> None:
    # 当前没有 deprecated 状态；任何新增别名必须显式进入 CLASSIFICATION_ONLY
    assert sr.CLASSIFICATION_ONLY == {sc.CATEGORY_AUTHORIZATION, sc.CATEGORY_PARAMETER}
    assert len(sr.QUALITY_STATUSES) == 15
    assert len(sc.STATUS_CATEGORIES) == 17


def test_schema_version_is_single_and_compatible() -> None:
    assert sr.TAXONOMY_VERSION == "m676-status-1"
    assert sr.validate_registry()["taxonomy_version"] == "m676-status-1"
