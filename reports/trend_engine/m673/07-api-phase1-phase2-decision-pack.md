# M6.7.3 B7：API Phase 1 / Phase 2 决策包

**状态：NOT_IMPLEMENTED_PENDING_APPROVAL。未修改 schema、endpoint、响应头或版本。**

## 1. 方案对比

| 维度 | Phase 1：响应头 | Phase 2：响应体可选字段 |
| --- | --- | --- |
| 变更面 | 仅 header | Pydantic/OpenAPI/客户端类型 |
| 老客户端 | 无影响（忽略未知 header） | 多一个 null 字段，多数客户端兼容 |
| 缓存代理 | **共享缓存风险**：代理可能忽略 header，导致不同域共用缓存 | body 参与缓存键，风险低 |
| CORS | 需 `Access-Control-Expose-Headers` | 无 |
| 表达粒度 | 序列级 | bar 级或序列级 |
| UNKNOWN | header 值 `UNKNOWN` | `price_domain: null` 或 `"UNKNOWN"` |
| 推荐 | 先做（低侵入） | 后做（需版本/客户端协同） |

## 2. 推荐

1. Phase 1 先上：`X-Price-Domain`、`X-Price-Quality`；
2. 代理层必须把 header 纳入缓存键，或对 API 响应禁用共享缓存；
3. Phase 2 采用**序列级** `price_meta` 对象（避免每根 bar 重复），字段可选、默认 null；
4. `data_revision` 仅内部诊断，不公开；
5. 不升级 API version，除非前端/移动端要求。

## 3. UNKNOWN 表达

- header：`X-Price-Domain: UNKNOWN`；
- body：`"price_domain": null` 表示未声明，**不得**默认 `RAW`；
- 文档明确「null ≠ RAW」。

## 4. 兼容测试计划

见 [07-api-compatibility-test-plan.md](07-api-compatibility-test-plan.md)。

## 5. 离线提案

- [07-openapi-proposal.yaml](07-openapi-proposal.yaml)
- 示例：`GET /api/stock/600000/daily` 响应头 `X-Price-Domain: SYNTHETIC_RETURN_CHAIN`，body 不变。

## 6. 审批清单

- [ ] 批准 Phase 1 响应头；
- [ ] 确认代理缓存策略；
- [ ] 批准 Phase 2 序列级可选字段；
- [ ] 是否公开 `data_revision`（建议否）；
- [ ] 是否需要 API version；
- [ ] 前端/移动端类型生成是否同步。
