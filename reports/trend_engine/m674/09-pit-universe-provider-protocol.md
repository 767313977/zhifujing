# M6.7.4 B9：PIT / Universe 未来数据源适配协议

> 本轮**不调用任何真实供应商**，只定义供应商无关的内部契约。

## 1. 历史状态协议

`SecurityStatusRecord`：

- `security_id`、`status_type`（ST / DELISTED / DELISTING_ARRANGEMENT / SUSPENDED / NORMAL）；
- `effective_from` / `effective_to`（生效区间）；
- `announced_at` / `known_at` / `ingested_at`（**公告时间与可知时间分离**）；
- `source_id` / `source_record_id`（来源身份，必填）；
- `revision`、`supersedes`（更正链）；
- `quality_status`。

校验：`known_at < announced_at` → `KNOWN_BEFORE_ANNOUNCED`；区间倒置、缺来源、
revision<1 一律拒绝。

## 2. 历史 universe 协议

`UniverseRecord`：

- `security_id`、`universe_type`（INDEX/SECTOR/CUSTOM）、`state`（INCLUDED/EXCLUDED/UNKNOWN）；
- `effective_from` / `effective_to`、`known_at`；
- `source_id` / `evidence_id`、`revision`、`coverage_status`（IN/OUTSIDE/NO_COVERAGE_DATA）。

`UNKNOWN` 原样保留，不默认纳入/剔除。

## 3. Provider Adapter

`ProviderAdapter`（Protocol）：`capabilities()` / `get_coverage()` /
`fetch_security_status()` / `fetch_historical_universe()` / `validate_payload()`。

`FakeProvider` 特征：

- **零网络**（无 requests/httpx/urllib/socket 导入）；
- 授权检查：purpose / dataset / storage 任一未授权 → `AuthorizationError`；
- 预算：`request_budget=0` 或累计超预算 → `BudgetExceeded`（调用前拒绝）；
- 覆盖期：`as_of_date` 越界 → `CoverageError`；
- 幂等：同一请求键重复调用返回同一结果，payload log 只记一次；
- 更正：`resolve_supersedes` / `pick_current`，检测环与悬空引用；
- fixture：`validate_payload` 永远返回 `quality_status=FIXTURE`、
  `formal_report_allowed=False`，**不可能让 Gate PASS**。

## 4. 授权与存储

- 原始 payload 默认不持久化（只有摘要与计数进 `PayloadLog`）；
- `storage` 必须显式授权（如 `memory`），写盘需单独许可；
- 未授权时 fail closed，不写任何缓存。

## 5. 测试

`tests/test_m674_provider_protocol.py`（13 项）：零预算、未授权 purpose/dataset/storage、
覆盖期外、effective/known 分离、公告不得回填、缺来源拒绝、未来生效记录拒绝、
幂等、supersedes 链与环、fixture 永不 PASS、Protocol 兼容。

## 6. 明确未做

- 未实现真实网络客户端；
- 未购买/申请任何数据许可；
- 未把 fixture 数据写入研究库；
- 本协议完成 ≠ G3/G9-PIT PASS。
