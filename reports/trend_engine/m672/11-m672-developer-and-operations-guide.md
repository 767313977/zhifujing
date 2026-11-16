# M6.7.2 B11：开发者与运维指南

## 1. 生产价格域接入

```python
from app.services.patterns import build_return_chain_bars
from app.services.trend_engine.price_series import ensure_series_domain
from app.services.trend_engine.pricing import SIGNAL_POLICY

bars = build_return_chain_bars(records, code)
meta = ensure_series_domain(bars, SIGNAL_POLICY)   # 不满足即抛
```

- 新代码只允许调用 `build_return_chain_bars`（旧 `build_bars` 仅兼容）；
- 展示用 `DISPLAY_POLICY`；执行只能用 `execution_close`（RAW）；
- 禁止把合成链声明成 `VERIFIED_QFQ/HFQ`。

## 2. 缓存接线

```python
from app.services.trend_engine.cache_identity import build_guarded_feature_key

key = build_guarded_feature_key(
    session,
    params={"window": 20},
    price_domain="SYNTHETIC_RETURN_CHAIN",
    algorithm_version="research-screen-1",
)
```

- `resolve_db_identity` 读 `data_revision`；未安装 → `CacheIdentityUnavailable` → **no-cache**；
- `UNKNOWN` 域拒绝缓存；
- 进程内缓存已接入身份：形态跟踪、趋势模板、选股池、研究筛选、阶段/超跌、体检。

## 3. PIT / Universe 严格模式

```bash
python scripts/backtest_patterns.py --research-mode strict_pit --as-of 2026-09-30 --known-at 2026-10-01
```

- 无历史状态源 → `PIT_UNVERIFIED`，脚本退出（阻断）；
- `--research-mode current_snapshot` → 不允许正式统计；
- 默认 `non_pit_exploratory` → 可跑，但结果标记 `NON_PIT_EXPLORATORY`；
- universe `unknown` 非空 → 严格回测 `NOT_BACKTEST_ELIGIBLE`。

## 4. 概念/板块覆盖

```python
from app.services.trend_engine.coverage import read_coverage, require_coverage

coverage = read_coverage(session, "stock_concept")
require_coverage(day, coverage)   # 越界抛 OutsideCoverageError
```

实测覆盖：

| 数据集 | 区间 | 交易日 |
| --- | --- | --- |
| `stock_concept` | 2025-03-05 ~ 2026-09-28 | 384 |
| `sector_daily` | 2025-09-08 ~ 2026-09-24 | 255 |
| `sector_member` | 2026-07-03 ~ 2026-09-24 | 60 |

## 5. 错误码 / 质量状态字典

| 状态 | 含义 | 处理 |
| --- | --- | --- |
| `PRICE_DOMAIN_UNKNOWN` | 价格口径未知 | 不得当 RAW；不得缓存 |
| `PRICE_DOMAIN_UNAVAILABLE` | 需要正式复权但不可得 | 拒绝/降级并标记 |
| `SYNTHETIC_CLAIMS_ADJUSTED` | 合成链冒充复权 | 抛错 |
| `MissingBarValue` | OHLC/pct 缺失或非有限 | 抛错，不补 0 |
| `PIT_UNVERIFIED` | 缺 known_at/历史源 | 不进入正式统计 |
| `NOT_BACKTEST_ELIGIBLE` | universe/PIT 不合格 | 阻断 |
| `OUTSIDE_COVERAGE` | 日期越界 | 不返回「无数据」 |
| `CACHE_IDENTITY_INCOMPLETE` / `CacheIdentityError` | 缓存身份缺失 | no-cache |
| `DATA_REVISION_UNKNOWN` | revision 不可读 | no-cache |

## 6. 未授权数据源时的运行手册

1. 保持 `G3/G9` 关闭；
2. `strict_pit` 运行会失败，这是**预期**；
3. 探索模式必须在报告中写明 `NON_PIT_EXPLORATORY`；
4. 不把 fixture 结果写成真实样本；
5. API 不返回 `price_domain`，前端不得自行假设。

## 7. 回滚

- 代码级回滚：`git revert` 对应提交，不触碰数据库；
- 缓存：重启进程即清空；无需迁移；
- 数据 revision 触发器：本阶段未安装；
- 不修改 M6.7/M6.7.1 冻结提交。

## 8. 监控建议

- 日志出现 `MissingBarValue` → 上游过滤被绕过；
- `CacheIdentityUnavailable` → revision 机制不可用（预期或异常）；
- `PIT_UNVERIFIED` 比例 → 研究是否被误用于正式统计；
- `OUTSIDE_COVERAGE` → 报告日期越界。
