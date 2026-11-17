# M6.7.6 B1：M6.7.5 独立源码复核

- 复核对象：`087d7090d46305ea7e73dfe0663fee8cda0ed9ce`（M6.7.5 最终 HEAD）
- 复核方式：直接读源码 + `git grep` + 盘点 CSV 统计，不采信报告自述
- 结论：M6.7.5 报告的主要事实**与源码一致**；但“有契约/有测试”与“已接入运行时”
  之间存在系统性差距，构成本轮 B2–B10 的工作范围。

## 1. API 端点盘点

`reports/trend_engine/m675/02-api-route-inventory.csv` 实际行数 **156**，
`target_classification` 分组：

| 分类 | 数量 |
| --- | --- |
| `CURRENT_SNAPSHOT_ONLY` | 106 |
| `HISTORICAL_RAW_DISPLAY` | 50 |
| `HISTORICAL_PIT_DISPLAY` | 0 |
| `FORMAL_RESEARCH` | 0 |
| `UNKNOWN_UNVERIFIED` | 0 |

50 + 106 = 156，与报告一致。**50 个历史端点全部为 RAW display，无 PIT。**

## 2. Gateway 接线状态

`git grep -l historical_read_gateway`：

```
tests/test_m675_api_endpoint_shadow_validation.py
tests/test_m675_api_security_chaos.py
tests/test_m675_historical_read_gateway.py
tests/test_m675_status_propagation.py
```

`backend/app/api/**`、`backend/app/services/**`（除模块自身）、`scripts/**` **零引用**。
结论：Gateway 是**纯测试期 shadow**，未进入任何真实请求链。任务书 B5 的“接 shadow
到真实路由”在 M6.7.5 完全未做。

`shadow_evaluate()` 自身固定返回 `response_changed=False`，但没有任何路由调用它，
因此 M6.7.5 报告的“156 端点 shadow validation 全部通过”是**测试内构造调用**，
不等于运行时覆盖。

## 3. API 展示缓存现状

`historical_api_cache.HistoricalApiCacheIdentity` 仅出现在模块自身与
`tests/test_m675_api_cache_identity.py`、`tests/test_m675_api_security_chaos.py`。
现有 API/service 缓存仍为各模块自建实现（B6 将逐项建清单），已确认存在的包括：

| 位置 | 形态 |
| --- | --- |
| `backend/app/api/patterns.py`（`_TRACK_CACHE`，`main._warm_pattern_cache` 预热） | module dict + 时间戳 |
| `backend/app/api/pools.py`（`_track_cache`） | module dict + 最大条数淘汰 |
| `backend/app/api/etf.py`（`_track_cache`，`_TRACK_CACHE_MAX=64`） | module dict + 时间戳 |
| `backend/app/api/admin.py`（`_coverage_cache` + `_invalidate_coverage_cache`） | module 单槽 + TTL |
| `backend/app/api/stock.py`（体检缓存 `_trap_key`） | 键含 session/revision，revision 缺失返回 None |
| `backend/app/services/etf_flow.py`（`_USABLE_CACHE` / `_SPLIT_CACHE`） | module 元组 |
| `backend/app/services/etf_track.py`（`_DATA_CACHE` + `rows_cache`） | module 元组 + 字典 |
| `backend/app/services/etf_screen.py`（`_RAW_CACHE`） | module 元组 |
| `backend/app/jobs/collect_etf_bar.py`（`_SHARE_CODES_CACHE` / `_FUND_TYPES_CACHE`） | 采集进程内缓存 |

均**未使用** 11 维身份，均未携带 revision / query_mode / price_domain / PIT 维度。

## 4. Scheduler 持久化状态

`scheduler_temporal` 只在 `tests/test_m675_scheduler_temporal_semantics.py` 与
`tests/test_m675_status_propagation.py` 出现。`backend/app/scheduler*`、`jobs/**`
没有任何 `JobContext` / 幂等键 / lease 的写库路径。
结论：**现有 scheduler 无持久化任务上下文**，进程重启即丢失重试身份。

## 5. CLI 退出码现状

