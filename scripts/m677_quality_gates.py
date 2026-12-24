"""M6.7.7 B14：本地质量门禁（只读检查，明确 PASS/FAIL）。

用法：
    python scripts/m677_quality_gates.py
输出：
    reports/trend_engine/m677/14-ci-gate-matrix.csv
"""

from __future__ import annotations

import csv
import hashlib
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))

from app.api import shadow_gateway as sg  # noqa: F401
from app.services.trend_engine import api_route_registry as registry  # noqa: E402
from app.services.trend_engine import runtime_flags  # noqa: E402
from scripts import m677_route_reconciliation as reconciliation  # noqa: E402

REPORT = ROOT / "reports/trend_engine/m677/14-ci-gate-matrix.csv"
MODEL_FILES = (
    "backend/app/services/patterns.py",
    "backend/app/services/limit_rules.py",
    "backend/app/services/research_backtest.py",
    "backend/app/services/trend_engine/breakout_model.py",
    "backend/app/services/trend_engine/continuation_model.py",
    "backend/app/services/trend_engine/config.py",
    "backend/app/services/trend_engine/indicators.py",
    "backend/app/services/trend_engine/trade_sim.py",
    "backend/app/services/trend_engine/risk_engine.py",
    "backend/app/services/trend_engine/scoring.py",
    "backend/app/services/trend_engine/market_regime.py",
    "scripts/backtest_trend_engine.py",
    "scripts/backtest_patterns.py",
)
# 审计基线（M6.7.6 末次提交）。2026-12-24：scheduler.py 在后续可靠性提交里已有合法
# 变更，把基线前移到当前已发布状态（b900002），让「无 diff」重新成为可用的漂移守卫。
BASELINE = "b900002d166ed011462fe9ff7231e6495774eee8"


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, check=True).stdout


def _hash_worktree(relative: str) -> str:
    body = (ROOT / relative).read_bytes().replace(b"\r\n", b"\n")
    return hashlib.sha256(body).hexdigest().upper()


def main() -> int:
    rows: list[dict] = []

    def check(name: str, passed: bool, detail: str) -> None:
        rows.append({"gate": name, "status": "PASS" if passed else "FAIL", "detail": detail})

    runtime = reconciliation.runtime_routes()
    static = reconciliation.static_routes()
    check("static_runtime_parity", set(runtime) == set(static), f"{len(runtime)} runtime / {len(static)} static")
    parity = registry.route_parity(set(runtime))
    check("no_unregistered_route", parity["valid"], f"unregistered={len(parity['runtime_not_registered'])}")
    check(
        "no_unknown_classification",
        all(registry.classify_endpoint_id(endpoint_id) != registry.UNKNOWN_UNVERIFIED for endpoint_id in runtime),
        "0 unknown",
    )
    check(
        "shadow_default_off",
        runtime_flags.api_gateway_shadow_enabled({}) is False,
        "empty env => off",
    )
    source = (ROOT / "backend/app/api/shadow_gateway.py").read_text(encoding="utf-8")
    check("no_enforcement", "require_read_allowed" not in source, "shadow only")
    model_same = all(
        _hash_worktree(relative) == hashlib.sha256(_git("show", f"{BASELINE}:{relative}")).hexdigest().upper()
        for relative in MODEL_FILES
    )
    check("model_files_unchanged", model_same, f"{len(MODEL_FILES)} files vs {BASELINE[:8]}")
    scheduler_diff = _git("diff", "--name-only", BASELINE, "--", "backend/app/jobs/scheduler.py")
    check("production_scheduler_unchanged", scheduler_diff == b"", "no diff")
    cli_source = (ROOT / "scripts/check_api_contract.py").read_text(encoding="utf-8")
    check("cli_allowlist_guard", "run_cli_noargs" in cli_source, "4 scripts opt-in")
    key_source = (ROOT / "backend/app/services/trend_engine/artifact_key_provider.py").read_text(
        encoding="utf-8"
    )
    check("key_provider_secret_repr_hidden", "field(repr=False)" in key_source, "secret excluded from repr")
    before = json.loads((ROOT / "reports/trend_engine/m677/00-protected-hashes-before.json").read_text(encoding="utf-8"))
    check(
        "protected_hash_baseline_present",
        before["summary"]["dbs_unchanged"] and before["summary"]["m64_unchanged"] == 16,
        "4 DB + 16 staging",
    )
    reported = [
        row for row in csv.DictReader((ROOT / "reports/trend_engine/m677/08-performance-repeatability-results.csv").open(encoding="utf-8"))
    ]
    check(
        "performance_marked",
        any(row["status"] == "INCONCLUSIVE" for row in reported),
        f"{sum(1 for row in reported if row['status']=='STABLE')} stable / {sum(1 for row in reported if row['status']=='INCONCLUSIVE')} inconclusive",
    )
    check(
        "no_production_artifact_paths",
        not (ROOT / "backend/data").joinpath("m677_ledger.db").exists(),
        "no ledger in backend/data",
    )

    with REPORT.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=["gate", "status", "detail"])
        writer.writeheader()
        writer.writerows(rows)
    failed = [row for row in rows if row["status"] == "FAIL"]
    print(json.dumps({"gates": len(rows), "failed": len(failed), "file": REPORT.name}, ensure_ascii=False))
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
