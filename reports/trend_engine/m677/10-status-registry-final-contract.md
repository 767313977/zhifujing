# M6.7.7 B10：Status Registry 最终契约

- 实现：`backend/app/services/trend_engine/status_registry.py`（`m676-status-1`）
- CLI 分类闭环：`backend/app/services/trend_engine/cli_classification.py`
- 测试：`tests/test_m677_status_unknown_closure.py`（7 passed）

## 1. 分层（不合并数字）

| 层 | 数量 | 说明 |
| --- | --- | --- |
| QUALITY | 15 | `status_codes.STATUS_REGISTRY` |
| DECISION | 17 键 → 7 分类 | 含仅分类的 AUTHORIZATION_REQUIRED / PARAMETER_ERROR |
| FAILURE | 7 | OK / RETRYABLE / DATA_GAP / AUTHORIZATION / PARAMETER / INTEGRITY / NOT_ELIGIBLE |
| ELIGIBILITY | 3 | ELIGIBLE / NOT_ELIGIBLE / UNKNOWN |
| JOB | 3 | SUCCESS / PARTIAL / FAILED |

## 2. unknown 处理

| 情况 | 行为 |
| --- | --- |
| 未登记状态字符串 | `UnknownStatus` |
| `UNKNOWN`（eligibility 显式值） | 允许识别，但 `is_pass=False`、退出码非 0 |
| CLI 分类 unknown | 3 个脚本显式 override（见第 3 节） |
| 路由未登记 | `UNKNOWN_UNVERIFIED`（shadow fail closed） |

## 3. CLI 3 个 unknown 根因与归类

| 脚本 | 根因 | 归类 | reason |
| --- | --- | --- | --- |
| prod_readonly_audit.py | 未匹配 `prod_` 前缀 | diagnostics_audit | READONLY_PRODUCTION_AUDIT |
| rescan_patterns.py | 派生重扫未匹配 ingestion | data_ingestion | DERIVED_RESCAN |
| ifind_skill.py | 供应商封装未匹配 | data_ingestion | PROVIDER_TOOL_WRAPPER |

不是命名漂移、大小写或序列化问题；是启发式规则缺口。

## 4. 别名与废弃策略

- 显式 alias 只有 `AUTHORIZATION_REQUIRED`、`PARAMETER_ERROR`（分类层）；
- 不存在按字符串相似度自动归类的逻辑；
- 废弃状态：当前无；未来新增必须：
  1. 进入 `CLASSIFICATION_ONLY` 或新层；
  2. 给出 migration 说明；
  3. 保持旧读取可解释。

## 5. 兼容性

| 项 | 状态 |
| --- | --- |
| QUALITY 15 | 未增删 |
| DECISION 17 键 | 未增删 |
| `describe_status("AUTHORIZATION_REQUIRED")["known"]` | 仍 False |
| 退出码 | 0/2/3/4/5/6 不变 |
| taxonomy_version | `m676-status-1`（未 bump） |

## 6. 转换

- 传播取 worst severity，空列表 → UNKNOWN；
- 不允许把 PARTIAL/PIT_UNVERIFIED/UNKNOWN 提升为 PASS；
- 授权→5、参数→2、完整性→6；
- 矩阵见 `reports/trend_engine/m676/10-status-taxonomy-and-transition-contract.md`。

## 7. 未解决

- 历史报告/CSV 中仍有自由文本状态，本契约只约束代码路径；
- stock_phase 等派生状态不进入该 registry（非 quality 状态）。
