"""M6.7.2 B3：8 个价格域调用点最终迁移检查。

用 AST 而不是字符串匹配：只允许 `patterns.py` 定义旧名，生产模块不得再导入/调用。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend/app"

EXPECTED_CALLERS = {
    "api/stock.py",
    "jobs/intraday_b1.py",
    "jobs/scan_patterns.py",
    "services/pools.py",
    "services/research_screen.py",
    "services/stock_phase.py",
    "services/trend.py",
}
SCRIPT = ROOT / "scripts/backtest_patterns.py"


def _tree(path: Path) -> ast.AST:
    return ast.parse(path.read_text(encoding="utf-8"))


def _imports_old_name(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if alias.name == "build_bars":
                    return True
    return False


def _calls_old_name(tree: ast.AST) -> bool:
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "build_bars":
            return True
    return False


def test_production_modules_import_new_name() -> None:
    for relative in sorted(EXPECTED_CALLERS):
        tree = _tree(BACKEND / relative)
        assert not _imports_old_name(tree), f"{relative} 仍导入旧名 build_bars"
        source = (BACKEND / relative).read_text(encoding="utf-8")
        assert "build_return_chain_bars" in source, f"{relative} 未使用新函数名"


def test_production_modules_do_not_call_old_name() -> None:
    for relative in sorted(EXPECTED_CALLERS):
        tree = _tree(BACKEND / relative)
        assert not _calls_old_name(tree), f"{relative} 仍调用 build_bars()"


def test_patterns_keeps_deprecated_wrapper_only() -> None:
    tree = _tree(BACKEND / "services/patterns.py")
    definitions = [
        node.name
        for node in ast.walk(tree)
        if isinstance(node, ast.FunctionDef) and node.name in {"build_bars", "build_return_chain_bars"}
    ]
    assert sorted(definitions) == ["build_bars", "build_return_chain_bars"]


def test_backtest_script_uses_new_name() -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    assert "build_return_chain_bars(records" in source
    assert "build_return_chain_bars," in source
    # 仅保留模块级别名供旧测试引用，不得再直接调用旧名
    assert "= build_bars(" not in source
