# M6.7.5 B9：CLI 退出码迁移

实现：`backend/app/services/trend_engine/cli_contract.py`
盘点：`09-cli-inventory.csv`（125 个脚本）
测试：`tests/test_m675_cli_exit_codes.py`（9 项）

## 1. 盘点结果

| 项 | 数量 |
| --- | --- |
| `scripts/*.py` 总数 | 125 |
| 使用 argparse | 91 |
| 有 `main()` | 120 |
| 含 `__main__` 入口 | 绝大多数 |
| 研究准入守卫 | 2（两个正式 backtest CLI） |
| 已接入退出码契约 | 2（opt-in） |

## 2. 契约（任务书 §14.2）

| code | 含义 |
| --- | --- |
| 0 | 成功 |
| 2 | 参数错误 |
| 3 | 数据缺口 / 覆盖不足 / 可重试暂时故障 |
| 4 | 准入拒绝（PIT / universe / 研究资格） |
| 5 | 授权不足 |
| 6 | 数据完整性 / 内部质量错误 |

## 3. 与 M6.7.4 的冲突与迁移

M6.7.4 内部映射为 2=数据缺口、3=完整性、4=授权、5=可重试、6=参数。
本轮按任务书重映射：

- 更新 `status_codes.EXIT_CODES` 与新增 `CATEGORY_NOT_ELIGIBLE`；
- 更新 m674 状态测试的期望值（契约变更，不是弱化断言）；
- 记录迁移说明（本文件）。

由于旧映射**从未接入任何 CLI**，实际外部行为无变化。

## 4. 接入方式（兼容）

两个正式 backtest CLI 在 `__main__` 增加 opt-in：

```python
if os.environ.get("M675_EXIT_CODES") == "1":
    raise SystemExit(run_cli(main))
raise SystemExit(main())   # 旧行为
```

- 默认行为不变；
- 打开开关后：参数错误 2（argparse 原生）、准入拒绝 4、授权 5、完整性 6、
  数据缺口 3；
- `run_cli` 返回 typed 结果，不强制退出宿主进程（供测试/内部调用）；
- Windows 子进程退出码传递已用 `subprocess` 实测（5 → 5）。

## 5. 未做

- 未批量改造 125 个脚本（会改变外部脚本行为）；
- 未改部署调度配置；
- 其余脚本迁移到 `run_cli` 需要逐个兼容性评审。
