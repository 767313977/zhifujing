# M6.7.6 B8：CLI Typed Result 与 Exit Adapter

- 实现：`backend/app/services/trend_engine/cli_contract.py`（新增
  `result_from_legacy_exit` / `run_cli_noargs`）
- 接线：4 个只读内部审计 CLI（`M676_CLI_TYPED_RESULT=1` opt-in）
- 测试：`tests/test_m676_cli_typed_result.py`（16 项）、
  `tests/test_m676_cli_adapter_integration.py`（11 项），合计 **27 passed**
- 清单：`08-cli-full-inventory.csv`（125 个脚本）
- 矩阵：`08-cli-opt-in-migration-matrix.csv`（9 行）

## 1. 全量 inventory

`08-cli-full-inventory.csv` 在 M6.7.5 基础字段上补齐：分类、是否写库/文件、
是否外呼、是否被调度间接使用、typed opt-in、adapter 兼容性。

分类分布（启发式 + 人工确认已知脚本）：

| 分类 | 数量 |
| --- | --- |
| diagnostics_audit | 74 |
| maintenance | 16 |
| development_helper | 12 |
| exploratory_research | 10 |
| data_ingestion | 9 |
| notification | 1 |
| unknown | 3 |
| **合计** | **125** |

3 个 `unknown` 保留原样，不猜（分类只用于治理排序，不改变任何行为）。

## 2. 结果类型与退出码

| 场景 | status | exit |
| --- | --- | --- |
| 成功 | `PASS` | 0 |
| 参数错误 | `PARAMETER_ERROR` | 2 |
| 数据缺口 / 可重试暂时故障 | `NON_RETRYABLE_DATA_GAP` / `RETRYABLE_TRANSIENT` | 3 |
| 准入拒绝 | `NOT_ELIGIBLE` | 4 |
| 授权不足 | `AUTHORIZATION_REQUIRED` | 5 |
| 完整性 / 内部质量 | `DATA_INTEGRITY_FAILURE` / `DATA_QUALITY_INVALID` | 6 |

- 判定**只按异常类型**（`classify_exception`），不做字符串匹配；
- 未登记状态 / 未捕获异常 → 6，绝不返回 0；
- `result_from_legacy_exit(1)` → `DATA_QUALITY_INVALID` / 6（审计不通过）；
- 旧 `main()` 返回 `int` 时仍可原样透传（不改变既有 backtest CLI 行为）。

## 3. Opt-in allowlist

| 脚本 | 类别 | 开关 | 适配器 | 理由 |
| --- | --- | --- | --- | --- |
| `scripts/check_api_contract.py` | diagnostics | `M676_CLI_TYPED_RESULT` | `run_cli_noargs(main)` | 只读，无写库 |
| `scripts/check_dist.py` | diagnostics | 同上 | 同上 | 只读前端产物 |
| `scripts/verify_release_package.py` | diagnostics | 同上 | 同上 | 只读核验发布包 |
| `scripts/prod_readonly_audit.py` | diagnostics | 同上 | 同上 | 只读备份副本 |
| `scripts/backtest_patterns.py` | formal | `M675_EXIT_CODES`（既有） | `run_cli(main)` | 保持不变 |
| `scripts/backtest_trend_engine.py` | formal | `M675_EXIT_CODES`（既有） | `run_cli(main)` | 保持不变 |

拒绝接入：

- `m675_api_inventory.py` / `m675_cli_inventory.py`：运行会重写盘点 CSV；
- `audit_trend_data_m61.py`：写多份报告，调用方未知；
- 其余 119 个脚本保持 legacy，不批量修改默认退出码。

## 4. 代码形状

```python
if __name__ == "__main__":
    import os

    if os.environ.get("M676_CLI_TYPED_RESULT") == "1":
        from app.services.trend_engine.cli_contract import run_cli_noargs

        raise SystemExit(run_cli_noargs(main, context="<script>"))
    raise SystemExit(main())   # legacy 路径逐字保留
```

- Python 内部调用 `run_cli*` 返回 `int`，不调用 `sys.exit` 退出宿主；
- 只有 `__main__` 入口负责 `SystemExit`；
- argparse 的 `--help` / 参数错误通过 `SystemExit` 透传（0 / 2）；
- 成功 JSON 写 stdout，失败 JSON 写 stderr。

## 5. 验证

| 项 | 结果 |
| --- | --- |
| 单元：6 种退出码 | 通过 |
| 单元：异常→类别 | 8 种异常通过 |
| 单元：未捕获异常不为 0 | 通过 |
| 单元：stdout/stderr 分离 | 通过 |
| 子进程：`--help` 0 / 缺参 2 | 通过 |
| 子进程：legacy 1 → typed 6 | 通过（`check_api_contract` 当前仓库存在 1 项既有不一致） |
| PowerShell `$LASTEXITCODE` | 通过 |
| CMD `.bat` `%ERRORLEVEL%` | 通过 |
| legacy 模式无 typed JSON | 通过 |
| Python 内部调用返回 int | 通过 |

## 6. 已知限制

1. 分类为启发式，3 个 unknown 未强行归类；
2. `M675_EXIT_CODES` 与 `M676_CLI_TYPED_RESULT` 互不叠加（不同脚本）；
3. 未对 119 个 legacy 脚本做退出码审计改造（需要外部调用方兼容性评估）；
4. `check_api_contract` 在 M6.7.5 基线上就有 1 项失败，本轮未修改其业务逻辑。
