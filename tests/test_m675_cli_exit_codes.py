"""M6.7.5 B9：CLI 退出码契约与兼容性。"""

from __future__ import annotations

import csv
import subprocess
import sys
from io import StringIO
from pathlib import Path

from app.services.trend_engine import cli_contract as cc
from app.services.trend_engine import status_codes as sc
from app.services.trend_engine.pit_guard import NotBacktestEligible

ROOT = Path(__file__).resolve().parents[1]
INVENTORY = ROOT / "reports/trend_engine/m675/09-cli-inventory.csv"


def test_contract_mapping() -> None:
    assert cc.ExitCode.OK == 0
    assert cc.ExitCode.PARAMETER_ERROR == 2
    assert cc.ExitCode.DATA_GAP == 3
    assert cc.ExitCode.NOT_ELIGIBLE == 4
    assert cc.ExitCode.AUTHORIZATION_REQUIRED == 5
    assert cc.ExitCode.DATA_INTEGRITY == 6


def test_status_mapping() -> None:
    assert cc.exit_code_for_status("PASS") == 0
    assert cc.exit_code_for_status("PARAMETER_ERROR") == 2
    assert cc.exit_code_for_status(sc.OUTSIDE_COVERAGE) == 3
    assert cc.exit_code_for_status(sc.PIT_UNVERIFIED) == 4
    assert cc.exit_code_for_status("AUTHORIZATION_REQUIRED") == 5
    assert cc.exit_code_for_status(sc.DATA_QUALITY_INVALID) == 6
    # 未登记状态绝不 0
    assert cc.exit_code_for_status("SOMETHING_NEW") != 0


def test_exception_classification_is_type_based() -> None:
    assert cc.classify_exception(ValueError("x"))[1] == 2
    assert cc.classify_exception(NotBacktestEligible("x"))[1] == 4
    assert cc.classify_exception(PermissionError("x"))[1] == 5
    assert cc.classify_exception(cc.AuthorizationRequired("x"))[1] == 5
    assert cc.classify_exception(cc.DataQualityFailure("x"))[1] == 6
    assert cc.classify_exception(FileNotFoundError("x"))[1] == 3
    assert cc.classify_exception(RuntimeError("x"))[1] == 6


def test_run_cli_success_and_failure_streams() -> None:
    out, err = StringIO(), StringIO()
    code = cc.run_cli(lambda argv: cc.result_from_status("PASS", payload={"ok": True}))
    assert code == 0

    code = cc.emit(cc.result_from_status(sc.PIT_UNVERIFIED), stdout=out, stderr=err)
    assert code == 4
    assert err.getvalue()
    assert "PIT_UNVERIFIED" in err.getvalue()


def test_run_cli_preserves_int_and_systemexit() -> None:
    assert cc.run_cli(lambda argv: 3) == 3
    assert cc.run_cli(lambda argv: (_ for _ in ()).throw(SystemExit(2))) == 2
    assert cc.run_cli(lambda argv: (_ for _ in ()).throw(NotBacktestEligible("x"))) == 4


def test_run_cli_does_not_exit_host_process() -> None:
    # 能执行到这里就说明没有调用 sys.exit
    assert cc.run_cli(lambda argv: cc.result_from_status(sc.DATA_QUALITY_INVALID)) == 6


def test_windows_subprocess_propagates_exit_code() -> None:
    completed = subprocess.run(
        [sys.executable, "-c", "import sys; sys.exit(5)"],
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 5


def test_formal_clis_have_opt_in_contract_hook() -> None:
    for name in ("backtest_patterns.py", "backtest_trend_engine.py"):
        source = (ROOT / "scripts" / name).read_text(encoding="utf-8")
        assert 'os.environ.get("M675_EXIT_CODES") == "1"' in source
        assert "run_cli(main)" in source


def test_cli_inventory_is_complete() -> None:
    rows = list(csv.DictReader(INVENTORY.open(encoding="utf-8")))
    assert len(rows) == 125
    assert sum(1 for row in rows if row["argparse"] == "yes") >= 90
    assert sum(1 for row in rows if row["has_main"] == "yes") >= 110
    guarded = {row["file"] for row in rows if row["research_guard"] == "yes"}
    assert "scripts/backtest_patterns.py" in guarded
    assert "scripts/backtest_trend_engine.py" in guarded
    contract = {row["file"] for row in rows if row["exit_contract"] == "yes"}
    assert "scripts/backtest_patterns.py" in contract
    assert "scripts/backtest_trend_engine.py" in contract
