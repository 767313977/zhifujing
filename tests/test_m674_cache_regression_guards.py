"""M6.7.4 B5：42 条缓存最终复审与 N/A 防回归。

M6.7.3 报告文本写「16 N/A + 19 常量」，但其 CSV 实际是 15 N/A + 20 常量，
且 8 个条目的符号名与当前代码不一致（`_starts` / `_map` / `trend_flags` 等）。
本轮以现场复核为准：`05-cache-42-sites-final-audit.csv` 记录真实符号与行号。
"""

from __future__ import annotations

import ast
import csv
import re
from pathlib import Path

import pytest

from app.services.trend_engine.cache_identity import (
    CacheIdentityError,
    build_feature_cache_key,
    synthetic_key_parts,
)

ROOT = Path(__file__).resolve().parents[1]
AUDIT = ROOT / "reports/trend_engine/m674/05-cache-42-sites-final-audit.csv"

#: N/A 条目必须与市场数据/研究栈完全隔离的导入。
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

NA_FUNCTION_HINTS = {
    "C-03": "coverage",
    "C-05": "_starts",
    "C-07": "_map",
    "C-08": "industry",
    "C-10": "track",
    "C-11": "industry",
    "C-20": "news",
    "C-25": "share_codes",
    "C-26": "fund_types",
    "C-27": "usable",
    "C-28": "split",
    "C-29": "data",
    "C-41": "levels",
    "C-42": "hot",
}


def _rows() -> list[dict]:
    rows = list(csv.DictReader(AUDIT.open(encoding="utf-8")))
    assert rows
    return rows


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
            modules.update(f"{node.module}.{alias.name}" for alias in node.names)
    return modules


def test_42_rows_and_actual_counts() -> None:
    rows = _rows()
    assert len(rows) == 42
    buckets = [row["final_disposition"] for row in rows]
    assert buckets.count("WIRED_IDENTITY") == 6
    assert buckets.count("PARTIAL_WIRED") == 1
    assert buckets.count("NOT_APPLICABLE") == 15
    assert buckets.count("CONST_NOT_CACHE") == 20
    assert {row["cache_id"] for row in rows} == {f"C-{index:02d}" for index in range(1, 43)}


def test_every_site_symbol_still_exists() -> None:
    for row in _rows():
        source = (ROOT / row["file"]).read_text(encoding="utf-8")
        assert row["symbol_found"] == "yes", row
        symbol = row["actual_symbol"]
        pattern = re.compile(
            r"^\s*(?:def|class)\s+" + re.escape(symbol) + r"\b|^\s*" + re.escape(symbol) + r"\s*[:=(]",
            re.M,
        )
        assert pattern.search(source), f"{row['cache_id']} 的 {symbol} 已不存在"
        assert row["verified_line"].isdigit()


def test_na_files_do_not_import_research_stack() -> None:
    for row in _rows():
        if row["final_disposition"] != "NOT_APPLICABLE":
            continue
        imports = _imported_modules(ROOT / row["file"])
        for forbidden in FORBIDDEN_IMPORTS:
            assert not any(item == forbidden or item.startswith(forbidden + ".") for item in imports), (
                f"{row['cache_id']} {row['file']} 引入了研究栈 {forbidden}"
            )


def test_na_scopes_do_not_touch_price_volume_or_pit() -> None:
    forbidden_names = {
        "Bars",
        "price_domain",
        "price_metadata",
        "volume_missing",
        "amount_missing",
        "data_revision",
        "known_at",
        "universe_revision",
    }
    for row in _rows():
        if row["final_disposition"] != "NOT_APPLICABLE":
            continue
        path = ROOT / row["file"]
        tree = ast.parse(path.read_text(encoding="utf-8"))
        hint = NA_FUNCTION_HINTS.get(row["cache_id"])
        nodes = [
            node
            for node in ast.walk(tree)
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            and (hint is None or hint in node.name)
        ]
        if hint is None:
            nodes = [tree]
        touched = set()
        for node in nodes:
            for child in ast.walk(node):
                if isinstance(child, ast.Name):
                    touched.add(child.id)
                elif isinstance(child, ast.Attribute):
                    touched.add(child.attr)
        overlap = sorted(touched & forbidden_names)
        assert not overlap, f"{row['cache_id']} {path.name} 出现研究依赖：{overlap}"


def test_trap_cache_key_contains_identity_and_requires_revision() -> None:
    source = (ROOT / "backend/app/api/stock.py").read_text(encoding="utf-8")
    assert 'synthetic_key_parts("trap", "trap-1")' in source
    assert "_TRAP_IDENTITY" in source
    assert 'base = "|".join((code, *_TRAP_IDENTITY))' in source
    assert "resolve_db_identity(session)" in source
    assert "TRAP_TTL_SEC = 600" in source
    # M6.7.5：无 revision 时返回 None（禁用跨请求缓存），不得用旧键冒充
    assert "return None" in source


def test_trap_result_only_used_by_api_display() -> None:
    for path in (ROOT / "backend/app/services").rglob("*.py"):
        if path.name == "trap.py":
            continue
        source = path.read_text(encoding="utf-8")
        assert "trap.base_check" not in source, f"{path} 在研究/服务层使用体检缓存结果"
    assert "trap.base_check" in (ROOT / "backend/app/api/stock.py").read_text(encoding="utf-8")


def test_feature_cache_key_rejects_unknown_price_domain() -> None:
    with pytest.raises(CacheIdentityError):
        build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"x": 1},
            price_domain="UNKNOWN",
            data_revision="r1",
            algorithm_version="v1",
            pit_policy_version="pit-1",
        )


def test_feature_cache_key_requires_all_identity_fields() -> None:
    with pytest.raises(CacheIdentityError):
        build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"x": 1},
            price_domain="SYNTHETIC_RETURN_CHAIN",
            data_revision="",
            algorithm_version="v1",
            pit_policy_version="pit-1",
        )
    with pytest.raises(CacheIdentityError):
        build_feature_cache_key(
            db_sha256="A" * 64,
            code_sha="a" * 40,
            params={"x": 1},
            price_domain="SYNTHETIC_RETURN_CHAIN",
            data_revision="r1",
            algorithm_version="v1",
            pit_policy_version="pit-1",
            not_registered="x",
        )


def _key(**overrides) -> str:
    base = {
        "db_sha256": "A" * 64,
        "code_sha": "a" * 40,
        "params": {"x": 1},
        "price_domain": "SYNTHETIC_RETURN_CHAIN",
        "data_revision": "r1",
        "algorithm_version": "v1",
        "pit_policy_version": "pit-1",
    }
    base.update(overrides)
    return build_feature_cache_key(**base)


def test_feature_cache_key_changes_with_every_identity_dimension() -> None:
    baseline = _key()
    assert _key(data_revision="r2") != baseline
    assert _key(price_domain="RAW") != baseline
    assert _key(algorithm_version="v2") != baseline
    assert _key(pit_policy_version="pit-2") != baseline
    assert _key(params={"x": 2}) != baseline
    assert _key(db_sha256="B" * 64) != baseline
    assert _key(code_sha="b" * 40) != baseline


def test_synthetic_key_parts_is_explicit_and_stable() -> None:
    parts = synthetic_key_parts("trap", "trap-1")
    assert parts == ("trap", "SYNTHETIC_RETURN_CHAIN", "trap-1", "pit-1")
    with pytest.raises(CacheIdentityError):
        synthetic_key_parts("", "v1")
