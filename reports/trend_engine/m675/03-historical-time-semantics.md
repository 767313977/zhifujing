# M6.7.5 B3：历史时间与 PIT 语义

实现：`backend/app/services/trend_engine/time_semantics.py`（纯函数）
契约：`03-pit-time-contract.schema.json`
测试：`tests/test_m675_time_semantics.py`（10 项）

## 1. 字段定义

| 字段 | 含义 | 约束 |
| --- | --- | --- |
| `effective_at` | 事实在业务世界生效 | 可晚于 as_of（尚未生效），但必须标记 |
| `announced_at` | 公开公告时间 | 可为空（未知） |
| `known_at` | 系统/市场可合理获知 | 必须带时区；缺失 → `PIT_UNVERIFIED` |
| `ingested_at` | 实际入库时间 | ≥ announced_at、≥ known_at |
| `as_of` | 用户观察时点 | 必须声明精度 |
| `data_revision` | 数据版本身份 | 正式 PIT 必填 |
| `trading_date` | 交易日 | `TRADING_CLOSE` 精度时必填 |
| `calendar_version` | 交易日历版本 | as_of 存在时必填 |
| `timezone` | 显式时区 | 空 → 拒绝 |

## 2. 规则

1. `effective_at` ≠ `known_at`：生效与可知是两件事；
2. `announced_at` 不要求等于 `ingested_at`；
3. 后来公告不得回填：`known_at >= announced_at`；
4. 当前快照不能推导历史：无 known_at → `PIT_UNVERIFIED`；
5. 无法判断当时是否已知 → `PIT_UNVERIFIED`，不得猜；
6. `as_of` 精度三选一：`TRADING_CLOSE` / `NATURAL_DAY` / `EXACT`；
7. 区间统一双闭 `[start, end]`，起止倒置拒绝；
8. 复权因子/公司行为必须 `factor_known_at <= as_of`，不得用未来公告；
9. 所有 datetime 必须带时区，naive 直接拒绝；转换必须显式指定时区。

## 3. 错误与状态

- `TimeSemanticsError`：非法/自相矛盾；
- `validate_time_facts` 返回 flags（`KNOWN_BEFORE_ANNOUNCED`、`INGESTED_BEFORE_KNOWN`、`KNOWN_AFTER_AS_OF`、`AS_OF_PRECISION_MISSING`、`CALENDAR_VERSION_MISSING`、`PIT_UNVERIFIED`）；
- `require_time_contract` 对非 PIT_UNVERIFIED 的 flag 抛错，PIT_UNVERIFIED 作为状态返回。

## 4. 与 API 的关系

本轮不改变 API 响应；时间契约供 Historical Read Gateway、报告 manifest 与未来
PIT 数据源使用。API 历史展示仍为 `HISTORICAL_RAW_DISPLAY`，不得因为“有 date 参数”
就宣称 PIT。
