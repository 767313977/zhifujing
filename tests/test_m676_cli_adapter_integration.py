"""M6.7.6 B8：CLI opt-in adapter 子进程集成（PowerShell / CMD）。"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
PYTHON = sys.executable
ALLOWLIST = (
    "scripts/check_api_contract.py",
    "scripts/check_dist.py",
    "scripts/verify_release_package.py",
    "scripts/prod_readonly_audit.py",
)
FLAG = "M676_CLI_TYPED_RESULT"


def _env(tmp_path: Path, typed: bool) -> dict:
    env = dict(os.environ)
    env["DB_PATH"] = str(tmp_path / "cli-test.db")
    env["SCHEDULER_ENABLED"] = "false"
    env.pop(FLAG, None)
    if typed:
        env[FLAG] = "1"
    return env


def _run(args: list[str], env: dict) -> subprocess.CompletedProcess:
    return subprocess.run(
        [PYTHON, *args],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )


def test_allowlist_scripts_have_optin_guard_only() -> None:
    for relative in ALLOWLIST:
        text = (ROOT / relative).read_text(encoding="utf-8")
        assert FLAG in text, relative
        assert "run_cli_noargs" in text, relative


def test_prod_readonly_audit_help_exit_zero_both_modes(tmp_path: Path) -> None:
    legacy = _run(["scripts/prod_readonly_audit.py", "--help"], _env(tmp_path, False))
    typed = _run(["scripts/prod_readonly_audit.py", "--help"], _env(tmp_path, True))
    assert legacy.returncode == 0
    assert typed.returncode == 0
    assert "usage:" in legacy.stdout.lower() or "usage:" in legacy.stderr.lower()


def test_missing_required_args_exit_two_both_modes(tmp_path: Path) -> None:
    legacy = _run(["scripts/prod_readonly_audit.py"], _env(tmp_path, False))
    typed = _run(["scripts/prod_readonly_audit.py"], _env(tmp_path, True))
    assert legacy.returncode == 2
    assert typed.returncode == 2


def test_check_api_contract_typed_mapping_is_consistent(tmp_path: Path) -> None:
    legacy = _run(["scripts/check_api_contract.py"], _env(tmp_path, False))
    typed = _run(["scripts/check_api_contract.py"], _env(tmp_path, True))
    assert legacy.returncode in (0, 1)
    if legacy.returncode == 0:
        assert typed.returncode == 0
    else:
        assert typed.returncode == 6
        assert '"category": "DATA_INTEGRITY_FAILURE"' in typed.stderr
        assert '"legacy_exit_code": 1' in typed.stderr


def test_powershell_propagates_exit_code(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("PowerShell 仅在 Windows 验证")
    env = _env(tmp_path, True)
    env[FLAG] = "1"
    command = (
        f"$env:{FLAG}='1'; & '{PYTHON}' 'scripts/check_api_contract.py'; exit $LASTEXITCODE"
    )
    result = subprocess.run(
        ["powershell", "-NoProfile", "-Command", command],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    direct = _run(["scripts/check_api_contract.py"], env)
    assert result.returncode == direct.returncode
    assert result.returncode in (0, 6)


def test_cmd_propagates_exit_code(tmp_path: Path) -> None:
    if os.name != "nt":
        pytest.skip("CMD 仅在 Windows 验证")
    env = _env(tmp_path, True)
    env[FLAG] = "1"
    batch = tmp_path / "run_cli.bat"
    batch.write_text(
        "@echo off\r\n"
        f'set "{FLAG}=1"\r\n'
        f'"{PYTHON}" "scripts\\check_api_contract.py"\r\n'
        "exit /b %ERRORLEVEL%\r\n",
        encoding="utf-8",
    )
    result = subprocess.run(
        ["cmd", "/c", str(batch)],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=300,
    )
    direct = _run(["scripts/check_api_contract.py"], env)
    assert result.returncode == direct.returncode
    assert result.returncode in (0, 6)


def test_legacy_mode_unchanged_without_flag(tmp_path: Path) -> None:
    env = _env(tmp_path, False)
    result = _run(["scripts/check_api_contract.py"], env)
    assert result.returncode in (0, 1)
    # legacy 模式不输出 typed JSON
    assert '"exit_code"' not in result.stdout
    assert '"exit_code"' not in result.stderr


def test_python_internal_call_returns_int_not_system_exit() -> None:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    from app.services.trend_engine import cli_contract as cc
    from scripts import check_api_contract

    code = cc.run_cli_noargs(check_api_contract.main, context="check_api_contract")
    assert isinstance(code, int)
    assert code in (0, 6)
