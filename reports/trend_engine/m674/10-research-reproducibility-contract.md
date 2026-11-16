# M6.7.4 B10：研究结果可复现性与确定性

## 1. 固定输入身份

`trend_engine/research_run.py` 的 `RunIdentity` 覆盖：code SHA、branch、params hash、
algorithm version、data revision、DB fingerprint、price domain、PIT policy、
universe revision、as_of / known_at、timezone、calendar version、random seed、runtime。

- 缺失字段保留 `UNKNOWN`，并在 `unknown_reasons` 记录原因；
- `missing_without_reason` 列出「既没值也没原因」的字段（用于审计，不自动补）；
- `manifest_hash` 对身份做 canonical JSON 哈希；
- `result_hash` 对产物做 canonical JSON 哈希（键排序，与插入顺序无关）。

## 2. Replay 规则

| 场景 | 期望 | 实现 |
| --- | --- | --- |
| 相同输入 | manifest/result hash 一致 | `build_run_manifest` + `result_hash` |
| 只改 params | 两个 hash 都变，且可解释 | `compare_runs.changed_fields` |
| 只改 data revision | 缓存键变 | `build_feature_cache_key` |
| 只改 PIT policy | eligibility 重算 | B2 `resolve_research_eligibility` |
| 只改 price domain | 缓存键变 | `build_feature_cache_key` |
| 固定 seed | 可重复 | `require_deterministic(stochastic=True)` |
| 未固定 seed | 拒绝确定性声明 | `DeterminismError` |
| 旧报告缺 metadata | 只标记，不补齐 | `validate_legacy_manifest` |

矩阵：`10-replay-matrix.csv`。

## 3. 测试

`tests/test_m674_research_reproducibility.py`（8 项）覆盖上表全部场景。

## 4. 边界

- 不重写历史报告，不伪造旧报告 manifest；
- `runtime` 只记录 Python 版本/实现，不记录机器名或路径；
- 本模块不执行回测，只定义身份与比较口径。
