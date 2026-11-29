# B7 — 最终验收报告

任务：UI-LIMITUP-COPY-ALL-CODES-001
日期：2026-11-29

## 1. 仓库与提交

| 项目 | 值 |
|---|---|
| 实际仓库路径 | `C:/Users/76731/Documents/trae_projects/fupan` |
| 实际分支 | `feat/limitup-copy-all-stock-codes`（从 `feat/trend-engine-m677-concurrency-coverage-performance-closure` 新建） |
| 基线完整 SHA | `54646b571c3756f1380a3e9a8ae7f2a9a923019c` |
| 代码 + 报告提交 | `604de32f332b4e3f8ef024f08212c6bafa221c28` |
| 本报告 | 随第二次 `docs` 提交入库（提交号见 `git log`） |
| 推送 | **未推送**（无 push / PR / merge / 部署） |

## 2. 修改文件清单

| 文件 | 性质 |
|---|---|
| `frontend/src/components/LimitTable.tsx` | 表头按钮、状态机、点击快照、仅 `type==='up'` 渲染 |
| `frontend/src/lib/limitCodes.ts` | 新增纯函数 `buildStockCodeClipboardText` |
| `frontend/src/lib/clipboard.ts` | 复用/补强：复制后恢复焦点、选区、滚动位置 |
| `frontend/src/lib/__tests__/limitCodes.test.ts` | 新增 11 条单测 |
| `frontend/src/lib/__tests__/clipboard.test.ts` | 新增 5 条单测 |
| `frontend/src/components/__tests__/LimitTable.test.tsx` | 新增 11 条组件测试 |
| `reports/ui/limitup-copy-all/00–07`、`screenshots/*.png` | 验收证据 |

新增依赖：**0**。
后端 / API schema / 数据库 / 供应商 / 生产连接：**均未改动**。

## 3. 功能结论

- 按钮位置：`Panel` 标题行右侧 meta 区，`涨停明细` 标题行内、摘要文字之后；不在行内、不新增列。
- 数据源：`LimitTable` 的 `shown` —— 父组件 `LimitReview` 的 `visibleStocks`（题材 + 行业筛选后）
  经 `useSort` 排序后的完整数组。不读 DOM、不发新请求、不含炸板明细。
- 服务端分页：无（`/api/limit/pool` 一次返回全量，`LimitTable` 不虚拟滚动）。
- 筛选 / 排序继承：直接复用同一份 `shown`，没有第二套算法。
- 复制格式：字符串 6 位代码，`\n` 分隔，一行一只，末尾无空行，前导零保留。
- 空值 / 非法值：跳过并计数；`copiedCount === 0` 时不调用剪贴板并提示空列表；不静默去重。
- 剪贴板：安全上下文优先 `navigator.clipboard.writeText`，否则回退项目 `copyText`（execCommand）；
  失败绝不显示成功；组件卸载后不再 setState。

## 4. 真实执行结果

| 检查 | 结果 |
|---|---|
| 目标单测（3 文件） | **27 通过** |
| 全量单测 | 23 文件 / **195 通过**，0 失败 |
| Oxlint | **0 warning / 0 error** |
| TypeScript + Vite build | **通过**（`tsc -b && vite build`，产物含 `LimitTable-*.js`） |
| 真实浏览器（headless Chrome + CDP） | 全部 → 417 行；半导体 → 64 行；银行排序前首行 002290 → 排序后表格与剪贴板首行均为 002011；炸板明细无按钮 |
| 视觉 | 1920 / 1366 / 1024 / 768 / 390 宽：无横向溢出，按钮均在面板内；见 `06-visual-regression.md` |
| `git diff --check` | 通过（无空白错误） |
| 变更范围审计 | 仅上表 6 个源码/测试文件 + `reports/ui/limitup-copy-all/` |

## 5. 既有 dirty / untracked 处理

保持原样、未清理、未提交：

- `reports/s6/s62/migration-report.json`（pytest 产物）
- `reports/auction_sampling_audit_20261119.md`
- `reports/trend_engine/m66/08-m66-branch-push-acceptance.md`
- `reports/trend_engine/m68_enrichment_20261117/`
- `reports/trend_engine/m68_next_actions/`

本任务开始时 `LimitTable.tsx` 已有一份未提交的本功能半成品，本次在其基础上补全并在报告中披露
（见 `00-baseline-and-dataflow.md` §1.1）。

## 6. 未解决问题 / 限制

1. **「复制中…」在生产 http 环境下不可见**：生产是非安全上下文，`navigator.clipboard` 不存在，
   走同步 `execCommand`，复制在一个事件循环内完成，中间态无法绘制。防重复由 `copying` ref 保证，
   结果提示（成功 / 失败）正常。安全上下文（https / localhost）下中间态可见，已有测试覆盖。
2. **缺修改前截图**：任务开始时无可用运行环境；以 diff 证明表格、表头、列定义、筛选条均未改。
3. **移动端截图**被页面两层 sticky 顶栏裁掉了「涨停明细」标题首行；按钮与摘要在截图内完整，
   布局测量无溢出（按钮右 363px < 面板右 378px）。
4. **重复记录测试**会触发 React 重复 key 警告：测试数据故意重复，而表格按 `code` 作 key；
   真实涨停池代码唯一。
5. **发布基线未建立**：本任务不含发布授权；生产构建产物与本地提交的映射仍需独立发布审批。

## 7. 最终状态

`LOCAL_IMPLEMENTATION_ACCEPTED_WITH_LIMITATIONS`

（唯一实质限制是第 6 节第 1 条：生产 http 下瞬时「复制中」状态不可见；功能、数量、顺序、
前导零、失败提示、筛选/排序继承、布局与构建均通过。发布保持未授权。）
