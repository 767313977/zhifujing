"""M6.7.7 B5：API 缓存跨 worker 行为（进程隔离，不共享内存）。"""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from app.services.trend_engine import api_cache_runtime as api_cache

ROOT = Path(__file__).resolve().parents[1]


def _run_python(code: str) -> dict:
    env = dict(**__import__("os").environ)
    env["PYTHONPATH"] = str(ROOT / "backend") + ";" + env.get("PYTHONPATH", "")
    result = subprocess.run(
        [sys.executable, "-c", code],
        cwd=ROOT,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout.strip().splitlines()[-1])


def test_key_is_deterministic_across_processes() -> None:
    code = (
        "import json;"
        "from app.services.trend_engine import api_cache_runtime as c;"
        "print(json.dumps({'k': c.display_cache_key('x', {'symbol': '600519'},"
        " dataset_fingerprint='2026-11-17')}))"
    )
    first = _run_python(code)
    second = _run_python(code)
    assert first["k"] == second["k"]


def test_cache_dict_is_not_shared_between_processes() -> None:
    writer = _run_python(
        "import json;"
        "from app.api import patterns;"
        "patterns._TREND_CACHE['probe'] = (1, {});"
        "print(json.dumps({'size': len(patterns._TREND_CACHE)}))"
    )
    reader = _run_python(
        "import json;"
        "from app.api import patterns;"
        "print(json.dumps({'size': len(patterns._TREND_CACHE),"
        " 'has_probe': 'probe' in patterns._TREND_CACHE}))"
    )
    assert writer["size"] == 1
    assert reader["size"] == 0
    assert reader["has_probe"] is False


def test_process_invalidation_does_not_cross_workers() -> None:
    code = (
        "import json;"
        "from app.api import patterns;"
        "patterns._TREND_CACHE['probe'] = (1, {});"
        "from app.api import anomaly_map;"
        "anomaly_map.invalidate_theme_cache();"
        "print(json.dumps({'size': len(patterns._TREND_CACHE)}))"
    )
    payload = _run_python(code)
    assert payload["size"] == 1


def test_fingerprint_mutation_creates_new_key() -> None:
    one = api_cache.display_cache_key("x", {"days": 22}, dataset_fingerprint="2026-11-17|100")
    two = api_cache.display_cache_key("x", {"days": 22}, dataset_fingerprint="2026-11-17|101")
    assert one != two
    entry = api_cache.wrap_cache_value(one, "old", query_mode=api_cache.CURRENT_SNAPSHOT_ONLY)
    assert api_cache.unwrap_cache_value(entry, key=two, query_mode=api_cache.CURRENT_SNAPSHOT_ONLY) == (
        False,
        None,
    )


def test_revision_change_creates_new_key_across_processes() -> None:
    code = (
        "import json;"
        "from app.services.trend_engine import api_cache_runtime as c;"
        "print(json.dumps({'k': c.display_cache_key('x', {},"
        " query_mode='HISTORICAL_RAW_DISPLAY', as_of=__import__('datetime').date(2026,11,17),"
        " data_revision='rev-2')}))"
    )
    fresh = _run_python(code)["k"]
    local = api_cache.display_cache_key(
        "x",
        {},
        query_mode="HISTORICAL_RAW_DISPLAY",
        as_of=__import__("datetime").date(2026, 11, 17),
        data_revision="rev-1",
    )
    assert fresh != local


def test_unknown_revision_shared_cache_policy_still_blocks() -> None:
    from app.services.trend_engine import cache_policy as cp

    assert cp.evaluate_cache_policy(query_mode="CURRENT_SNAPSHOT_ONLY").allowed is False
    assert cp.evaluate_cache_policy(query_mode="HISTORICAL_RAW_DISPLAY").allowed is False
