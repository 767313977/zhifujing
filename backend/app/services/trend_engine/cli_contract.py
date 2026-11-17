"""M6.7.5 B9：CLI 退出码契约（typed result，不强制退出宿主进程）。

契约（任务书 §14.2）：

| code | 含义 |
| --- | --- |
| 0 | 成功 |
| 2 | 参数错误 |
| 3 | 数据缺口 / 覆盖不足 / 可重试暂时故障 |
| 4 | 准入拒绝（PIT / universe / 研究资格） |
| 5 | 授权不足 |
| 6 | 数据完整性 / 内部质量错误 |

未登记状态、未捕获异常都不得返回 0。
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass, field
from enum import IntEnum

from app.services.trend_engine import status_codes as sc


class ExitCode(IntEnum):
    OK = 0
    PARAMETER_ERROR = 2
    DATA_GAP = 3
    NOT_ELIGIBLE = 4
    AUTHORIZATION_REQUIRED = 5
    DATA_INTEGRITY = 6


class ParameterError(ValueError):
    """命令行参数/输入非法。"""


class AuthorizationRequired(RuntimeError):
    """权限、预算或许可不足。"""


class DataQualityFailure(RuntimeError):
    """数据完整性失败（不可重试）。"""


@dataclass
class CliResult:
    status: str
    exit_code: int
    category: str
    payload: dict = field(default_factory=dict)
    message: str = ""

    def as_dict(self) -> dict:
        return {
            "status": self.status,
            "exit_code": self.exit_code,
            "category": self.category,
            "message": self.message,
            "payload": self.payload,
        }


def category_for_status(status: str) -> str:
    return sc.category_for(status)


def exit_code_for_status(status: str) -> int:
    return int(sc.exit_code_for(status))


def result_from_status(status: str, *, payload: dict | None = None, message: str = "") -> CliResult:
    return CliResult(
        status=status,
        exit_code=exit_code_for_status(status),
        category=category_for_status(status),
        payload=dict(payload or {}),
        message=message,
    )


def classify_exception(exc: BaseException) -> tuple[str, int]:
    """异常 → (category, exit_code)。只认类型，不做字符串匹配。"""
    from app.services.trend_engine.artifact_manifest import ManifestError
    from app.services.trend_engine.pit_guard import NotBacktestEligible

    if isinstance(exc, ManifestError):
        return sc.CATEGORY_INTEGRITY, ExitCode.DATA_INTEGRITY.value
    if isinstance(exc, (ParameterError, ValueError)):
        return sc.CATEGORY_PARAMETER, ExitCode.PARAMETER_ERROR.value
    if isinstance(exc, NotBacktestEligible):
        return sc.CATEGORY_NOT_ELIGIBLE, ExitCode.NOT_ELIGIBLE.value
    if isinstance(exc, (AuthorizationRequired, PermissionError)):
        return sc.CATEGORY_AUTHORIZATION, ExitCode.AUTHORIZATION_REQUIRED.value
    if isinstance(exc, DataQualityFailure):
        return sc.CATEGORY_INTEGRITY, ExitCode.DATA_INTEGRITY.value
    if isinstance(exc, (FileNotFoundError, KeyError)):
        return sc.CATEGORY_DATA_GAP, ExitCode.DATA_GAP.value
    return sc.CATEGORY_INTEGRITY, ExitCode.DATA_INTEGRITY.value


def result_from_exception(exc: BaseException, *, context: str = "") -> CliResult:
    category, code = classify_exception(exc)
    return CliResult(
        status=category,
        exit_code=code,
        category=category,
        message=f"{type(exc).__name__}: {exc}" if context else str(exc),
        payload={"context": context} if context else {},
    )


def result_from_legacy_exit(code: int, *, context: str = "") -> CliResult:
    """把只返回 0/1 的旧 CLI 结果映射成 typed result。

    `1` 在这些脚本里表示「审计不通过 / 数据不一致」，按数据完整性（退出码 6）
    处理，而不是压成 0。未登记的旧码同样按完整性失败，不猜测成成功。
    """
    if int(code) == 0:
        return result_from_status("PASS", payload={"context": context})
    return CliResult(
        status=sc.DATA_QUALITY_INVALID,
        exit_code=ExitCode.DATA_INTEGRITY.value,
        category=sc.CATEGORY_INTEGRITY,
        payload={"legacy_exit_code": int(code), "context": context},
        message="旧 CLI 返回非零：按数据完整性失败处理",
    )


def run_cli_noargs(main_func, *, context: str = "") -> int:
    """适配无参 `main() -> int|None` 的只读 CLI（allowlist 专用）。"""
    return run_cli(lambda _argv: result_from_legacy_exit(main_func(), context=context))


def emit(result: CliResult, *, stdout=None, stderr=None) -> int:
    """成功写 stdout，失败写结构化错误到 stderr；返回退出码。"""
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    if result.exit_code == 0:
        stdout.write(json.dumps(result.as_dict(), ensure_ascii=False) + "\n")
    else:
        stderr.write(json.dumps(result.as_dict(), ensure_ascii=False) + "\n")
    return int(result.exit_code)


def run_cli(main_func, argv: list[str] | None = None) -> int:
    """执行 CLI 主体并返回 typed 退出码；不调用 sys.exit，便于测试/宿主调用。"""
    try:
        result = main_func(argv)
    except SystemExit as exc:  # argparse 的 --help / 参数错误
        code = exc.code if isinstance(exc.code, int) else ExitCode.PARAMETER_ERROR.value
        return int(code)
    except BaseException as exc:  # noqa: BLE001 - 统一转结构化错误，不吞掉成功语义
        return emit(result_from_exception(exc))
    if isinstance(result, CliResult):
        return emit(result)
    if isinstance(result, int):
        return int(result)
    return emit(result_from_status("PASS", payload={"result": result}))
