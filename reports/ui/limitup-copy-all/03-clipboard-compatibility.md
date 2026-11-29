# B3 — Clipboard API 与浏览器兼容

## 1. 写入顺序

`LimitTable.tsx` 内的 `writeClipboard(text)`：

1. 若 `navigator.clipboard?.writeText` 存在（**安全上下文**：HTTPS 或 localhost），
   `await navigator.clipboard.writeText(text)`，成功即返回 `true`；
2. 不存在或 reject（`NotAllowedError`、页面失焦、权限被拒、非安全上下文），
   退回项目统一的 `lib/clipboard.copyText`（`textarea + execCommand`）；
3. 以 `copyText` 的布尔结果作为最终结果。**任何一步失败都不会显示成功。**

生产站点是 `http://IP:8080`，属于非安全上下文，`navigator.clipboard` 不存在，
实际走第 2 条；这正是项目一直保留 `copyText` 的原因（Patterns / 邀请码页同款）。

## 2. 临时 textarea 的现场恢复

`copyText` 本次补充了现场恢复（原来没有）：

- 复制前保存 `document.activeElement`、全部 `Selection` range、`window.scrollX/Y`；
- `finally` 中移除 textarea，保证抛异常也不残留节点；
- 复制后 `focus({ preventScroll: true })` 回原元素、逐条 `addRange` 还原选区；
- 若滚动位置被改变则 `scrollTo` 还原。

不读用户剪贴板、不申请额外权限、不引入第三方依赖。

## 3. 异常矩阵

| 情况 | 行为 |
|---|---|
| `navigator.clipboard` 不存在 | 走 `copyText` |
| `writeText` reject（NotAllowedError 等） | 走 `copyText`，仍失败则 error |
| `document.execCommand` 返回 false | error：「复制失败，请检查浏览器权限」 |
| `document.execCommand` 抛异常 | 捕获 → false → error，节点已清理 |
| 有效代码为 0 | 不调用任何剪贴板 API，提示 empty |
| 组件卸载时异步完成 | `alive.current=false`，不再 setState |
| 快速连续点击 | `copying` ref + `disabled` 双重拦截，只写一次 |
| 复制中切换分类 / 排序 | 使用点击时的文本快照，不混合 |

## 4. 单元测试

`frontend/src/lib/__tests__/clipboard.test.ts`（5 条，全部通过）：

- 成功返回 true 且 textarea 不残留；
- `execCommand` 返回 false → false；
- `execCommand` 抛异常 → false 且清理节点；
- 焦点回到原元素；
- 原有选区被恢复。

## 5. 说明

- 真实浏览器验收走的是 Chrome（localhost = 安全上下文）。运行时按钮显示「已复制」，
  且 `navigator.clipboard.readText()` 能读回完整内容，说明写入链路真实生效（非 mock）。
- Windows 剪贴板读回时换行是 `\r\n`（操作系统在读取时规范化）；写入字符串本身是 `\n`
  （由单测 `text === '002077\n000001\n002843'` 与 `split('\n')` 断言保证）。
  粘进同花顺「导入自选股」不受影响。
