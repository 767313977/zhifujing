"""M6.7.6 B8：CLI typed result / exit adapter（纯单元）。"""

from __future__ import annotations

import io
import json

import pytest

from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine.artifact_manifest import ManifestError
from app.services.trend_engine.pit_guard import NotBacktestEligible


def test_exit_code_table_matches_contract() -> None:
    assert int(cc.ExitCode.OK) == 0
    assert int(cc.ExitCode.PARAMETER_ERROR) == 2
    assert int(cc.ExitCode.DATA_GAP) == 3
    assert int(cc.ExitCode.NOT_ELIGIBLE) == 4
    assert int(cc.ExitCode.AUTHORIZATION_REQUIRED) == 5
    assert int(cc.ExitCode.DATA_INTEGRITY) == 6


def test_result_from_status_uses_registry() -> None:
    assert cc.result_from_status("PASS").exit_code == 0
    assert cc.result_from_status("PIT_UNVERIFIED").exit_code == 4
    assert cc.result_from_status("DATA_QUALITY_INVALID").exit_code == 6
    assert cc.result_from_status("OUTSIDE_COVERAGE").exit_code == 3
    # 未登记状态不得拿到 0
    unknown = cc.result_from_status("NOT_A_STATUS")
    assert unknown.exit_code == 3
    assert unknown.status == "NOT_A_STATUS"


def test_run_cli_emits_typed_success() -> None:
    def main(_argv):
        return cc.result_from_status("PASS", payload={"rows": 3})

    out, err = io.StringIO(), io.StringIO()
    code = cc.emit(main(None), stdout=out, stderr=err)
    assert code == 0
    payload = json.loads(out.getvalue())
    assert payload["status"] == "PASS"
    assert payload["payload"] == {"rows": 3}
    assert err.getvalue() == ""


@pytest.mark.parametrize(
    "exc,expected",
    [
        (cc.ParameterError("bad args"), 2),
        (cc.AuthorizationRequired("no budget"), 5),
        (cc.DataQualityFailure("bad data"), 6),
        (ManifestError("manifest broken"), 6),
        (NotBacktestEligible("not eligible"), 4),
        (FileNotFoundError("missing"), 3),
        (KeyError("missing"), 3),
        (RuntimeError("boom"), 6),
    ],
)
def test_classify_exception_by_type(exc: BaseException, expected: int) -> None:
    category, code = cc.classify_exception(exc)
    assert code == expected
    assert category in sc.STATUS_CATEGORIES.values() or category in (
        sc.CATEGORY_OK,
        sc.CATEGORY_RETRYABLE_TRANSIENT,
        sc.CATEGORY_DATA_GAP,
        sc.CATEGORY_AUTHORIZATION,
        sc.CATEGORY_PARAMETER,
        sc.CATEGORY_INTEGRITY,
        sc.CATEGORY_NOT_ELIGIBLE,
    )


def test_run_cli_never_returns_zero_for_unhandled_exception() -> None:
    def main(_argv):
        raise RuntimeError("unexpected")

    out, err = io.StringIO(), io.StringIO()
    import contextlib

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cc.run_cli(main)
    assert code == 6
    payload = json.loads(err.getvalue())
    assert payload["exit_code"] == 6
    assert "unexpected" in payload["message"]


def test_run_cli_system_exit_from_argparse() -> None:
    def help_main(_argv):
        raise SystemExit(0)

    def bad_main(_argv):
        raise SystemExit(2)

    assert cc.run_cli(help_main) == 0
    assert cc.run_cli(bad_main) == 2


def test_run_cli_system_exit_with_message_maps_to_parameter_error() -> None:
    def main(_argv):
        raise SystemExit("库不存在：x.db")

    out, err = io.StringIO(), io.StringIO()
    import contextlib

    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = cc.run_cli(main)
    assert code == 2


def test_run_cli_int_and_none_returns() -> None:
    assert cc.run_cli(lambda _argv: 0) == 0
    assert cc.run_cli(lambda _argv: 3) == 3
    import contextlib

    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        assert cc.run_cli(lambda _argv: None) == 0
    assert json.loads(out.getvalue())["status"] == "PASS"


def test_legacy_exit_mapping() -> None:
    ok = cc.result_from_legacy_exit(0, context="audit")
    assert ok.exit_code == 0
    assert ok.payload == {"context": "audit"}
    failed = cc.result_from_legacy_exit(1, context="audit")
    assert failed.exit_code == 6
    assert failed.category == sc.CATEGORY_INTEGRITY
    assert failed.status == sc.DATA_QUALITY_INVALID
    assert failed.payload["legacy_exit_code"] == 1


def test_run_cli_noargs_wraps_main() -> None:
    out = io.StringIO()
    import contextlib

    with contextlib.redirect_stdout(out):
        code = cc.run_cli_noargs(lambda: 0, context="x")
    assert code == 0
    assert json.loads(out.getvalue())["payload"] == {"context": "x"}


def test_emit_separates_stdout_stderr() -> None:
    out, err = io.StringIO(), io.StringIO()
    code = cc.emit(cc.result_from_exception(ValueError("bad")), stdout=out, stderr=err)
    assert code == 2
    assert out.getvalue() == ""
    assert json.loads(err.getvalue())["category"] == sc.CATEGORY_PARAMETER


def test_unknown_status_never_maps_to_zero() -> None:
    assert sc.exit_code_for("TOTALLY_UNKNOWN") != 0
    assert sc.exit_code_for("UNKNOWN") != 0
    assert sc.exit_code_for("PARTIAL") != 0
