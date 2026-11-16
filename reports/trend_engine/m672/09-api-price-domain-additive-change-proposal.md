# M6.7.2 B9：API `price_domain` 兼容性提案（N-04）

**状态：NOT_IMPLEMENTED_PENDING_APPROVAL。本阶段未修改任何公开 API。**

## 1. 相关 endpoint

| Endpoint | Response model | 价格语义 | 调用方 |
| --- | --- | --- | --- |
| `GET /api/stock/{code}/daily` | `list[StockDailyRow]` | 合成收益链（`SYNTHETIC_RETURN_CHAIN`） | 个股页 K 线 |
| `GET /api/stock/{code}` | `StockProfile` | 当前快照 | 个股页 |
| `GET /api/patterns/hits` | 形态命中列表 | 合成链派生 | 形态页 |
| `GET /api/pools/...` | 池结果 | 合成链派生 | 选股池 |
| `GET /api/research/screen` | 研究筛选 | 合成链派生 | 研究页 |

## 2. 破坏性评估

| 方案 | 兼容性 | 说明 |
| --- | --- | --- |
| 直接在 `StockDailyRow` 增加必填 `price_domain` | **破坏** | 老客户端反序列化可能失败；OpenAPI 契约变更 |
| 增加可选 `price_domain: str \| None = None` | 低风险 | Pydantic 输出多一个 null 字段，多数客户端忽略 |
| 序列级 metadata（新字段 `price_meta`） | 低风险 | 避免每根 bar 重复 |
| 响应头 `X-Price-Domain` | **无破坏** | 不改 body；但前端需额外读取 |
| 新 endpoint `/daily/meta` | 无破坏 | 多一次请求 |

## 3. 推荐分阶段

1. **Phase 0（本阶段）**：不修改 API；内部 `Bars.price_domain` 已可用。
2. **Phase 1（需批准）**：`GET /{code}/daily` 增加响应头 `X-Price-Domain` 与 `X-Price-Quality`。
3. **Phase 2（需批准）**：新增序列级可选字段 `price_meta: {domain, quality_status, data_revision}`（默认 `null`）。
4. **Phase 3（需批准）**：`/patterns/hits`、`/pools`、`/research` 增加同样的可选 metadata。

## 4. 字段语义

| 字段 | 值 | 公开性 |
| --- | --- | --- |
| `price_domain` | `RAW / VERIFIED_QFQ / VERIFIED_HFQ / SYNTHETIC_RETURN_CHAIN / UNKNOWN` | 可公开 |
| `quality_status` | `OK / PARTIAL / UNKNOWN / INVALID_DATA` | 可公开 |
| `data_revision` | 修订 token | **内部诊断**，不建议公开 |
| `factor_*` | 因子血缘 | 内部诊断 |
| `known_at` | PIT 时间 | 研究接口可公开；普通行情不公开 |

## 5. 老客户端兼容测试设计

- 用当前生产响应做 golden 快照；
- 新增字段默认 `null` / 响应头缺失时，老客户端解析结果必须完全一致；
- 对 `price_domain=UNKNOWN` 不得输出 `RAW`；
- OpenAPI diff 只允许 `optional` 新增。

## 6. 审批清单

- [ ] 是否同意 Phase 1 响应头方案；
- [ ] 是否同意 Phase 2 可选字段；
- [ ] 是否公开 `data_revision`（建议否）；
- [ ] 是否需要 API version 号；
- [ ] 前端是否需要同步改造。

## 7. 提案文件

- [09-openapi-proposed-diff.yaml](09-openapi-proposed-diff.yaml)（仅提案，不接入生产）
- [09-api-compatibility-tests.md](09-api-compatibility-tests.md)
