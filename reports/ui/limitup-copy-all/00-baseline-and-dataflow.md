# B0 — 基线核验与涨停明细数据流

任务：UI-LIMITUP-COPY-ALL-CODES-001「涨停明细表头一键复制当前列表全部股票代码」
执行时间：2026-11-29（Asia/Shanghai）
执行范围：仅本地前端源码核验与实现准备；无后端 / API / 数据库 / 生产操作。

## 1. 仓库与工作区基线

| 项目 | 实测值 |
|---|---|
| 仓库根目录（`git rev-parse --show-toplevel`） | `C:/Users/76731/Documents/trae_projects/fupan` |
| 当前分支 | `feat/trend-engine-m677-concurrency-coverage-performance-closure` |
| HEAD 完整 SHA | `54646b571c3756f1380a3e9a8ae7f2a9a923019c`（2026-11-17 10:25:35 +0800，`docs(m677): record operational gates and final acceptance`） |
| 前端目录 | `frontend/`（React 19 + Vite 8 + TypeScript 6） |
| 包管理器 | npm（`frontend/package-lock.json`，无 pnpm/yarn lock） |
| 其他 worktree | `%TEMP%/s6_8_versions/new`、`%TEMP%/s6_8_versions/old`（均为 detached，历史 S6.8 版本对照，未参与本任务） |

### 1.1 工作区既有改动（未清理、未 stash、未 reset）

| 文件 | 状态 | 处理决定 |
|---|---|---|
| `frontend/src/components/LimitTable.tsx` | 已修改（+44 / −1） | **本任务的目标文件**。该改动是本功能的一份未提交半成品（表头按钮 + `copyText` + 1.6s 反馈），本任务在其基础上补全规格，不丢弃。 |
| `reports/s6/s62/migration-report.json` | 已修改 | pytest 产物，与本任务无关。**保持原样，不提交。** |
| `reports/auction_sampling_audit_20261119.md` | 未跟踪 | 与本任务无关，保持原样。 |
| `reports/trend_engine/m66/08-m66-branch-push-acceptance.md` | 未跟踪 | 与本任务无关，保持原样。 |
| `reports/trend_engine/m68_enrichment_20261117/` | 未跟踪 | 与本任务无关，保持原样。 |
| `reports/trend_engine/m68_next_actions/` | 未跟踪 | 与本任务无关，保持原样。 |

> 说明：目标文件在本任务开始前已含一份未提交实现。为避免覆盖既有工作，本次采用「在其上补全」策略，并在最终提交时只暂存本任务文件。若该改动实际属于其他并行任务，请在验收时指出，本任务可整体回退到 HEAD 版本重新实现。

### 1.2 关键文件指纹

工作区文件 SHA256（本机实测）：

| 文件 | 工作区 SHA256 | HEAD blob SHA |
|---|---|---|
| `frontend/src/components/LimitTable.tsx` | `9446AAEB9D6D6237D824978818F1BA162528637B1FA913F6713048A44F8958AF` | `3190a463dd1fcd8a7e59986a922df46f98e45849` |
| `frontend/src/pages/LimitReview.tsx` | `ADF01D754387D472A0B5C152E3CB9C08DB66A1E76322056D5C5B8D6532B52044` | `837803651ddbac9071d24d1f2424c2dc733a487c` |
| `frontend/src/lib/clipboard.ts` | `9A6360EC2573B1471A1A12578A823A7B83840A7AA616AC0A20D55DFE34C0738C` | `8b1d3a1680b82cdaa765fbdf4ffe8d83060c1b64` |
| `frontend/src/lib/stockResearchContext.ts` | `2A063D86A1A8E81D5CC7E0D8DCDB2E27167484FC4ABE836455C2153369F6C67D` | `a0bbc6bf34e87aae09450e5fb701e3e3e89c1604` |
| `frontend/src/lib/sort.ts` | `8DF70C903445EBAE2942B612B4BB27A98122CE888759D9AEF0766B9228F43D2E` | `3bb8e208a2dd88a87961d795df8aae83d660b438` |

结论：目标页面与组件均存在且属于当前维护分支（`git log` 可见对该文件的近期提交），本地源码基线可核验。
标记：`SOURCE_BASELINE_VERIFIED_LOCAL`。生产构建产物是否映射到该提交不在本任务范围（任务书明确不含发布授权）。

## 2. 目标组件定位

搜索 `涨停明细` / `LimitTable` / `limitPool` 后确认：

