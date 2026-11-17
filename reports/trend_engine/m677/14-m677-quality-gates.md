# M6.7.7 B14：质量门禁

- 脚本：`scripts/m677_quality_gates.py`
- 输出：`14-ci-gate-matrix.csv`（12 项，**全部 PASS**）
- 不修改 CI 配置；可手动/定时运行

## 1. 门禁矩阵

| 门禁 | 检查 | 当前 |
| --- | --- | --- |
| `static_runtime_parity` | 静态 AST 路由 == 运行时路由 | 160/160 PASS |
| `no_unregistered_route` | runtime-only 以外的未知路由 | 0 PASS |
| `no_unknown_classification` | 所有路由有分类 | 0 unknown PASS |
| `shadow_default_off` | 空 env 关闭 | PASS |
| `no_enforcement` | 无 `require_read_allowed` | PASS |
| `model_files_unchanged` | 13 个模型/规则文件 vs M6.7.6 | PASS |
| `production_scheduler_unchanged` | `jobs/scheduler.py` 无 diff | PASS |
| `cli_allowlist_guard` | 4 个 opt-in 脚本 | PASS |
| `key_provider_secret_repr_hidden` | secret `repr=False` | PASS |
| `protected_hash_baseline_present` | 4 DB + 16 staging before | PASS |
| `performance_marked` | 性能结果标注 STABLE/INCONCLUSIVE | 9/3 PASS |
| `no_production_artifact_paths` | 无生产 ledger 路径 | PASS |

## 2. 覆盖的其他门禁（在测试中）

| 类别 | 覆盖 |
| --- | --- |
| 数据保护 | `disposable_guard` + conftest 临时库 + before/after 哈希 |
| API | response 相等、shadow 默认关、cache identity drift、PIT 拒绝 |
| Scheduler | 多进程 claim 唯一、幂等、终态、恢复 |
| Artifact | key_id/rotation/revocation/replay/chain |
| CLI/Status | allowlist、legacy 不变、unknown 拒绝、PowerShell/CMD |
| Performance | 只对 STABLE 提案 warning，INCONCLUSIVE 不入硬门槛 |

## 3. 使用

```bash
python scripts/m677_quality_gates.py    # 退出码非 0 表示有 FAIL
```

## 4. 限制

- 门禁只覆盖本地静态/运行时检查，不验证生产部署；
- 性能门禁本轮仅为提案（未接入 CI）；
- 未接入外部 secret store / 生产 ledger。
