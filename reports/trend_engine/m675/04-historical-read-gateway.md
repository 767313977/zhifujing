# M6.7.5 B4：Historical Read Gateway

实现：`backend/app/services/trend_engine/historical_read_gateway.py`（纯函数）
测试：`tests/test_m675_historical_read_gateway.py`（11 项）
策略矩阵：`04-api-query-policy-matrix.csv`（156 行）

## 1. 上下文

`HistoricalReadContext`：endpoint_id、query_mode、as_of、as_of_precision、known_at、
data_revision、price_domain、pit_policy_version、universe_revision、requested_coverage、
timezone、caller_purpose、eligibility、extra。

## 2. 模式与行为

| 模式 | 行为 |
| --- | --- |
| `CURRENT_SNAPSHOT_ONLY` | 允许；传 as_of 时记录 `HISTORICAL_QUERY_UNSUPPORTED`，**不静默冒充** |
| `HISTORICAL_RAW_DISPLAY` | 允许历史原始行；`pit_verified=False`、`NON_PIT_RAW_HISTORY` |
| `HISTORICAL_PIT_DISPLAY` | 必须有 known_at/revision/price domain/PIT 策略；缺失即 BLOCKED |
| `EXPLORATORY_HISTORICAL` | 允许但 `EXPLORATORY_ONLY`、不得正式出报告 |
| `FORMAL_RESEARCH` | 必须有 `formal_report_allowed=True` 的 eligibility |
| `UNKNOWN_UNVERIFIED` | fail closed |

## 3. 绕过测试

- 当前快照传历史日期 → 降级标记，不假装历史；
- raw 历史无 as_of → BLOCKED；
- PIT 缺字段 → BLOCKED；
- known_at > as_of → BLOCKED；
- 空时区 → BLOCKED；
- 未注册 endpoint / 未知 mode → UNKNOWN_UNVERIFIED；
- 正式研究无 eligibility → BLOCKED；
- `require_read_allowed` 抛 `ReadNotAllowed`。

## 4. 与公开 API 的关系

- 本轮**未接线**到任何 API 路由（shadow only）；
- `tests/test_m675_api_endpoint_shadow_validation.py` 断言 `backend/app/api/*.py`
  不出现 `historical_read_gateway` / `HistoricalReadContext`；
- 对外 schema、HTTP status、默认行为均未改变。
