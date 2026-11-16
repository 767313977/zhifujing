# M6.7.4 B3：研究报告与结果文件血缘封口

## 1. 目标

让每份正式研究产物都能自证「谁、用什么数据、在什么时点、以什么准入结论」生成；
正式目录拒绝无身份/未准入的产物，探索产物也带 manifest 但明确 `EXPLORATORY_ONLY`。

## 2. 实现

新增 `backend/app/services/trend_engine/artifact_manifest.py`：

| 能力 | 函数 |
| --- | --- |
| 构造（缺字段显式 UNKNOWN + 原因） | `build_manifest(...)` |
| 参数/产物/manifest 哈希 | `params_hash` / `payload_hash` / `manifest_hash` |
| 结构校验（不抛异常） | `validate_manifest(...)` |
| 正式门禁（抛异常） | `require_formal_manifest(...)` |
| 产物 + 侧车写入 | `write_artifact(path, payload, manifest, formal=...)` |

字段覆盖任务书要求：`artifact_id / created_at / code_sha / branch / data_revision /
db_identity / dataset_ids / provider_ids / price_domain / price_series_metadata /
pit_policy_version / research_mode / as_of_date / known_at / universe_revision /
coverage_window / algorithm_version / params_hash / eligibility_result / quality_status /
formal_report_allowed`。

## 3. 门禁规则

1. 任何产物缺必填字段 → `validate_manifest` 非法；`write_artifact` 直接抛
   `ManifestError`（**不静默跳过**）。
2. `formal=True`：
   - `formal_report_allowed` 必须为真；
   - `data_revision / db_identity / price_domain / params_hash` 不得是 UNKNOWN；
   - `price_series_metadata / universe_revision / coverage_window / pit_policy_version`
     必须存在；
   - `eligibility_result.formal_report_allowed` 必须为真；
   - `quality_status` 必须是 `PASS`。
3. 允许 UNKNOWN 的字段（data_revision / db_identity / price_domain / as_of_date /
   known_at / universe_revision / coverage_window）必须在 `unknown_reasons` 写明原因。
4. `db_identity` 或任意字段出现绝对路径（`C:\`、`/`、`\\`）→ 直接拒绝，防止泄露个人路径。
5. 侧车 manifest 与产物通过 SHA256 稳定关联；篡改任一字段 → `MANIFEST_SIGNATURE_MISMATCH`。
6. 旧报告读取兼容：manifest 是**新增侧车文件**，不改变旧 JSON 结构；旧产物缺 metadata
   时不会自动补造，只能重新生成并重新记录。

## 4. Schema

`03-artifact-manifest-schema.json`（JSON Schema draft 2020-12）与上述规则一一对应：
正式分支用 `if/then` 强制完整身份与 `quality_status=PASS`；`not/anyOf` 拒绝绝对路径。

## 5. 测试

`tests/test_m674_artifact_manifest.py`（10 项）：

- 默认值显式 UNKNOWN；
- 探索 manifest（带原因）合法、`formal_report_allowed=False`；
- 正式完整 manifest 合法；
- 正式缺 revision/库指纹 → 拒绝；
- 正式但 eligibility 未准入 → 拒绝；
- 绝对路径 → 拒绝；
- 正式写入被阻断且不留下任何文件；
- 探索写入生成侧车、哈希与内容一致；
- manifest 哈希确定性 + 参数敏感；
- 侧车被篡改 → 签名不匹配。

## 6. 产物盘点（覆盖范围）

| 产物类型 | 现状 | 本轮处置 |
| --- | --- | --- |
| backtest JSON（`m6_summary.json` 等） | 已有 eligibility 字段，无 manifest | 新代码可调用 `write_artifact` 生成侧车 |
| research CSV / factor IC / walk-forward / bootstrap | 脚本直写 CSV/JSON | 迁移策略：先写侧车，不改变 CSV 列 |
| 选股快照 / 任务结果 | 调度侧输出 | 仍为 `N/A_CURRENT_ONLY`，不产正式历史研究 |
| 趋势引擎报告（`m6_report.md`） | 有 eligibility | 正式门禁由 `require_formal_manifest` 统一 |

**未做的事**：不批量重写历史产物，不给旧报告伪造 manifest；正式目录的接入点留给
后续真实数据就绪后再启用（当前没有 eligible 的正式研究）。
