# M6.7.1 B5：历史 ST / *ST / 退市状态 PIT 设计（R-04）

- 实现：[security_status.py](file:///c:/Users/76731/Documents/trae_projects/fupan/backend/app/services/trend_engine/security_status.py)
- 测试：[test_m671_security_status_pit.py](file:///c:/Users/76731/Documents/trae_projects/fupan/tests/test_m671_security_status_pit.py)（8 项）
- 定位：**契约与离线查询**；不接真实数据库、不伪造历史状态。

## 1. 状态枚举

`SecurityStatus`：`NORMAL`、`ST`、`STAR_ST`、`DELISTING_RISK`、`DELISTING_ARRANGEMENT`、`DELISTED`、`SUSPENDED`、`UNKNOWN`。

`STATUS_PRIORITY` 定义了「更严重」顺序（`UNKNOWN < NORMAL < SUSPENDED < ST < STAR_ST < DELISTING_RISK < DELISTING_ARRANGEMENT < DELISTED`），用于多来源/区间合并时取更严重状态。

## 2. 事件契约

`SecurityStatusEvent` 字段：

| 任务书字段 | 实现字段 | 说明 |
| --- | --- | --- |
| `security_id` | `security_id` | 证券主键（非代码复用） |
| `status_type` / `status_value` | `status` | 当前统一为一个状态值；类型维度留待真实源接入时扩展 |
| `effective_from` / `effective_to` | 同名 | 状态实际生效区间，`[from, to)` |
| `announced_at` | 同名 | 公告时间 |
| `available_at` | 同名 | 策略系统最早可获得时间（**严格 PIT 依据**） |
| `ingested_at` | 同名 | 实际采集入库时间 |
| `source` / `source_record_id` / `revision_id` | 同名 | 来源与版本 |
| `is_cancelled` | 同名 | 撤销事件不参与查询 |
| `quality_status` | 同名 | 默认 `UNKNOWN` |

四个时间严格分离：`effective_*` 是事实生效；`announced_at` 是公告；`available_at` 是可用；`ingested_at` 是入库。**不用 `ingested_at` 替代 `available_at`**。

## 3. 查询语义

`get_security_status(repository, security_id, as_of_date, known_at=None, strict_pit=True)`

1. 严格 PIT 且缺 `known_at` → `UNKNOWN` + `reason=KNOWN_AT_REQUIRED` + `quality_status=PIT_UNVERIFIED`；
2. 无 repository → `UNKNOWN` + `NO_STATUS_SOURCE`（**不返回 NORMAL**）；
3. 候选条件：`effective_from <= as_of < effective_to`，且 `available_at <= known_at`；
4. 无候选 → `UNKNOWN` + `NO_MATCHING_EVENT`；
5. 同一时点多个不同状态 → `UNKNOWN` + `CONFLICT`，保留 `evidence_ids`；
6. 唯一状态 → 返回该状态；全部候选都有 `available_at` 时为 `VERIFIED`，否则 `PARTIAL`。

## 4. 禁止事项（已落实）

| 禁止 | 落实方式 |
| --- | --- |
| 当前名称回填历史 ST | `current_name_heuristic` 显式返回 `basis=CURRENT_SNAPSHOT_HEURISTIC`、`historical_usable=False` |
| 简称字符串猜历史 | 同上；不进入 `get_security_status` |
| 当前退市名单推断过去 | 查询只认事件证据 |
| 缺失状态填 NORMAL | 一律 `UNKNOWN` |
| synthetic fixture 生成真实状态 | 仓库为 `InMemoryStatusRepository`，仅测试/契约 |
| 无证据把 UNKNOWN 改成 NORMAL | 无任何默认 NORMAL 分支 |

## 5. 生产现状

- 四个研究库中**没有**授权历史状态表；
- 因此生产严格 PIT 查询只能返回 `PIT_UNVERIFIED` 或阻断；
- 现有 `limit_rules.limit_pct` 的当前名称判断**保留**，但只适用于当前/在线口径，历史回测必须标注档位不确定；
- 本阶段未执行任何数据库 migration（仅新增纯 Python 模块）。

## 6. 后续接入前置条件

1. 获得可授权、可持久化的历史状态源（含公告日与可得日）；
2. 明确 `security_id` 与代码复用的映射；
3. 建表并安装 revision 触发器（仅在隔离库验证后）；
4. 用真实样本做 `effective/available` 边界对照；
5. 在这之前，G9-PIT 保持 FAIL/PARTIAL。
