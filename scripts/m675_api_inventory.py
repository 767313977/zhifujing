"""M6.7.5 B2：API 路由盘点（只读 AST，不启动服务）。

输出 `reports/trend_engine/m675/02-api-route-inventory.csv`。
不改任何 API 行为。
"""

from __future__ import annotations

import argparse
import ast
import csv
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
API_DIR = ROOT / "backend/app/api"
OUT = ROOT / "reports/trend_engine/m675/02-api-route-inventory.csv"

sys.path.insert(0, str(ROOT / "backend"))
try:  # 只读导入模型，收集真实表名
    from app import models as _models

    MODEL_NAMES = {
        name
        for name in dir(_models)
        if isinstance(getattr(_models, name), type) and hasattr(getattr(_models, name), "__tablename__")
    }
except Exception:  # pragma: no cover - 盘点脚本退化
    MODEL_NAMES = set()

DATE_PARAM_NAMES = {"as_of", "known_at", "trade_date", "plan_date", "day", "date"}


def _source(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _call_names(node: ast.AST) -> list[str]:
    """返回调用名；带接收者的调用返回 `receiver.func`，便于追踪 service。"""
    names: list[str] = []
    for child in ast.walk(node):
        if isinstance(child, ast.Call):
            func = child.func
            if isinstance(func, ast.Name):
                names.append(func.id)
            elif isinstance(func, ast.Attribute):
                if isinstance(func.value, ast.Name):
                    names.append(f"{func.value.id}.{func.attr}")
                names.append(func.attr)
    return sorted(set(names))


def _used_names(node: ast.AST) -> set[str]:
    return {child.id for child in ast.walk(node) if isinstance(child, ast.Name)}


def _imported_services(tree: ast.AST) -> dict[str, str]:
    """别名 → 模块路径，例如 `theme_intersection` → app.services.theme_intersection。"""
    mapping: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                mapping[alias.asname or alias.name] = f"{node.module}.{alias.name}"
    return mapping


def _service_tables(module: str, cache: dict[str, set[str]]) -> set[str]:
    if module in cache:
        return cache[module]
    relative = module.replace("app.", "app/", 1).replace(".", "/") + ".py"
    path = ROOT / "backend" / relative
    tables: set[str] = set()
    if path.exists():
        source = _source(path)
        tree = ast.parse(source)
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        tables = MODEL_NAMES & names
        for match in re.finditer(r"(?:FROM|JOIN)\s+([A-Za-z_][A-Za-z0-9_]*)", source, re.I):
            candidate = match.group(1)
            if candidate.lower() in {
                "select",
                "where",
                "as",
                "on",
                "app",
                "collections",
                "datetime",
                "pydantic",
                "sqlalchemy",
                "typing",
                "exc",
                "dataclasses",
                "fastapi",
                "starlette",
                "functools",
                "pathlib",
                "logging",
                "json",
                "math",
                "re",
                "__future__",
                "bisect",
                "os",
                "sys",
                "time",
                "contextlib",
                "itertools",
            }:
                continue
            tables.add(f"sql:{candidate}")
    cache[module] = tables
    return tables


def _module_functions(tree: ast.AST) -> dict[str, ast.FunctionDef]:
    return {node.name: node for node in tree.body if isinstance(node, ast.FunctionDef)}


def _module_cache_vars(tree: ast.AST) -> set[str]:
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and re.search(r"cache|CACHE", target.id):
                    names.add(target.id)
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            if re.search(r"cache|CACHE", node.target.id):
                names.add(node.target.id)
    return names


def _node_tables(node: ast.AST, imports: dict[str, str], service_cache: dict[str, set[str]]) -> set[str]:
    used = _used_names(node)
    tables = MODEL_NAMES & used
    merged = {**imports, **_imported_services(node)}
    for child in ast.walk(node):
        if not isinstance(child, ast.Call):
            continue
        func = child.func
        if isinstance(func, ast.Attribute) and isinstance(func.value, ast.Name):
            module = merged.get(func.value.id)
            if module:
                tables |= _service_tables(module, service_cache)
        elif isinstance(func, ast.Name):
            module = merged.get(func.id)
            if module:
                tables |= _service_tables(module, service_cache)
    return tables


def _parse_params(node: ast.FunctionDef) -> list[dict]:
    positional = node.args.args
    pairs = (
        list(zip(positional[len(positional) - len(node.args.defaults):], node.args.defaults))
        if node.args.defaults
        else []
    )
    pairs += list(zip(node.args.kwonlyargs, node.args.kw_defaults))
    params = []
    for arg, default in pairs:
        source = ast.unparse(default) if default is not None else ""
        alias = ""
        match = re.search(r"alias=[\"']([^\"']+)[\"']", source)
        if match:
            alias = match.group(1)
        params.append(
            {
                "name": arg.arg,
                "annotation": ast.unparse(arg.annotation) if arg.annotation else "",
                "default": source,
                "alias": alias,
            }
        )
    return params


def collect() -> list[dict]:
    rows: list[dict] = []
    service_cache: dict[str, set[str]] = {}
    for path in sorted(API_DIR.glob("*.py")):
        source = _source(path)
        tree = ast.parse(source)
        imports = _imported_services(tree)
        module_caches = _module_cache_vars(tree)
        module_models = MODEL_NAMES & {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        for node in tree.body:
            if not isinstance(node, ast.FunctionDef):
                continue
            decorated = []
            for item in node.decorator_list:
                if (
                    isinstance(item, ast.Call)
                    and isinstance(item.func, ast.Attribute)
                    and isinstance(item.func.value, ast.Name)
                    and item.func.value.id == "router"
                ):
                    decorated.append(item)
            if not decorated:
                continue
            method = decorated[0].func.attr.upper()
            route = (
                decorated[0].args[0].value
                if decorated[0].args and isinstance(decorated[0].args[0], ast.Constant)
                else ""
            )
            params = _parse_params(node)
            used = _used_names(node)
            historical = [
                param
                for param in params
                if param["name"] in DATE_PARAM_NAMES or param["alias"] in DATE_PARAM_NAMES
            ]
            used_historical = [param for param in historical if param["name"] in used]
            calls = _call_names(node)
            tables = _node_tables(node, imports, service_cache)
            local_functions = _module_functions(tree)
            for call in calls:
                name = call.split(".")[-1]
                if name in local_functions:
                    tables |= _node_tables(local_functions[name], imports, service_cache)
            evidence_level = "DIRECT_OR_ONE_HOP"
            if not tables:
                tables = module_models
                evidence_level = "MODULE_FALLBACK" if tables else "UNKNOWN"
            caches = sorted(
                name
                for name in module_caches
                if name in used or name in ast.unparse(node)
            )
            cache_calls = sorted(name for name in calls if "cache" in name.lower())
            if cache_calls:
                caches = sorted(set(caches) | set(cache_calls))
            if historical and used_historical:
                classification = "HISTORICAL_RAW_DISPLAY"
                reason = "日期参数进入查询；无 known_at/revision/PIT 证据"
            elif historical and not used_historical:
                classification = "CURRENT_SNAPSHOT_ONLY"
                reason = "声明日期参数但函数体未使用（需复核是否静默忽略）"
            else:
                classification = "CURRENT_SNAPSHOT_ONLY"
                reason = "无历史日期参数"
            rows.append(
                {
                    "endpoint_id": f"{path.stem}.{node.name}",
                    "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                    "method": method,
                    "route": route,
                    "function": node.name,
                    "date_params": ",".join(param["name"] for param in historical),
                    "date_param_used": "yes" if used_historical else ("no" if historical else "n/a"),
                    "supports_range": "yes" if any("start" in p["name"] or "end" in p["name"] for p in params) else "no",
                    "supports_as_of": "yes" if any(p["name"] == "as_of" for p in params) else "no",
                    "supports_known_at": "yes" if any(p["name"] == "known_at" for p in params) else "no",
                    "supports_revision": "no",
                    "uses_pit": "no",
            "tables": ",".join(sorted(tables)),
            "evidence_level": evidence_level,
                    "cache_vars": ",".join(caches),
                    "cache_ttl": "",
                    "quality_status": "not_returned",
                    "external_clients": "UNKNOWN",
                    "current_classification": classification,
                    "target_classification": "HISTORICAL_RAW_DISPLAY" if classification.startswith("HISTORICAL") else "CURRENT_SNAPSHOT_ONLY",
                    "compatibility_risk": "LOW" if classification == "CURRENT_SNAPSHOT_ONLY" else "MEDIUM",
                    "reason": reason,
                    "calls": ",".join(calls[:20]),
                }
            )
    return rows


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", default=str(OUT))
    args = parser.parse_args(argv)
    rows = collect()
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0].keys()))
        writer.writeheader()
        writer.writerows(rows)
    historical = sum(1 for row in rows if row["current_classification"].startswith("HISTORICAL"))
    ignored = sum(1 for row in rows if row["date_param_used"] == "no")
    print(f"endpoints={len(rows)} historical={historical} ignored_date={ignored} out={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
