# M6.7.7 B7：Shadow ASGI 加固

- 测试：`tests/test_m677_shadow_streaming.py`（6 passed）、
  `tests/test_m677_shadow_failure_isolation.py`（6 passed）
- 实现未改：仍为纯 ASGI 中间件、默认关闭、shadow-only

## 1. 覆盖

| 场景 | 结果 |
| --- | --- |
| StreamingResponse（多 chunk） | body 顺序/内容完全一致 |
| Chunked body 转发 | send 消息原样转发 |
| response.start/body 消息 | 不改 headers/status |
| 响应前异常 | 原样上抛，无诊断记录 |
| 响应后异常 | 不吞异常 |
| ASGI disconnect | 响应不受影响 |
| background task | 在 app 调用内执行，不被 shadow 提前返回 |
| mounted sub-app | 响应正常；诊断按子路由 id 记录或 fail closed |
| 慢 sink | response.start 不被阻塞（<0.25s） |
| sink 不可用 | 异常隔离 |
| contextvars | 正常传播 |
| 并发 8 请求 | 8 条诊断，endpoint_id 一致 |
| request.state | 不被写入 shadow 字段 |

## 2. 不变量

- shadow 不消费/破坏 receive stream；
- 不修改 response body/status/headers；
- sink 失败只 warning；
- 每个事件有 `diagnostic_id`；
- `formal_report_allowed` 恒 false；
- 不调用 `require_read_allowed`。

## 3. 测试基建修正

M6.7.6 的极简 ASGI harness 对 StreamingResponse 会忙循环（`receive` 立即返回）。
本轮 harness 改为“body 只返回一次，之后 await 一个永不 set 的 Event”，
让 Starlette 的 disconnect 监听任务可被正常取消。

## 4. 限制

- 未跑真实 uvicorn 网络栈；
- WebSocket 不适用（应用只有 HTTP）；
- 性能开销见 B8/B9（shadow 单端点 median ≈ 0.010ms）。
