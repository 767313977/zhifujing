"""M6.7.7 B6：静态 AST 与运行时路由对账（只读）。

输出：reports/trend_engine/m677/06-api-route-static-runtime-reconciliation.csv
"""

from __future__ import annotations

import ast
import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.api import shadow_gateway as sg  # noqa: E402
from app.main import app  # noqa: E402
from app.services.trend_engine import api_route_registry  # noqa: E402

REPORT = ROOT / "reports/trend_engine/m677/06-api-route-static-runtime-reconciliation.csv"
API_DIR = ROOT / "backend/app/api"
MAIN = ROOT / "backend/app/main.py"
HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE", "HEAD", "OPTIONS", "TRACE"}


def _flatten(routes):
    for route in routes:
        included = getattr(route, "original_router", None)
        if included is not None:
            yield from _flatten(included.routes)
        elif getattr(route, "path", ""):
            yield route


def runtime_routes() -> dict[str, dict]:
    table: dict[str, dict] = {}
    for route in _flatten(app.routes):
        if not route.path.startswith("/api/"):
            continue
        endpoint_id = sg.route_endpoint_id(route)
        table[endpoint_id] = {
            "path": route.path,
            "methods": tuple(sorted(getattr(route, "methods", ()) or ())),
        }
    return table


def _static_from_file(path: Path, module_name: str) -> dict[str, dict]:
    source = path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    found: dict[str, dict] = {}
    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for decorator in node.decorator_list:
            if not isinstance(decorator, ast.Call):
                continue
            func = decorator.func
            if not isinstance(func, ast.Attribute):
                continue
            receiver = func.value
            if not isinstance(receiver, ast.Name):
                continue
            name = receiver.id
            if not (name == "router" or name.endswith("_router") or name == "app"):
                continue
            method = func.attr.upper()
            if method not in HTTP_METHODS:
                continue
            identifier = (
                f"main.{node.name}" if module_name == "main" else f"{module_name}.{node.name}"
            )
            found[identifier] = {
                "module": module_name,
                "function": node.name,
                "receiver": name,
                "method": method,
            }
    return found


def static_routes() -> dict[str, dict]:
    found: dict[str, dict] = {}
    for path in sorted(API_DIR.glob("*.py")):
        found.update(_static_from_file(path, path.stem))
    found.update(_static_from_file(MAIN, "main"))
    return found


def main() -> int:
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    runtime = runtime_routes()
    static = static_routes()
    rows = []
    for endpoint_id in sorted(set(runtime) | set(static)):
        entry = static.get(endpoint_id, {})
        live = runtime.get(endpoint_id, {})
        rows.append(
            {
                "endpoint_id": endpoint_id,
                "module": entry.get("module", endpoint_id.split(".", 1)[0]),
                "function": entry.get("function", endpoint_id.split(".", 1)[-1]),
                "decorator_receiver": entry.get("receiver", ""),
                "static_method": entry.get("method", ""),
                "runtime_path": live.get("path", ""),
                "runtime_methods": "|".join(live.get("methods", ())),
                "static_present": bool(entry),
                "runtime_present": bool(live),
                "classification": api_route_registry.classify_endpoint_id(endpoint_id),
                "reason_code": api_route_registry.reason_for(endpoint_id),
            }
        )
    with REPORT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    parity = api_route_registry.route_parity(set(runtime))
    print(
        {
            "rows": len(rows),
            "runtime": len(runtime),
            "static": len(static),
            "runtime_not_registered": parity["runtime_not_registered"],
            "registered_not_runtime": parity["registered_not_runtime"],
            "unknown": [
                row["endpoint_id"]
                for row in rows
                if row["classification"] == api_route_registry.UNKNOWN_UNVERIFIED
            ],
        }
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
