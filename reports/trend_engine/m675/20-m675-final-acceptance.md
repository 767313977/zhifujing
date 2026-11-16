# M6.7.5 最终验收报告

- 状态：**M675_ENGINEERING_ACCEPTED_PENDING_DATA_AND_API_AUTHORIZATION**
- 日期：2026-11-16
- 分支：`feat/trend-engine-m675-api-history-boundary-and-release-readiness`

## 1. M6.7.4 基线

| 项 | 完整 SHA |
| --- | --- |
| M6.7.4 代码提交 | `ae9f7a8eb7ed4231192a1c3b8235b31a71e93b18` |
| M6.7.4 验收报告提交 / 最终 HEAD | `10b5f9d65272eb2502028063a58c763d57f0e944` |
| M6.7 冻结基线 | `7c5e570f163ce1c389b27fd3694a7b556ea989ec` |

`git show --stat 10b5f9d` 确认验收报告位于该提交。

## 2. 新分支与最终 HEAD

| 项 | 值 |
| --- | --- |
| 分支 | 自 `10b5f9d` 创建 |
| 代码提交 | 见第 23 节（多个线性提交） |
| 最终 HEAD | 本报告所在提交（未 push） |

## 3. B0–B20 状态

| 批次 | 状态 |
| --- | --- |
| B0 基线/分支/哈希 | 完成 |
| B1 M6.7.4 独立复核 | 完成（10 项差异台账） |
| B2 API 端点盘点 | 完成（156 / 50） |
| B3 时间/PIT 语义 | 完成 |
| B4 Historical Read Gateway | 完成 |
| B5 API shadow validation | 完成（156 全端点） |
| B6 API 缓存身份 | 完成 |
| B7 体检缓存 | 完成（A-lite） |
| B8 15 N/A CI | 完成 |
| B9 CLI 退出码 | 完成（契约 + opt-in） |
| B10 Scheduler 语义 | 完成（契约，未接线） |
| B11 Artifact 签名 | 完成（HMAC/原子写/攻击测试） |
| B12 data_revision | 完成（预检加固 + 恢复演练） |
| B13 数据授权包 | 完成（只生成） |
| B14 API 兼容性评估 | 完成（A+E 推荐） |
| B15 状态传播 | 完成 |
| B16 安全/并发/性能 | 完成 |
| B17 全量回归/模型不变性 | 完成 |
| B18 文档 | 完成 |
| B19 独立复核 | 完成 |
| B20 数据保护/提交 | 完成 |

## 4. API 端点实际数量

- **156** 个端点（AST 路由注册表）；
- 历史日期参数 **50** 个；
- `CURRENT_SNAPSHOT_ONLY` **106** 个；
- `HISTORICAL_PIT_DISPLAY` **0**；
- `FORMAL_RESEARCH` **0**；
- `UNKNOWN_UNVERIFIED` **0**；
- 证据级别：149 direct/one-hop，7 module fallback，0 unknown。

## 5. 31 个历史展示端点分类变化

M6.7.4 的 31 是**漏计**：本轮多出 19 个（sector 12、limit 5、market 2 等）。
全部 50 个仍为 `HISTORICAL_RAW_DISPLAY`，没有新增 PIT。

## 6. Gateway 与绕过测试

- `historical_read_gateway`：6 种 query_mode + policy decision；
- 当前未接线 API（shadow only），因此不存在绕过；
- 11 项测试覆盖：当前快照传历史日期、raw 无 as_of、PIT 缺字段、
  known_at > as_of、空时区、未知 mode/endpoint、正式研究无 eligibility。

## 7. PIT 时间语义

`time_semantics.py`：effective/announced/known/ingested/as_of 分离；naive 拒绝；
known<announced 拒绝；区间双闭；未来因子拒绝；无 known_at → `PIT_UNVERIFIED`。

## 8. API shadow validation

156 个端点全部输出 mode/status/allowed/pit/formal/diagnostics；
全部 `response_changed=False`、`formal_report_allowed=False`。

## 9. API cache identity

`HistoricalApiCacheIdentity` 覆盖 11 维；参数顺序无关；revision/PIT/价格域/时区
变化均换键；PIT 模式禁止 `NO_REVISION`；schema 不匹配 fail closed。

## 10. 体检缓存最终决策

A-lite：revision 可用 → 键含 revision；不可用 → **禁用跨请求缓存**（请求内复用）。
当前四个原始库无 revision，因此生产实际关闭跨请求缓存。10 项测试。

## 11. 15 个 N/A CI 约束

15/15 通过：文件/符号存在、import 干净、作用域无研究依赖、包装函数检查、
无 getattr、负向注入可检测、CI 执行 pytest + ruff。

## 12. CLI inventory 与退出码

