# M6.7.4 开发与运维手册（Runbook）

## 1. 正式研究入口调用规范

```python
from app.services.trend_engine.pit_guard import ResearchMode
from app.services import research_backtest as rb

result = rb.run_signals(
    session,
    signals,
    strategy="...",
    research_mode=ResearchMode.STRICT_PIT,
    as_of_date="2026-09-30",
    known_at="2026-10-01",
    status_quality="VERIFIED",           # 来自历史状态源
    universe_decision=decision,          # 可选
)
rb.require_formal_backtest(result)       # 写正式报告前必须调用
```

- `STRICT_PIT` 不合格 → `NotBacktestEligible`，在读取行情前阻断；
- 任何外部 eligibility 都只做交叉核验，**内部重算永远优先**；
- `formal_report_allowed=False` 的产物不得写入正式目录。

## 2. exploratory-only 运行规范

```python
result = rb.run_signals(session, signals, strategy="...")  # 默认 NON_PIT_EXPLORATORY
```

- 结果带 `research_mode=NON_PIT_EXPLORATORY` 与 `formal_report_allowed=False`；
- 报告/CSV 必须标注「非 PIT、探索性」；
- 不得把探索结果混入正式统计或对外结论。

## 3. Research Artifact Manifest

```python
from app.services.trend_engine import artifact_manifest as am
manifest = am.build_manifest(...)
am.write_artifact(path, payload, manifest, formal=False)
```

- 正式产物 `formal=True`：缺身份、未准入、质量非 PASS → 拒绝；
- 缺字段写 `UNKNOWN` 并填 `unknown_reasons`；
- 侧车 `<artifact>.manifest.json` 与产物哈希绑定；
- 不得写入绝对路径；旧报告不补造 manifest。

## 4. 42 个缓存身份与 N/A 防回归

- 最终清单：`reports/trend_engine/m674/05-cache-42-sites-final-audit.csv`
  （6 WIRED / 1 PARTIAL / 15 N/A / 20 CONST）；
- N/A 文件禁止导入研究栈；新增行情依赖会让
  `tests/test_m674_cache_regression_guards.py` 失败；
- 体检缓存只做展示，禁止用于选股/打分/回测；
- 改动缓存键必须同时更新该 CSV 与测试。

## 5. volume / amount mask 消费规范

```python
from app.services.patterns import volume_series, volume_at, quantity_status
series = volume_series(bars)   # 缺失位置 NaN；mask 缺失 → 全 NaN
reading = volume_at(bars, i)   # value is None 表示缺失，绝不是 0
```

- 新代码禁止直接读 `bars.volume/amount`；
- 量额依赖指标在缺失时返回不可用；
- 纯价格指标可继续，但报告要带 `quantity_status`；
- 导出缺失值用 `null`，不得渲染成 0。

## 6. 价格域工厂与证据门槛

- 只用 `adjustment_evidence.build_verified_signal_bar` 构造正式复权价；
- 必须提供方向、基准日、算法/版本、公司行为覆盖 COMPLETE、known_at、
  provider/dataset/revision；
- `SYNTHETIC_RETURN_CHAIN` 永不升级；RAW 不得伪装复权；执行价只用 raw；
- 当前没有真实因子 → 生产环境不会产出 VERIFIED 对象，这是预期行为。

## 7. data_revision：disposable DB 与未来安装

- 安装预检（只读）：
  `python reports/trend_engine/m674/08-data-revision-preflight.py --db <db> --json`
- 只允许 disposable / 经批准的隔离库；四个原始库与 staging 一律拒绝；
- 安装/回滚 SQL 见 `08-data-revision-install-proposal.sql` /
  `08-data-revision-rollback.sql`；
- 详细步骤见 `08-data-revision-install-runbook.md`。

## 8. PIT / Universe provider protocol

- 新数据源实现 `ProviderAdapter`；
- 必须声明 `capabilities()`、覆盖期、授权（purpose/dataset/storage）与预算；
- `effective_from` 与 `known_at` 分离，公告不得回填；
- fixture 只能得到 `FIXTURE`，不得让 Gate PASS；
- 原始 payload 默认不落盘。

## 9. 质量状态与故障排查

- 用 `status_codes.describe_status` / `category_for` / `exit_code_for`；
- 分类：OK / 数据缺口 / 完整性失败 / 需授权 / 参数错误 / 可重试暂时故障；
- 诊断摘要用 `diagnostic_summary`，不输出路径/token/原始数据；
- 未登记状态按数据缺口处理，绝不当作成功。

## 10. 数据源授权前系统运行限制

- 不得调用真实供应商；
- 不得把 fixture/合成数据写成真实 PIT 或复权证据；
- G3 / G9-PRICE / G9-PIT 保持冻结；
- Model A/B/A+B 不得解冻，不申请 M7。

## 11. 数据版本变化后的缓存失效

- revision 变化 → `build_guarded_feature_key` 自动变化；
- identity 不可用 → no-cache（不写不读）；
- 安装/回滚 revision 后必须重启进程清空进程内缓存；
- 禁止用 mtime / MAX(trade_date) / data_version 代替 revision。

## 12. 备份恢复与 revision 一致性

- 备份：`sqlite3 db ".backup 'db.bak'"`（WAL 模式同样适用）；
- 恢复后：`PRAGMA integrity_check`、revision 单调性、文件身份变化；
- 不同文件的 revision 不得混用；
- 备份早于安装 → 恢复后重新安装并重建基线。
