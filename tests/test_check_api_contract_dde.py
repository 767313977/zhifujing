"""scripts/check_api_contract.py 的 DDE 签名检查正向/反向测试（仅测试工具，不改真实 API）。

覆盖：
- 旧签名 `(code: string, days = N)` 继续通过（保留旧契约检测能力）；
- 新签名可选 `live = true|false` 字面量：后端有 live 参数时按默认值严格校验；
- 基线后端 OpenAPI 没有 live 参数时，仅允许缺省或 `live = true`（默认请求 URL 不变）；
- 越界 days、表达式/额外参数、与后端默认不一致的 live 值均判失败。
"""

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_checker():
    spec = importlib.util.spec_from_file_location("check_api_contract", ROOT / "scripts" / "check_api_contract.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


checker = _load_checker()


def test_old_two_arg_signature_still_passes() -> None:
    text = "  stockDde: (code: string, days = 60) =>"
    ok, detail, value = checker.validate_dde_signature(text, 5, 100, None)
    assert (ok, detail, value) == (True, "ok:60", 60)


def test_optional_live_true_passes_on_both_baseline_and_live_backend() -> None:
    text = "  stockDde: (code: string, days = 60, live = true) =>"
    assert checker.validate_dde_signature(text, 5, 100, None)[0] is True
    assert checker.validate_dde_signature(text, 5, 100, True)[0] is True


def test_optional_live_literal_must_match_backend_default() -> None:
    text_false = "  stockDde: (code: string, days = 30, live = false) =>"
    assert checker.validate_dde_signature(text_false, 5, 100, False)[0] is True
    ok, detail, _ = checker.validate_dde_signature(text_false, 5, 100, True)
    assert ok is False and detail == "live_default_mismatch:false!=True"
    ok, detail, _ = checker.validate_dde_signature(text_false, 5, 100, None)
    assert ok is False and detail == "live_unsupported_on_backend:false"


def test_days_bounds_still_enforced() -> None:
    too_big = "  stockDde: (code: string, days = 120, live = true) =>"
    too_small = "  stockDde: (code: string, days = 4) =>"
    ok, detail, _ = checker.validate_dde_signature(too_big, 5, 100, None)
    assert ok is False and detail == "above_max:120>100"
    ok, detail, _ = checker.validate_dde_signature(too_small, 5, 100, None)
    assert ok is False and detail == "below_min:4<5"


def test_expressions_extra_params_and_non_literal_rejected() -> None:
    cases = [
        "  stockDde: (code: string, days = 60, live = flag) =>",
        "  stockDde: (code: string, days = 60, live = true, extra = 1) =>",
        "  stockDde: (code: string, days = defaultDays) =>",
        "  stockDde: (code: string, days = 1e2) =>",
    ]
    for text in cases:
        ok, detail, _ = checker.validate_dde_signature(text, 5, 100, True)
        assert ok is False and detail == "no_match", text


def test_optional_default_returns_none_when_baseline_backend_lacks_live() -> None:
    schema_only_days = {
        "paths": {
            "/api/stock/{code}/dde": {
                "get": {"parameters": [{"name": "code"}, {"name": "days", "schema": {"minimum": 5, "maximum": 100}}]}
            }
        }
    }
    schema_with_live = {
        "paths": {
            "/api/stock/{code}/dde": {
                "get": {
                    "parameters": [
                        {"name": "code"},
                        {"name": "days", "schema": {"minimum": 5, "maximum": 100}},
                        {"name": "live", "schema": {"default": True}},
                    ]
                }
            }
        }
    }
    assert checker._optional_default(schema_only_days, "/api/stock/{code}/dde", "get", "live") is None
    assert checker._optional_default(schema_with_live, "/api/stock/{code}/dde", "get", "live") is True
