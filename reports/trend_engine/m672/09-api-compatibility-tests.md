# M6.7.2 B9：API 兼容性测试设计（未执行，等待批准）

## 1. 目标

证明新增可选字段/响应头**不改变老客户端解析结果**。

## 2. 用例

| ID | 场景 | 期望 |
| --- | --- | --- |
| AC-01 | 当前响应 golden 快照 | 与基线逐字段一致 |
| AC-02 | 新增 `price_domain=null` | 老客户端解析成功，行为不变 |
| AC-03 | 新增响应头 | body 不变 |
| AC-04 | `price_domain=UNKNOWN` | 不得输出 `RAW` |
| AC-05 | `price_domain=SYNTHETIC_RETURN_CHAIN` | 展示文案为「收益链合成（非正式复权）」 |
| AC-06 | 老客户端忽略未知字段 | 反序列化成功（Pydantic `extra=ignore`） |
| AC-07 | OpenAPI diff | 仅允许 optional/新增，不改必填 |
| AC-08 | 新 endpoint `/daily/meta`（备选） | 200 + 元数据，不影响 `/daily` |

## 3. 实施顺序

1. 生成当前响应 golden（只读，不写生产）；
2. 在测试环境启用 Phase 1 响应头；
3. 跑 AC-02/03/06/07；
4. 只有全部通过且用户批准后才修改公开 schema。

## 4. 当前状态

**未执行**。本阶段未修改 `schemas.py`、未改 endpoint、未升级 API version。
