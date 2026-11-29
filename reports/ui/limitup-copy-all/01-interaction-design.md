# B1 — 交互与视觉设计

## 1. 按钮位置

- 组件：`frontend/src/components/LimitTable.tsx`
- 位置：`<Panel meta={...}>` —— 面板标题行右侧、与「417 只 · 点名称看日 K · 点列头排序」同一行。
- 只在 `type === 'up'`（涨停明细）且 `!loading && stocks.length > 0` 时渲染；跌停 / 炸板明细不渲染。
- 不进入任何表格行、不新增列、不覆盖「代码」表头与行业筛选条。

实际标题行文本（浏览器实测）：

```
涨停明细   417 只  点名称看日 K · 点列头排序   [复制全部代码]
```

## 2. 状态机

```
idle ──click(有效代码>0)──> copying ──成功──> success ──1.8s──> idle
  │                            └────失败──> error   ──3.0s──> idle
  └──click(有效代码=0)──────> empty ──────────3.0s──> idle
```

| 状态 | 按钮文案 | 说明 |
|---|---|---|
| idle | `复制全部代码` | 默认 |
| copying | `复制中…` | 按钮 `disabled`，挡住重复点击 |
| success | `已复制 N 只` | N = 实际写入的有效代码数；有跳过时 `title` 追加「已跳过 M 条…」 |
| error | `复制失败，请检查浏览器权限` | 只有写入失败才出现，不会误报成功 |
| empty | `当前列表没有可复制的股票代码` | 不调用剪贴板 |

## 3. 点击时快照

`copyCodes` 在 `click` 的同步阶段就从闭包里的 `shown` 生成文本（`buildStockCodeClipboardText`），
之后才 `await` 写入。复制过程中切换分类 / 排序 / 日期，不会把新数据混进本次文本。
`shown` 是 `useSort` 基于父组件传入的 `stocks` 得出的当前完整列表。

## 4. 样式与可访问性

- `<button type="button">`，无表单提交副作用。
- 次要描边样式，与全站一致：`border border-line text-[12px] text-fg-dim`，
  hover 变亮、focus 显示边框（`outline-none focus:border-fg-dim`），
  copying 时 `disabled:opacity-60 disabled:cursor-not-allowed`。
- 可读文字始终存在，不用纯图标。
- idle 时 `aria-label="复制当前列表全部 N 只股票的代码"`（N 随筛选变化）。
- 成功 / 失败 / 空列表文案写入 `role="status" aria-live="polite"` 的视觉隐藏节点，
  读屏可感知；颜色不是唯一反馈（文案本身变化）。
- Tab 可聚焦，Enter / Space 由原生 button 触发。

## 5. 窄屏

- 标题行 `.panel-title` 本身是 `flex-wrap`，meta 空间不足时整体换行。
- 按钮文字允许换行，不带固定宽度，不撑破面板。
- 实测 1024 / 768 / 390 宽均无横向溢出（见 `06-visual-regression.md`）。
- 不改变表格原有横向滚动与 sticky 表头。

## 6. 反复点击

- `copying` ref 在异步写入期间直接 return，配合按钮 `disabled` 双重防护。
- 反馈定时器以最后一次为准：新一次点击先清旧定时器，避免旧文案提前复原。
- 组件卸载时清定时器并置 `alive=false`，异步完成后不再 `setState`。