`M675_EXIT_CODES` 只出现在两个脚本：

- `scripts/backtest_patterns.py:3036`
- `scripts/backtest_trend_engine.py:1330`

其余 123 个脚本保持 legacy `SystemExit(main())` 语义。
`scripts/m675_cli_inventory.py` 通过源码字符串判断 `exit_contract`，属静态盘点，
不等于运行时接入。

## 6. Artifact 签名与防重放

`artifact_manifest.py` 已具备：

- `SCHEMA_VERSION = "m675-manifest-1"`，兼容 `m674-manifest-1`；
- `SIGNATURE_SHA256` / `SIGNATURE_HMAC` 两种算法；
- `write_artifact(..., signing_key=..., key_id=...)` 原子写 + 路径写锁；
- `verify_artifact(..., signing_key=..., expected_key_id=...)`。

**缺失**：

- 无 `KeyProvider`：密钥由调用方临时传入，无 key_id → key 的解析、状态、有效期；
- 无 rotation / revocation 语义；
- 无本地 replay ledger：同一文件重复 verify 永远成功；
- `verify_artifact` 不检查 `key_id` 是否指向已撤销密钥。

## 7. 状态注册表

`status_codes.STATUS_REGISTRY` = **15** 个登记状态：
`PASS`、`PARTIAL`、`NON_PIT_EXPLORATORY`、`IN_COVERAGE`、`PRICE_DOMAIN_UNKNOWN`、
`PRICE_DOMAIN_UNAVAILABLE`、`PIT_UNVERIFIED`、`NOT_BACKTEST_ELIGIBLE`、
`OUTSIDE_COVERAGE`、`NO_COVERAGE_DATA`、`CACHE_IDENTITY_INCOMPLETE`、
`DATA_REVISION_UNKNOWN`、`VOLUME_MISSING`、`AMOUNT_MISSING`、`DATA_QUALITY_INVALID`。

`STATUS_CATEGORIES` = **17** 键 = 上述 15 + `AUTHORIZATION_REQUIRED` + `PARAMETER_ERROR`
（后两者只有分类，没有 registry 条目）。

结论：15 与 17 不是同一层集合，**不应强行对齐数字**；但当前分类键可以是
未登记状态（`category_for` 对未知键返回 DATA_GAP），存在“授权/参数错误被降级为
数据缺口”的口子，需要 B10 统一。

## 8. 模型与数据边界

- M6.7.5 五个提交线性、`087d709` 只改最终报告（`git show --stat` 已核）；
- 工作区仅有 2 个既有遗留文件；
- 四库与 M6.4 staging before 哈希一致（见 B0）。

## 9. 与报告的差异清单

| # | 报告表述 | 源码事实 | 影响 |
| --- | --- | --- | --- |
| 1 | “156 端点 shadow validation” | 仅测试内构造调用，无路由接线 | 运行时覆盖率 = 0 |
| 2 | “Gateway 已实现 policy” | 正确，但无消费方 | 不产生实际拦截/诊断 |
| 3 | “cache identity 已实现” | 正确，但零迁移 | 现有缓存无版本安全 |
| 4 | “scheduler 契约完成” | 正确，但无持久化 | 重启丢失上下文 |
| 5 | “CLI 退出码映射” | 仅 2 个 opt-in | 123 个脚本仍 legacy |
| 6 | “HMAC 可选” | 正确，无 key 管理 | 无法防有写权限伪造 |
| 7 | “重放限制已记录” | 正确，无 ledger | 旧文件可无限重放 |
| 8 | “15 状态 / 17 分类” | 正确，两层混用 | 授权/参数错误可能降级 |

## 10. B1 结论

M6.7.5 的契约层质量可用，本轮**不需要重写**这些模块，只需：

1. 建立运行时消费方（B5 shadow、B6 cache、B3 persistence、B8 CLI、B9 key/ledger）；
2. 补齐 fail-closed 的运行时路径（revision 缺失、schema mismatch、unknown key）；
3. 保持默认关闭与公开行为不变。

明细见 `01-m675-claims-vs-source.csv` 与 `01-m676-risk-register.csv`。
