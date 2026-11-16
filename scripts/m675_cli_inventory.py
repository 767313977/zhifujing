"""M6.7.5 B9：CLI 盘点（只读 AST）。"""

from __future__ import annotations

import argparse
import ast
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPTS = ROOT / "scripts"
OUT = ROOT / "reports/trend_engine/m675/09-cli-inventory.csv"


def collect() -> list[dict]:
    rows = []
    for path in sorted(SCRIPTS.glob("*.py")):
        source = path.read_text(encoding="utf-8-sig")
        tree = ast.parse(source)
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
        main_def = any(isinstance(node, ast.FunctionDef) and node.name == "main" for node in tree.body)
        guard = "__main__" in source and ("main()" in source or "run_cli" in source)
        sys_exit = source.count("sys.exit(")
        system_exit = source.count("raise SystemExit(") + source.count("SystemExit(")
        rows.append(
            {
                "file": str(path.relative_to(ROOT)).replace("\\", "/"),
                "lines": len(source.splitlines()),
                "argparse": "yes" if "argparse" in imports else "no",
                "click": "yes" if "click" in imports else "no",
                "typer": "yes" if "typer" in imports else "no",
                "has_main": "yes" if main_def else "no",
                "has_main_guard": "yes" if guard else "no",
                "sys_exit": sys_exit,
                "system_exit": system_exit,
                "research_guard": "yes" if "evaluate_backtest_eligibility" in source else "no",
                "exit_contract": "yes" if "cli_contract" in source else "no",
                "note": "",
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
    print(f"cli={len(rows)} out={out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
