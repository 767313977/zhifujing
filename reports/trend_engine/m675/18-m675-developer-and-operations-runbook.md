# M6.7.5 开发与运维手册

## 1. API 端点分类与历史查询边界

- 156 个端点：50 `HISTORICAL_RAW_DISPLAY`、106 `CURRENT_SNAPSHOT_ONLY`；
- 历史展示**不是** PIT；不得用于正式研究结论；
- 分类清单：`reports/trend_engine/m675/02-api-route-inventory.csv`。

## 2. HistoricalReadContext / Gateway

```python
from app.services.trend_engine.historical_read_gateway import (
    HistoricalReadContext, QueryMode, evaluate_policy,
)
decision = evaluate_policy(HistoricalReadContext(...))
```

- 当前为 shadow，不改变 API 响应；
- `CURRENT_SNAPSHOT_ONLY` + 历史日期 → `HISTORICAL_QUERY_UNSUPPORTED`；
- `HISTORICAL_PIT_DISPLAY` 缺 known_at/revision/价格域/PIT → BLOCKED；
- 未注册 endpoint → `UNKNOWN_UNVERIFIED`。

## 3. 时间语义

- `effective_at` / `announced_at` / `known_at` / `ingested_at` / `as_of` 必须分离；
- `known_at >= announced_at`；`ingested_at >= known_at`；
- 无 known_at → `PIT_UNVERIFIED`；
- 所有 datetime 带时区；区间双闭。

## 4. API 缓存身份

- `HistoricalApiCacheIdentity`：endpoint + mode + as_of + known_at + revision +
  price domain + PIT + universe + params + timezone + schema；
- PIT 模式不允许 `NO_REVISION`；
- 展示缓存（patterns/anomaly/auction/etf/market/admin）不得作为研究输入。

## 5. 体检缓存

- revision 可用 → `code|...|revision` 跨请求缓存；
- revision 不可用 → 跳过跨请求缓存（请求内复用）；
- 缓存值损坏 → 删除并 miss；
- `trap.base_check` 只允许 `api/stock.py` 调用。

## 6. 15 个 N/A 静态约束

- 清单：`reports/trend_engine/m674/05-cache-42-sites-final-audit.csv`；
- 测试：`tests/test_m675_cache_na_ci_guards.py`（CI 会跑）；
- 新增行情依赖 → 测试失败，不允许静默漏检。

## 7. CLI 退出码契约

```
0 成功 / 2 参数 / 3 数据缺口 / 4 准入拒绝 / 5 授权 / 6 完整性
```

- `cli_contract.run_cli` 返回 typed code；
- 两个正式 backtest CLI 通过 `M675_EXIT_CODES=1` 启用；
- 默认行为不变。

## 8. Scheduler 重试/补跑/交易日历

- 重试必须保留 target_date/revision/calendar_version/known_at；
- 幂等键含 job_type/target_date/revision/calendar/params；
- 补跑无 PIT → `PIT_UNVERIFIED`；
- DST 歧义/不存在显式标记。

## 9. Artifact manifest 与签名

- schema `m675-manifest-1`，18 必填字段；
- 默认 SHA256（完整性）；生产建议 HMAC-SHA256 + 外部密钥；
- `verify_artifact` 检查内容/路径/签名/schema/key_id；
- 重放需外部 artifact_id 账本。

## 10. data_revision 安装前预检

```
python reports/trend_engine/m674/08-data-revision-preflight.py --db <path> --json
```

- 拒绝四库、staging、symlink/硬链接、URI、复制伪装、未标记库；
- 只读，不创建文件；
- 退出码 0 ready / 2 未就绪 / 3 拒绝。

## 11. Disposable DB 备份恢复

- 见 `12-disposable-db-restore-drill.md`；
- 备份含 `-wal/-shm`；恢复后校验 revision 与指纹；
- 禁止把不同文件的 revision 混用。

## 12. G3/G9 数据源授权

- 见 `13-*`；
- 未获批准前保持 UNKNOWN/UNVERIFIED；
- 个人许可 ≠ 商业许可；再分发/镜像需单独条款。

## 13. API 兼容性决策

- 当前推荐 A+E：保持行为 + shadow + 文档禁止正式研究；
- B/C/D 均需用户批准（见 `14-*`）。

## 14. 状态码与故障排查

- `status_codes.describe_status/category_for/exit_code_for`；
- `diagnostic_summary` + `diagnostic_id`；
- 未登记状态按数据缺口处理，绝不 0。

## 15. 从 API 展示进入正式研究

**不允许直接进入。** 正式研究必须：
1. 通过 `research_backtest.run_signals(STRICT_PIT, ...)` 服务级准入；
2. 提供 as_of / known_at / 历史状态源 / universe；
3. 产物带 eligible manifest；
否则只能作为 `HISTORICAL_RAW_DISPLAY` 或 `EXPLORATORY_ONLY`。
