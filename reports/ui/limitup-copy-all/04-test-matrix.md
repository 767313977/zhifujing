# B4 — 测试矩阵与实际结果

执行环境：Windows / Node v24.19.0 / Vitest 5.1.0（jsdom）/ Chrome headless（CDP）。
最终命令与结果：

| 命令 | 结果 |
|---|---|
| `npm run test -- --run src/lib/__tests__/limitCodes.test.ts src/lib/__tests__/clipboard.test.ts src/components/__tests__/LimitTable.test.tsx` | 3 文件 / **27 通过** |
| `npm run test`（全量） | 23 文件 / **195 通过**，0 失败 |
| `npm run lint`（oxlint） | **0 warning / 0 error**（143 文件） |
| `npm run build`（`tsc -b && vite build`） | **通过** |

## 1. 纯函数单测（`limitCodes.test.ts`，11 条）

| 任务书场景 | 用例 | 结果 |
|---|---|---|
| 417 条有效代码 | 417 行、顺序不变 | PASS |
| 选中 64 条 | 只输出这 64 条 | PASS |
| 前导零 `002077` | 保留 | PASS |
| 多种代码长度 / 非法字符 | 按 `^\d{6}$` 跳过并计数 | PASS |
| `null` / `undefined` | 跳过并计数 | PASS |
| 空白字符串 | 跳过并计数 | PASS |
| 空列表 | 空文本、0 条 | PASS |
| 顺序输入 | 输出顺序一致 | PASS |
| 重复记录 | 保留、不静默去重 | PASS |
| 带后缀 `002077.SZ` | 按代码列口径跳过 | PASS |
| 大列表 5000 条 | 完整输出 | PASS |
| 输入数组不被修改 | 快照一致 | PASS |

## 2. 组件交互测试（`LimitTable.test.tsx`，11 条）

| 任务书场景 | 用例 | 结果 |
|---|---|---|
| 按钮在标题行 | `closest('.panel-title')` 非空、全表仅 1 个复制按钮 | PASS |
| 不出现在每行 | 复制按钮数 = 1 | PASS |
| 炸板明细不复制 | `type="broken"` 无复制按钮 | PASS |
| loading / 空列表 | 不渲染按钮 | PASS |
| 点击调用 clipboard | `copyText('002077\n002843\n002081')` | PASS |
| 成功提示含实际数量 | `已复制 3 只` | PASS |
| 失败提示准确 | `复制失败，请检查浏览器权限`，无成功文案 | PASS |
| 空列表提示 | `当前列表没有可复制的股票代码`，clipboard 未被调用 | PASS |
| 复制中防重复 | `复制中…` + `disabled`，`writeText` 仅 1 次 | PASS |
| 切换分类后复制新分类 | 第二次只含新列表 | PASS |
| 排序切换后顺序一致 | 首行排序后复制 | PASS |
| 复制不触发表头排序 | 点击后 `aria-sort` 仍为 `none` | PASS |
| 无效代码跳过计数 | `已复制 1 只` + title「已跳过 1 条…」 | PASS |
| 重复记录 | `已复制 2 只`，文本两行 | PASS |

> 重复记录用例会触发 React「重复 key」警告，这是测试数据故意重复、而表格按 `code` 作行 key 所致；真实涨停池代码唯一（见 `00-baseline-and-dataflow.md` 数据源）。

## 3. 真实浏览器 E2E（headless Chrome + CDP，非 mock）

隔离环境：本地 mock API（临时目录，不属于仓库）返回 417 只涨停股，日期与行业分布可控；
Vite dev server 真实渲染 React 应用，用 CDP `Input.dispatchMouseEvent` 投递真实点击。

| 步骤 | 实测证据 | 结果 |
|---|---|---|
| 打开 `/limit-up` | 标题行 `涨停明细 417 只 点名称看日 K · 点列头排序 复制全部代码` | PASS |
| 点击「全部 417」下的复制 | 按钮 `已复制 417 只`；剪贴板读回 **417 行**，首 `002000`、末 `002380` | PASS |
| 选择「半导体 64」再复制 | 标题 `64 只`，按钮 aria `全部 64 只`；`已复制 64 只`；剪贴板 **64 行**，末 `002246` | PASS |
| 排序继承 | 银行 20 只：排序前表格首行 `002290`；点「代码」列头升序后表格首行 `002011`，剪贴板 20 行、首行 `002011` | PASS |
| 炸板明细不受影响 | 页面同时渲染「炸板明细 5 只」，其标题行**无**复制按钮 | PASS |
| 换行符 | 写入文本为 `\n`（单测断言）；Windows 剪贴板读回为 `\r\n` | 说明见 03 |

## 4. 未执行 / 不适用

- 项目没有 Playwright / Cypress，因此没有新增 E2E 框架；本次用一次性 CDP 脚本完成真实浏览器验收，
  脚本与 mock 均在临时目录，不进入仓库。
- 没有真实供应商 / 生产后端数据参与测试（本任务禁止连接生产）。
