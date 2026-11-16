# M6.7.5 B1：M6.7.4 独立复核与差异台账

复核方式：直接读取当前源码、运行只读校验脚本、对照 M6.7.4 报告原文。
未修改任何历史报告或证据。

## 1. 复核结论（与 M6.7.4 报告一致的部分）

| 项 | 现场证据 | 结论 |
| --- | --- | --- |
| `run_signals` 内部重算准入 | `resolve_research_eligibility(...)` 后 `require_backtest_eligible` | 一致 |
| 外部 eligibility 只做交叉核验 | policy/stale/claim/context 四类冲突 | 一致 |
| strict 在读行情前阻断 | 守卫位于 `load_matrix` 之前 | 一致 |
| manifest 必填字段 | `len(REQUIRED_FIELDS) == 18` | 一致 |
| 绝对路径拒绝 | `_ABS_PATH` + `_contains_abs_path` | 一致 |
| 42 缓存计数 | CSV 实测 6/1/15/20 | 一致 |
| 体检缓存仅展示 | `trap.base_check` 仅在 `api/stock.py` | 一致 |
| 量额访问器 | patterns 无绕过 accessor 的直接读取 | 一致 |
| data_revision 18 项演练 | 测试文件 18 个编号用例 + 6 项预检 | 一致 |
| Provider 无网络 | 模块无 requests/httpx/urllib/socket | 一致 |
| 四库/staging 哈希 | before 全部 unchanged、16/16 | 一致 |

## 2. 差异台账

| 编号 | M6.7.4 报告说法 | 当前源码事实 | 复现命令 | 风险 | 本轮处置 |
| --- | --- | --- | --- | --- | --- |
| D-01 | 「质量状态 17 个」 | `STATUS_REGISTRY` 实际 **15** 个；`STATUS_CATEGORIES` 有 17 个键（多出 AUTHORIZATION_REQUIRED / PARAMETER_ERROR，仅分类未登记） | `python -c "from app.services.trend_engine import status_codes as s; print(len(s.STATUS_REGISTRY), len(s.STATUS_CATEGORIES))"` | P2 | B15 统一登记或明确「分类专用状态」 |
| D-02 | 退出码 0/2/3/4/5/6（未写语义） | 实际映射：2=数据缺口、3=完整性、4=授权、5=可重试、6=参数；与 M6.7.5 §14.2 要求（2=参数、3=数据缺口、4=准入、5=授权、6=完整性）**冲突** | 读 `status_codes.EXIT_CODES` | P1 | B9 按任务书重映射并更新测试/迁移说明 |
| D-03 | 「31 个 DISPLAY_HISTORICAL 端点」 | 该数字来自 M6.7.4 AST 快照；当前路由注册表需重新枚举 | B2 脚本 | P2 | B2 全量重盘，不硬编码 31 |
| D-04 | 「侧车签名防篡改」 | 实际是**无密钥 SHA-256**（`manifest_signature = sha256(canonical)`），能发现意外损坏/简单篡改，但任何人有写权限即可重算，**不是**密钥认证 | 读 `artifact_manifest.py` L122-L128 | P1 | B11 威胁建模，增加可选 HMAC 与原子写/路径防护 |
| D-05 | 「全量 2315 passed」 | 当前分支与 M6.7.4 HEAD 同源，代码未变；本轮开始时未重跑 | pytest | P3 | B17 重跑 |
| D-06 | 「测试 125 项 m674」 | 实测 `-k m674` 为 125 项 | pytest | P3 | 一致 |
| D-07 | 「18 项故障注入」 | 文件内 18 个编号 + 6 个预检 = 24 项 | pytest | P3 | 一致 |
| D-08 | 缓存符号/行号 | 行号会随改动漂移，符号存在性测试已覆盖 | B5 测试 | P3 | 保持符号级校验 |
| D-09 | API 历史端点「无 PIT」 | 确认 31 个端点均无 known_at/revision/PIT；但需证实是否有端点实际读取 current snapshot 而非历史行 | B2/B5 追踪 | P1 | B2 调用链追踪 + B5 shadow |
| D-10 | 「data_revision 未安装」 | `data_revision.status` 在四个原始库均返回不可用；未发现安装痕迹 | 只读查询 | P1 | B12 最终预检与演练 |

## 3. 关键行为复核

1. `run_signals` 的所有返回路径（无信号/空矩阵/正常）都携带
   `research_mode` / `research_eligibility` / `formal_report_allowed`。
2. `pit_guard` 有 `policy_version`、`evaluated_at`、`is_stale(3600s)`；
   `resolve_research_eligibility` 对 policy 不一致、过期、claim 冲突、上下文不一致均降级。
3. `artifact_manifest.write_artifact` 先写侧车再写产物，产物写失败会删除侧车；
   但**未使用原子 rename**，并发/中断场景需 B11 加固。
4. `data_revision.status` 对缺行/损坏行返回 `unverifiable`（fail closed）。
5. `provider_protocol` 预算在调用前检查；fixture 的质量状态固定 `FIXTURE`。
6. 两个正式 backtest CLI 的守卫位置仍早于数据读取。

## 4. 结论

M6.7.4 的核心工程声明成立；发现 **1 个 P1 契约冲突（退出码语义）**、
**1 个 P1 安全表述过强（无密钥签名）**、**1 个 P2 计数口径**、
**1 个 P2 端点数字需重盘**。其余为行号/测试数量级差异，不影响结论。
