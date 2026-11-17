# M6.7.6 B10：Status Registry 与分类字符串统一

- 新增：`backend/app/services/trend_engine/status_registry.py`（`TAXONOMY_VERSION = "m676-status-1"`）
- 清单：`10-status-registry-inventory.csv`（23 行：15 + 2 + 3 + 3）
- 测试：`tests/test_m676_status_registry.py`（**15 passed**）

## 1. 四层区分（不强行合并 15 与 17）

| 层 | 内容 | 数量 | owner |
| --- | --- | --- | --- |
| QUALITY | `status_codes.STATUS_REGISTRY` | 15 | `status_codes` |
| DECISION | `STATUS_CATEGORIES` 的键（15 + 2 仅分类） | 17 键 → 7 分类 | `status_codes` |
| FAILURE | `CATEGORY_*`（OK / RETRYABLE / DATA_GAP / AUTHORIZATION / PARAMETER / INTEGRITY / NOT_ELIGIBLE） | 7 | `status_codes` |
| ELIGIBILITY | `ELIGIBLE / NOT_ELIGIBLE / UNKNOWN` | 3 | `pit_guard` |
| JOB | `SUCCESS / PARTIAL / FAILED` | 3 | `scheduler_temporal` |

`AUTHORIZATION_REQUIRED` 与 `PARAMETER_ERROR` **不是** quality status，只作为分类存在；
`AUTHORIZATION_REQUIRED` 在 `describe_status` 中仍是 `known=False`（保持旧行为），
但 `category_for` / `exit_code_for` 正确映射到 5。

## 2. fail-closed 规则

| 规则 | 实现 |
| --- | --- |
| 未登记状态 | `UnknownStatus`（describe/severity/is_pass/merge 全部拒绝） |
| UNKNOWN / PARTIAL / PIT_UNVERIFIED | 永不 `is_pass`，`formal_report_allowed=False`，退出码非 0 |
| 授权拒绝 | 分类 `AUTHORIZATION_REQUIRED` → 退出码 5，不降级为 3 |
| 参数错误 | 退出码 2 |
| 内部 / 完整性 | `DATA_INTEGRITY_FAILURE` → 退出码 6 |
| 内部错误不得返回成功空数组 | 分类完整性 / 6；测试覆盖 |
| 状态合并 | 取 worst；空列表 → `UNKNOWN`（不是 PASS） |

## 3. 转换矩阵（传播规则）

`can_transition(from, to)` 只允许 severity 不下降：

| from \ to | PASS | IN_COVERAGE | PARTIAL | PIT_UNVERIFIED | DATA_QUALITY_INVALID | AUTHORIZATION |
| --- | --- | --- | --- | --- | --- | --- |
| PASS | 允许 | 允许 | 允许 | 允许 | 允许 | 允许 |
| IN_COVERAGE | 允许 | 允许 | 允许 | 允许 | 允许 | 允许 |
| PARTIAL | **拒绝** | 拒绝 | 允许 | 允许 | 允许 | 允许 |
| PIT_UNVERIFIED | **拒绝** | 拒绝 | 允许 | 允许 | 允许 | 允许 |
| DATA_QUALITY_INVALID | **拒绝** | 拒绝 | **拒绝** | **拒绝** | 允许 | 允许 |
| AUTHORIZATION | **拒绝** | 拒绝 | **拒绝** | **拒绝** | **拒绝** | 允许 |

严重度顺序（0 最好 → 8 最差）：
`PASS/IN_COVERAGE(0) < PARTIAL(2) < OUTSIDE_COVERAGE/NO_COVERAGE_DATA/NON_PIT(3) <
PRICE_DOMAIN_*(4) < PIT_UNVERIFIED/NOT_ELIGIBLE(5) < DATA_QUALITY_INVALID/PARAMETER(6) <
AUTHORIZATION(7) < 未登记(8)`。

## 4. 各消费方映射

| 消费方 | 使用方式 |
| --- | --- |
| API | 不做公开状态字段变更；B5 shadow 只用 `diagnostic_id` 与 policy status |
| CLI | `cli_contract` 用 `category_for` / `exit_code_for`；B8 allowlist |
| Scheduler | `scheduler_temporal.completion_status` / `job_store` 的 error_class |
| Cache | `status_codes` 的 CACHE_IDENTITY_INCOMPLETE / DATA_REVISION_UNKNOWN |
| Artifact | `quality_status` 必须来自 QUALITY 层；`validate_manifest` 保持原逻辑 |
| 诊断 | `diagnostic_summary` 输出 worst_status / worst_category / exit_code |

## 5. 兼容性

- `status_codes` 未删除、未重命名任何常量；
- 旧报告中的 15/17 计数仍可解释；
- `describe_status("AUTHORIZATION_REQUIRED")["known"]` 仍为 False（不伪造登记）；
- 新增 `status_registry` 只读聚合，不改变任何既有调用方行为；
- `validate_registry()` 自检：owner / category / exit code / 计数 / formal 禁令。

## 6. 已知限制

1. `UNKNOWN` 同时是 eligibility 取值与通用未知语义，`layer_of("UNKNOWN")` 归为
   ELIGIBILITY；任何非该取值都 fail closed；
2. FAILURE 层没有独立 CSV 行（由 7 个 `CATEGORY_*` 常量表达，清单中通过 category 列体现）；
3. 状态字符串在历史报告/CSV 中仍有自由文本，本模块只统一**代码路径**。
