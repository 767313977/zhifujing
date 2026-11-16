# M6.7.5 B19：独立复核

复核不依赖各批次结论，重新读取源码、运行定向测试与只读脚本。

## 1. 端点数量

- 当前路由注册表：**156** 个端点；
- 历史日期参数：**50**；
- M6.7.4 的 31 不准确（漏掉 `trade_date`/`day`）；
- 逐项证据：`02-api-route-inventory.csv`，0 个 `evidence_level=UNKNOWN`。

## 2. 调用链与数据源

- 149 个端点可直接追踪模型/一跳 service；
- 7 个退化为同文件模块集合（已标注 `MODULE_FALLBACK`）；
- 每个端点都有表/来源字段；无空证据。

## 3. 历史日期是否真的读历史

- 50/50 的日期参数在函数体中被使用（无静默忽略）；
- 读取的是当前库的历史行，但股票池/名称是当前口径 → 非 PIT；
- 未发现“传日期仍读当前快照”的伪装（日期用于查询过滤）。

## 4. Gateway 绕过

- 当前 API 层**完全没有**引用 gateway（shadow only），因此不存在“绕过 gateway”；
- 未来接线时必须走 `evaluate_policy`；测试会检查 API 层引用。

## 5. PIT 误标

- `HISTORICAL_PIT_DISPLAY` 数量 = 0；
- 50 个历史端点全部 `pit_verified=False`；
- 没有因为“有 date 参数”而标 PIT。

## 6. 缓存污染

- 新 `HistoricalApiCacheIdentity` 覆盖 endpoint/code/date/mode/revision/PIT/params/timezone；
- 既有展示缓存无 revision，但已限定为 DISPLAY_ONLY，不进入研究；
- 体检缓存 revision 不可用时禁用跨请求缓存。

## 7. 体检缓存依据

- 有测试：无 revision → key=None、有 revision → DML 后键变化、损坏值 fail closed；
- 不是仅凭 TTL 批准。

## 8. 15 个 N/A 与 CI

- CI backend job 执行 `pytest -q tests`，测试包含 N/A 约束；
- 负向注入测试证明约束有效；
- 无 getattr 动态调用、无包装函数绕过。

## 9. CLI 退出码传播

- typed 映射 + 子进程测试（Windows 返回 5）；
- 默认 CLI 行为未变，opt-in `M675_EXIT_CODES=1`；
- 未批量改造 125 个脚本（记录为后续工作）。

## 10. Scheduler 重试

- 现有 scheduler 有 misfire/coalesce/锁/部分失败状态；
- **未持久化原始任务上下文** → 记为 GAP；
- 已提供 JobContext 契约与测试，未改生产调度。

## 11. Artifact 签名

- 内容/字段/替换/删除/损坏/schema/key_id/symlink/traversal/中断均可检测；
- 无密钥 SHA256 可被有写权限者伪造 → 已提供 HMAC；
- 旧有效文件重放内部不可检测 → 需外部账本；
- 已在威胁模型明确。

## 12. data_revision 预检

- 拒绝四库、staging、未知身份、symlink、硬链接、URI、schema 副本；
- 只读，不创建缺失文件；
- env 不能覆盖保护名单。

## 13. 恢复后 revision

- disposable 演练：备份/恢复/reinstall/损坏检测全部通过；
- 备份恢复后 revision 从备份点继续。

## 14. 授权包

- 明确个人许可 ≠ 商业许可；
- 再分发/镜像限制、payload 持久化、预算、PIT 验证均列出；
- 未调用任何供应商。

## 15. 公开 API 行为

- 未改 endpoint/schema/status/默认参数；
- 唯一内部行为变化：stock 体检缓存（响应内容不变）；
- 测试断言 API 层不引用 gateway。

## 16. 模型不变性

- 11 个模型/交易规则文件 SHA256 与 m674 完全一致；
- 仅两个 CLI 脚本有非公式改动。

## 17. 供应商/生产

- 真实供应商请求 0、费用 0、生产连接/写入 0；
- 现有库 migration/data_revision 安装 0；
- push/PR/merge/Tag/deploy 0。

## 18. 工作区

- 既有遗留 `migration-report.json`、m66 未跟踪文件保留；
- 无其他未解释 dirty 文件（提交前检查）。

## 结论

所有发现均已修复或明确记录为 GAP/限制；无 P0 数据完整性问题。
