# B2 — 复制数据契约

## 1. 数据源

```
api.limitPool('up', date) → pool.stocks（该交易日全量，服务端不分页）
  → LimitReview: 题材筛选 themeFilter → industryBase
  → 行业筛选 industryFilter → visibleStocks
  → <LimitTable type="up" stocks={visibleStocks} />
  → useSort(visibleStocks) → shown（已筛选 + 已排序的完整数组）
  → buildStockCodeClipboardText(shown)
```

- **不读 DOM**、不读虚拟滚动可见行、不发新请求、不合并「炸板明细」。
- `LimitTable` 不分页、不虚拟滚动：`shown` 全量渲染，表体只在 `max-h-[440px]` 容器内滚动。
- 服务端分页：`api.limitPool` 无 limit/offset，当前接口一次返回全量；本任务未新增 API。

## 2. 纯函数

文件：`frontend/src/lib/limitCodes.ts`

```ts
buildStockCodeClipboardText(
  rows: readonly Pick<LimitStock, 'code'>[],
): { text: string; copiedCount: number; skippedCount: number }
```

- 无 DOM、无网络、无副作用；不修改入参；输入相同输出确定。
- 顺序 = 传入 `shown` 的顺序（即表格当前顺序）。
- 每行一个代码，`\n` 连接，末尾无空行，无逗号 / 引号 / 代码围栏。
- 校验复用项目唯一的 `normalizeStockCode`（`lib/stockResearchContext.ts`，规则 `^\d{6}$`，先 trim）。
- 代码始终是字符串，**不转数字**，前导零保留（`002077` 不会变成 `2077`）。
- `null` / `undefined` / 空串 / 纯空白 / 非法字符 / 非 6 位：跳过并计入 `skippedCount`。
- 带交易所后缀（`002077.SZ`）按现有「代码」列口径跳过，不擅自改写成纯代码。
- **不去重**：一条列表记录对应一行；源数据若重复则重复输出，由用户决定是否去重。
- 所有代码都无效 → `text === ''`、`copiedCount === 0`，调用方不碰剪贴板。

## 3. 数量口径

- 按钮 idle 的 `aria-label` 用 `shown.length`（当前列表行数）。
- 成功文案 `已复制 N 只` 用 `copiedCount`（实际有效代码数）。
- 两者只有在存在无效代码时才会不一致；此时 `title` 说明「已跳过 M 条没有有效代码的记录」。

## 4. 排序与筛选继承

- 筛选：父组件 `LimitReview` 已把题材 + 行业两个条件应用完，`stocks` 就是筛选结果。
- 排序：`useSort` 返回的 `shown` 即表格渲染顺序，复制直接复用它，不存在第二套排序逻辑。
- 真实浏览器验证：银行分类（20 只）排序前首行 `002290`，点「代码」列头升序后表格首行与剪贴板首行均为 `002011`（见 04）。
