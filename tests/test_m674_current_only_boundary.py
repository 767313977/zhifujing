"""M6.7.4 B4：API / Scheduler 的 current-only 与历史展示边界。

结论先行：M6.7.3 把 API 统称为 `N/A_CURRENT_ONLY` 并不准确。现场 AST 枚举显示
**31 个 API 端点接受历史日期参数**（`alias="date"` 或 `as_of`），它们读取的是
「当前研究库里的历史行」，没有 PIT / 历史 universe 守卫，也没有任何正式研究产物。
因此本轮把它们重新分类为 `DISPLAY_HISTORICAL`：只展示、不产出研究结论、
不进入正式报告；真正的研究入口必须走 `research_backtest` 服务级准入。
"""

from __future__ import annotations

import ast
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
API_DIR = ROOT / "backend/app/api"
MATRIX = ROOT / "reports/trend_engine/m674/04-current-only-entrypoint-matrix.csv"

RESEARCH_MODULES = (
    "research_backtest",
    "trend_engine.pit_guard",
    "trend_engine.artifact_manifest",
    "trend_engine.adjustment_evidence",
)

#: 允许出现 `as_of` 的展示端点（只向过去解析，不做历史研究）。
AS_OF_DISPLAY_ALLOWLIST = {
    ("sector.py", "theme_search"),
    ("stock.py", "stock_research_context_view"),
}


def _routes(path: Path) -> list[tuple[str, ast.FunctionDef, list[str]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef):
            continue
        decorated = any(
            isinstance(item, ast.Call)
            and isinstance(item.func, ast.Attribute)
            and isinstance(item.func.value, ast.Name)
            and item.func.value.id == "router"
            for item in node.decorator_list
        )
        if not decorated:
            continue
        route = ""
        for item in node.decorator_list:
            if isinstance(item, ast.Call) and item.args and isinstance(item.args[0], ast.Constant):
                route = str(item.args[0].value)
                break
        positional = node.args.args
        pairs = (
            list(zip(positional[len(positional) - len(node.args.defaults):], node.args.defaults))
            if node.args.defaults
            else []
        )
        pairs += list(zip(node.args.kwonlyargs, node.args.kw_defaults))
        historical = []
        for arg, default in pairs:
            source = ast.unparse(default) if default is not None else ""
            if "alias" in source and "date" in source:
                historical.append(arg.arg)
            elif arg.arg in {"as_of", "known_at", "research_mode", "universe_revision"}:
                historical.append(arg.arg)
        found.append((route, node, historical))
    return found


def test_api_never_imports_formal_research_stack() -> None:
    for path in sorted(API_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        for module in RESEARCH_MODULES:
            assert module not in source, f"{path.name} 不得在 API 层引入正式研究模块 {module}"


def test_no_research_mode_parameters_in_api() -> None:
    for path in sorted(API_DIR.glob("*.py")):
        for route, node, params in _routes(path):
            for forbidden in ("known_at", "research_mode", "universe_revision"):
                assert forbidden not in params, f"{path.name}:{route} 暴露 {forbidden}"


def test_as_of_only_in_allowlisted_display_endpoints() -> None:
    for path in sorted(API_DIR.glob("*.py")):
        for route, node, params in _routes(path):
            if "as_of" in params:
                assert (path.name, node.name) in AS_OF_DISPLAY_ALLOWLIST, (
                    f"{path.name}:{route} 新增 as_of，需要先做 PIT 边界评审"
                )


def test_every_historical_api_endpoint_is_documented() -> None:
    rows = list(csv.DictReader(MATRIX.open(encoding="utf-8")))
    documented = {(row["file"], row["function"]) for row in rows}
    actual = set()
    for path in sorted(API_DIR.glob("*.py")):
        for route, node, params in _routes(path):
            if params:
                actual.add((path.name, node.name))
    missing = sorted(actual - documented)
    assert not missing, f"未登记的历史展示端点：{missing}"
    assert all(row["classification"] == "DISPLAY_HISTORICAL" for row in rows)
    assert all(row["artifact_output"] == "none" for row in rows)


def test_scheduler_has_no_research_entry() -> None:
    scheduler = (ROOT / "backend/app/jobs/scheduler.py").read_text(encoding="utf-8")
    for module in RESEARCH_MODULES:
        assert module not in scheduler
    assert "run_signals(" not in scheduler
    assert "formal_report_allowed" not in scheduler
    # 补跑/重试依靠调度器自身，不伪造 as_of
    assert "misfire_grace_time" in scheduler or "coalesce" in scheduler


def test_current_scan_jobs_do_not_import_research_backtest() -> None:
    for name in ("scan_patterns.py", "scan_rps.py", "collect_daily.py", "collect_universe.py"):
        source = (ROOT / "backend/app/jobs" / name).read_text(encoding="utf-8")
        assert "research_backtest" not in source, f"{name} 不应调用研究回测库"


def test_api_does_not_write_formal_artifacts() -> None:
    for path in sorted(API_DIR.glob("*.py")):
        source = path.read_text(encoding="utf-8")
        assert "write_artifact(" not in source
        assert "require_formal_manifest" not in source
