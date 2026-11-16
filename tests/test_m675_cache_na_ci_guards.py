"""M6.7.5 B8：15 个 N/A 缓存约束的 CI 与漂移强化。"""

from __future__ import annotations

import ast
import csv
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reports/trend_engine/m674/05-cache-42-sites-final-audit.csv"
CI = ROOT / ".github/workflows/ci.yml"

FORBIDDEN_IMPORTS = (
    "research_backtest",
    "trend_engine.pit_guard",
    "trend_engine.data_revision",
    "trend_engine.universe",
    "trend_engine.pricing",
    "trend_engine.price_series",
    "trend_engine.artifact_manifest",
    "trend_engine.adjustment_evidence",
)
FORBIDDEN_NAMES = {
    "Bars",
    "price_domain",
    "price_metadata",
    "volume_missing",
    "amount_missing",
    "data_revision",
    "known_at",
    "universe_revision",
}
NA_FUNCTION_HINTS = {
    "C-03": "coverage",
    "C-05": "start_days",
    "C-07": "anomaly_map",
    "C-08": "_industry",
    "C-10": "_cached",
    "C-11": "industry_breadth",
    "C-20": "news",
    "C-25": "_share_codes",
    "C-26": "_fund_types",
    "C-27": "_usable_days_cached",
    "C-28": "split_codes",
    "C-29": "_data",
    "C-41": "levels",
    "C-42": "hot",
}


def _rows() -> list[dict]:
    rows = [row for row in csv.DictReader(AUDIT.open(encoding="utf-8")) if row["final_disposition"] == "NOT_APPLICABLE"]
    assert len(rows) == 15
    return rows


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def _scope_names(source: str, hint: str | None, *, strict: bool = False) -> set[str]:
    tree = ast.parse(source)
    nodes = [
        node
        for node in ast.walk(tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and (hint is None or hint in node.name)
    ]
    if not nodes:
        if strict:
            raise AssertionError(f"未找到作用域：{hint}")
        nodes = [tree]
    names: set[str] = set()
    for node in nodes:
        for child in ast.walk(node):
            if isinstance(child, ast.Name):
                names.add(child.id)
            elif isinstance(child, ast.Attribute):
                names.add(child.attr)
    return names


def test_all_15_na_files_and_symbols_exist() -> None:
    for row in _rows():
        path = ROOT / row["file"]
        assert path.exists(), row["file"]
        source = path.read_text(encoding="utf-8")
        symbol = row["actual_symbol"]
        pattern = re.compile(
            r"^\s*(?:def|class)\s+" + re.escape(symbol) + r"\b|^\s*" + re.escape(symbol) + r"\s*[:=]",
            re.M,
        )
        assert pattern.search(source), f"{row['cache_id']} 符号漂移：{symbol}"


def test_na_files_do_not_import_research_stack() -> None:
    for row in _rows():
        modules = _imports(ROOT / row["file"])
        for forbidden in FORBIDDEN_IMPORTS:
            assert not any(item == forbidden or item.startswith(forbidden + ".") for item in modules), (
                f"{row['cache_id']} 引入 {forbidden}"
            )


def test_na_scopes_do_not_touch_market_data() -> None:
    for row in _rows():
        source = (ROOT / row["file"]).read_text(encoding="utf-8")
        hint = NA_FUNCTION_HINTS.get(row["cache_id"])
        overlap = _scope_names(source, hint, strict=hint is not None) & FORBIDDEN_NAMES
        assert not overlap, f"{row['cache_id']} 出现研究依赖：{sorted(overlap)}"


def test_negative_injection_is_detected() -> None:
    """证明约束不是空跑：注入行情依赖后同一检测逻辑必须失败。"""
    injected = """
from app.services.patterns import Bars


def cached_view():
    bars = Bars(dates=[], open=[], high=[], low=[], close=[], volume=[], amount=[], pct_chg=[])
    return bars.price_domain
"""
    names = _scope_names(injected, "cached_view")
    assert {"Bars", "bars", "price_domain"} & names
    assert "app.services.patterns.Bars" in _imports_from_source(injected)


def _imports_from_source(source: str) -> set[str]:
    tree = ast.parse(source)
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def test_wrapper_functions_are_checked() -> None:
    """包装函数若在 N/A 文件内引入 forbidden 名称，也应被 scope 检查捕获。"""
    row = next(row for row in _rows() if row["cache_id"] == "C-11")
    source = (ROOT / row["file"]).read_text(encoding="utf-8")
    tree = ast.parse(source)
    functions = {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}
    for name, node in functions.items():
        calls = {child.func.id for child in ast.walk(node) if isinstance(child, ast.Call) and isinstance(child.func, ast.Name)}
        for callee in calls:
            if callee in functions:
                wrapped = _scope_names(ast.get_source_segment(source, functions[callee]) or "", None)
                assert not (wrapped & FORBIDDEN_NAMES), f"{name} → {callee} 引入研究依赖"


def test_no_dynamic_getattr_in_na_scopes() -> None:
    for row in _rows():
        source = (ROOT / row["file"]).read_text(encoding="utf-8")
        hint = NA_FUNCTION_HINTS.get(row["cache_id"])
        names = _scope_names(source, hint, strict=hint is not None)
        assert "getattr" not in names, f"{row['cache_id']} 作用域出现 getattr，需人工复核"


def test_ci_runs_full_pytest() -> None:
    assert CI.exists()
    text = CI.read_text(encoding="utf-8")
    assert "python -m pytest -q tests" in text
    assert "ruff check backend scripts tests" in text
