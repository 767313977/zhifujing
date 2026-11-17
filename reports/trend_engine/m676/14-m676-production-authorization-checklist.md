# M6.7.6 生产启用授权清单

本清单中**任何一项都未执行**。每项都需要用户明确批准，并给出范围、风险与回滚。

## A. API

| # | 事项 | 当前 | 启用前需要 | 风险 | 回滚 |
| --- | --- | --- | --- | --- | --- |
| A1 | Gateway 从 shadow 转为 enforcement | shadow-only | 端点分类复核、错误码约定、兼容性公告 | 可能阻断现有请求 | 关闭开关 |
| A2 | 任何 API response schema / 字段语义 / endpoint / status 变化 | 未改变 | 兼容性评估 + 用户批准 | 前端/外部调用方破坏 | 代码回退 |
| A3 | 历史端点升级为 PIT | 全部 RAW | 真实 known_at/revision/价格域 | 把 RAW 冒充 PIT | 回退分类 |

## B. 数据与数据库

| # | 事项 | 当前 | 启用前需要 | 风险 | 回滚 |
| --- | --- | --- | --- | --- | --- |
| B1 | scheduler 生产持久化 schema/migration | 仅 disposable | 落点、备份、迁移审批、容量评估 | 写现有库 | 迁移回滚脚本 |
| B2 | 现有库安装 data_revision | 未安装 | 隔离演练 + 审批（M6.7.4 包） | 库结构变化 | 卸载 SQL |
| B3 | 真实供应商调用（iFinD/Tushare/…） | 0 次 | G3/G9 许可、预算、配额 | 费用与合规 | 停止调用 |
| B4 | G3/G9 数据许可 | 冻结 | 用户授权 | 法律/再分发风险 | 不接入 |

## C. 密钥与账本

| # | 事项 | 当前 | 启用前需要 | 风险 | 回滚 |
| --- | --- | --- | --- | --- | --- |
| C1 | 生产 HMAC key management | 未创建 | KMS/secret store、轮换流程、权限 | 密钥泄露/丢失 | 撤销 key |
| C2 | 生产 key rotation 自动化 | 未接入 | 运维流程 + 监控 | 旧产物不可验证 | 保留 RETIRED |
| C3 | 生产 replay ledger | 未连接 | 存储、备份、恢复、容量 | 误判重放阻断产物 | 只读旁路 |

## D. CLI

| # | 事项 | 当前 | 启用前需要 | 风险 | 回滚 |
| --- | --- | --- | --- | --- | --- |
| D1 | 全量 CLI 退出码变更 | 仅 4 个 allowlist | 外部调用方清单 + 兼容公告 | 脚本/CI 误判失败 | 关闭开关 |
| D2 | 修改生产 scheduler 配置 | 未修改 | 运维窗口 + 审批 | 采集漏跑/重跑 | 恢复配置 |

## E. 发布

| # | 事项 | 当前 | 启用前需要 |
| --- | --- | --- | --- |
| E1 | push / PR / merge / Tag / Release / deploy | 0 | 用户逐项批准 |
| E2 | 申请 M7 | 未申请 | 本轮验收后再议 |
| E3 | 解冻 Model A/B/A+B | 冻结 | 明确的模型变更授权 |

## F. 不得宣称的事项

- Scheduler disposable 通过 ≠ 生产调度已持久化；
- API shadow 接线 ≠ PIT 已实现；
- cache identity 接线 ≠ 底层数据有 revision；
- CLI allowlist 通过 ≠ 125 个 CLI 全部迁移；
- disposable HMAC key 通过 ≠ 生产密钥治理完成；
- disposable replay ledger 通过 ≠ 生产防重放已部署；
- 性能基线建立 ≠ 系统性能提升；
- synthetic fixture 通过 ≠ G3/G9 PASS。

## G. 审批记录

| 事项 | 批准人 | 日期 | 范围 | 备注 |
| --- | --- | --- | --- | --- |
| （待填） | | | | |
