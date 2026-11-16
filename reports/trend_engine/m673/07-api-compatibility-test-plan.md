# M6.7.3 B7：API 兼容性测试计划（未执行）

| ID | 场景 | 期望 | 阶段 |
| --- | --- | --- | --- |
| AC-01 | 当前 `/daily` golden 快照 | body 与基线一致 | 0 |
| AC-02 | 新响应头存在 | 客户端忽略时解析不变 | 1 |
| AC-03 | 代理缓存 | header 参与键或禁用共享缓存 | 1 |
| AC-04 | CORS | `Access-Control-Expose-Headers` 含新头 | 1 |
| AC-05 | `price_domain=null` | 老客户端正常；不得解释为 RAW | 2 |
| AC-06 | `price_domain=UNKNOWN` | 明确未知，不显示「前复权」 | 2 |
| AC-07 | `price_domain=SYNTHETIC` | 展示「收益链合成」 | 2 |
| AC-08 | OpenAPI diff | 仅 optional 新增 | 2 |
| AC-09 | 移动端/前端类型生成 | 编译通过，默认值处理正确 | 2 |
| AC-10 | 无 `price_meta` | 与当前响应完全一致 | 2 |

## 执行门槛

- 用户批准 Phase 1/2；
- 先在生产只读环境采集 golden；
- 任何失败都不得修改公开 schema 来“适配”测试。