- 125 个脚本、91 个 argparse、120 个有 main；
- 退出码 0/2/3/4/5/6 按任务书重映射；
- 两个正式 backtest CLI 提供 opt-in `M675_EXIT_CODES=1`；
- Windows 子进程退出码传递测试通过；
- 未批量改造其余 CLI（兼容性风险）。

## 13. Scheduler 时间语义

提供 JobContext / 幂等键 / 重试保留上下文 / DST 检测；
**未修改生产调度**；现有 scheduler 仍缺持久化任务上下文 → GAP。

## 14. Artifact 签名威胁模型

12+ 攻击场景：内容/字段/替换/旧套新/删除/损坏/schema/key_id/symlink/
traversal/中断/重放。新增可选 HMAC、schema 版本、key_id、原子写、路径写锁。
重放与无密钥伪造限制已明确记录。

## 15. data_revision 预检与恢复

- 预检加固：symlink/硬链接/URI/traversal/schema 指纹/复制伪装/env 覆盖；
- disposable 演练 15 步全通过；
- 未在四个原始库或 staging 安装；
- 安装 SQL/rollback/审批包只生成，未执行。

## 16. G3/G9 数据授权审批包

`13-*` 四份文件：能力矩阵、最小规格、供应商问卷草稿、用户决定表；
明确个人/商业许可、再分发、payload 持久化、预算、PIT 验证与 fallback。

## 17. API 兼容性决策

推荐 **A + E**：保持现有行为 + 内部 shadow + 文档禁止正式研究；
B/C/D 均需用户批准。未执行任何公开行为变化。

## 18. 状态传播与可观测性

15 个登记状态 + 17 个分类字符串 + 6 类故障 + NOT_ELIGIBLE；
`diagnostic_id` 支持链路关联；诊断摘要无路径/token；未知状态永不 0。

## 19. 安全、并发、性能与全量测试

| 项 | 结果 |
| --- | --- |
| M6.7.5 定向 | 112 passed |
| 全量 | **2427 passed, 4 skipped**（409.82s） |
| Ruff | **All checks passed** |
| mypy | **NOT_RUN** |
| 安全/并发/性能 | 9 项通过；性能 BASELINE_UNAVAILABLE |

## 20. 模型不变性

11 个模型/交易规则文件 SHA256 与 `ae9f7a8` 完全一致；
仅两个 CLI 脚本有非公式改动（slice_bars 元数据 + 退出码钩子）。

## 21. 四个原始库与 staging 哈希

- 四库 before/after：`unchanged=true`；
- M6.4 staging：**16/16 unchanged**；
- 见 `00-protected-hashes-before.json` / `19-protected-hashes-after.json`。

## 22. 供应商/生产/migration 计数

| 项 | 次数 |
| --- | --- |
| 真实供应商请求 | 0 |
| 费用 | 0 |
| 生产连接/写入 | 0 |
| 现有研究库 migration | 0 |
| data_revision 现有库安装 | 0 |
| push/PR/merge/Tag/deploy | 0 |

## 23. 本地提交

| 提交 | 内容 |
| --- | --- |
| `5780adb` | `feat(m675): add historical API query policy and gateway`（B0–B6） |
| `c503ae3` | `feat(m675): harden cache revision, scheduler and CLI exit contracts`（B7–B11、B15） |
| `1af3c40` | `test(m675): add API security and recovery coverage`（B12、B16、B17） |
| `1c912d3` | `docs(m675): add authorization and operations runbooks`（B13、B14、B18、B19） |
| 本报告提交 | `docs(m675): record final acceptance`（B20） |

未 amend/rebase/reset；未 push。两个既有遗留文件保留未提交。

## 24. 未解决 P0/P1/P2

| 级别 | 项 |
| --- | --- |
| P0 | 无 |
| P1 | 无真实复权因子；无历史 ST/退市/停牌源；无历史 universe/成分；API 历史展示未接 PIT；scheduler 未持久化任务上下文；API 展示缓存未迁移新身份 |
| P2 | artifact 无密钥模式不能抗伪造、旧文件可重放；CLI 仅两个接入退出码；15 N/A 依赖静态约束；status registry 15 vs 分类 17 |

## 25. 需要用户明确批准

1. 审查本地提交（不 push）；
2. 授权历史状态源、历史成分、复权因子/公司行为（G3/G9）；
3. 批准在隔离库安装 data_revision；
4. 批准 API 兼容性变更（B/C/D）或维持 A+E；
5. 批准 CLI 退出码批量接入；
6. 批准生产 HMAC 密钥管理与 artifact 重放账本；
7. G3/G9 继续冻结；Model A/B/A+B 继续冻结；不申请 M7。

**日期参数 ≠ PIT；shadow 通过 ≠ API 已 PIT 化；缓存身份完善 ≠ 数据真实；
disposable DB 通过 ≠ 现有库已安装；审批包完成 ≠ 供应商已授权；
CLI 退出码统一 ≠ 外部调用方已兼容；FakeProvider ≠ G3/G9 PASS。**