| 角色 | 位置 |
|---|---|
| 页面 | `frontend/src/pages/LimitReview.tsx`（涨停复盘） |
| 表格组件 | `frontend/src/components/LimitTable.tsx`（`type: 'up' | 'down' | 'broken'`，标题由 `TITLES` 决定，`up` = 涨停明细） |
| 面板外壳 | `frontend/src/components/Panel.tsx`（`title` 左、`meta` 右，`.panel-title` 为 `flex-wrap`） |
| 行类型 | `frontend/src/api/types.ts` → `LimitStock`（`code: string`） |
| 列表容器 | `frontend/src/api/types.ts` → `LimitPool { trade_date, total, ladder, stocks: LimitStock[] }` |
| 排序 | `frontend/src/lib/sort.ts` → `useSort(stocks, specs, { key: null })`，返回 `[sortProps, shown]` |
| 表头 | `frontend/src/components/SortTh.tsx` |

## 3. 数据流（复制范围的依据）

```
api.limitPool('up', date)  →  LimitPool.stocks（该交易日全量，服务端不分页）
  → LimitReview: stocks = pool.stocks
  → 题材筛选 themeFilter（开盘啦板块，themeIndex 判定）→ industryBase
  → 行业筛选 industryFilter（同花顺 industry）→ visibleStocks
  → <LimitTable type="up" stocks={visibleStocks} />
  → useSort(visibleStocks) → shown（当前排序后的完整数组）
```

关键事实：

1. **前端完整持有当前列表**：接口一次返回该交易日全部涨停股，`LimitTable` 不做分页、不做虚拟滚动，`shown` 全量渲染进 DOM（受 `max-h-[440px]` 内部滚动，但 DOM 行 = 全量）。
2. **筛选在页面上完成**：`LimitReview.tsx` 的 `visibleStocks` 已同时应用题材 + 行业两个筛选条件，作为 `stocks` prop 传入。因此 `LimitTable` 内部的 `shown` 就是「当前筛选 + 当前排序」的完整结果集。
3. **排序只改顺序不增删行**：`useSort` 首屏 `key=null` 时直接返回后端顺序；点列头后返回排序副本。复制 `shown` 即可继承当前排序。
4. **炸板明细是另一个实例**：`<LimitTable type="broken" stocks={broken?.stocks ?? []} />`。本任务按钮必须只在 `type === 'up'` 时渲染，保证不混入炸板池。
5. **loading / error / empty**：`LimitTable` 由父组件接收 `loading`；取数失败时 `pool=null`，`stocks=[]`，显示 `emptyText`。按钮只在「非 loading 且有行」时出现，避免空列表点击。
6. **日期切换**：`date` 变化时 `LimitReview` 先 `setPool(null)` 再请求，并用 stale 守卫丢弃晚到响应；因此复制不会拿到旧日期数据。
7. **无服务端分页**：`api.limitPool` 无 limit/offset 参数；复制不需要新增 API。

## 4. 既有可复用能力

| 能力 | 现状 | 复用方式 |
|---|---|---|
| 剪贴板 | `frontend/src/lib/clipboard.ts` → `copyText(text): boolean`，同步 `textarea + execCommand`，**不抛异常**，适用于 `http://IP:8080` 非安全上下文 | 直接复用（Patterns 页「复制 N 个代码」、邀请码复制均用它） |
| 代码校验 | `frontend/src/lib/stockResearchContext.ts` → `normalizeStockCode(raw)`，规则 `/^\d{6}$/`，trim 后返回或 `null`，项目内唯一成文规则 | 直接复用，禁止另造规则 |
| 反馈模式 | 无全局 toast / aria-live 组件 | 沿用 Patterns 页的按钮内文案 + 定时复原；另加 `role="status"` 供读屏 |
| 按钮样式 | 次要描边按钮：`border border-line px-2 py-[2px] text-[12px] text-fg-dim hover:border-fg-dim hover:text-fg` | 复用 |
| 排序/筛选 | `useSort` + 父组件筛选 | 不重写，不另算 |

## 5. 结论与约束

- 复制数据源：`shown`（`LimitTable` 内部已筛选 + 已排序的完整数组），**不读 DOM、不发新请求**。
- 按钮位置：`Panel` 的 `meta` 区（标题行右侧、摘要文字旁），不进入行内、不新增列。
- 只对 `type === 'up'` 生效。
- 不修改后端 / API / 数据库 / 供应商 / 生产环境。
- 既有 dirty/untracked 文件保持原样；本任务只新增/修改前端源码、测试与本目录报告。
