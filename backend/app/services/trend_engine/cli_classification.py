"""M6.7.7 B10：CLI 分类闭环（显式 override，替代启发式 unknown）。

M6.7.6 的 `08-cli-full-inventory.csv` 有 3 个 `unknown`：

- `prod_readonly_audit.py`：规则未覆盖 `prod_` 前缀；
- `rescan_patterns.py`：派生重扫未匹配 ingestion；
- `ifind_skill.py`：供应商封装工具未匹配。

本模块给出显式分类与理由，供 inventory 生成/测试引用；不改变任何脚本行为。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class CliClassification:
    script: str
    classification: str
    reason_code: str
    evidence: str


EXPLICIT_OVERRIDES: dict[str, CliClassification] = {
    "prod_readonly_audit.py": CliClassification(
        "prod_readonly_audit.py",
        "diagnostics_audit",
        "READONLY_PRODUCTION_AUDIT",
        "只读审计备份副本；已在 M6.7.6 CLI allowlist",
    ),
    "rescan_patterns.py": CliClassification(
        "rescan_patterns.py",
        "data_ingestion",
        "DERIVED_RESCAN",
        "按现规则重扫历史形态，写研究库派生表",
    ),
    "ifind_skill.py": CliClassification(
        "ifind_skill.py",
        "data_ingestion",
        "PROVIDER_TOOL_WRAPPER",
        "iFinD 技能封装/数据采集工具，属供应商入口",
    ),
}


def classify_script(script_name: str, fallback: str = "unknown") -> str:
    override = EXPLICIT_OVERRIDES.get(script_name)
    return override.classification if override is not None else fallback


def remaining_unknown(script_names: list[str]) -> list[str]:
    return [name for name in script_names if name not in EXPLICIT_OVERRIDES]
