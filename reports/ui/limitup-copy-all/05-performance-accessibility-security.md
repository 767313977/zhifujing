# B5 — 性能、可访问性与安全

## 1. 性能

- 复制文本**只在点击时**构造一次；render 阶段只计算两个短文案（`copyLabel` / `copyStatus`），
  不对 417 / 5000 行做任何 map 或深拷贝。
- 无新增网络请求、无新增依赖、无 worker。
- 5000 行纯函数单测耗时 < 10ms（Vitest 整个文件 8–9ms，含 11 条用例）。
- 排序沿用现有 `useSort`（本来每次渲染就会排一次），本功能没有增加排序开销。

## 2. 可访问性

- `<button type="button">`，可 Tab 聚焦，Enter / Space 原生触发。
- 始终有可读文案，不依赖图标。
- idle 时 `aria-label` 含当前条数；非 idle 时以按钮文本作为 accessible name。
- `role="status" aria-live="polite"` 的视觉隐藏节点播报成功 / 失败 / 空列表结果。
- `disabled` 只在 `copying` 期间为真，并带 `disabled:opacity-60`、`disabled:cursor-not-allowed`。
- focus 有可见反馈（`focus:border-fg-dim`），颜色不是唯一反馈手段。
- 反馈 1.8s / 3.0s 后自动复原，不永久占据标题行。

## 3. 安全与隐私

- 仅复制用户主动点击时的当前列表数据。
- 不自动复制、不读取用户剪贴板（应用代码里没有 `readText`；只在验收脚本里读过一次用于取证）。
- 不向服务端发送复制内容；不写 console / 埋点 / 错误监控。
- 不申请额外浏览器权限，不引入第三方依赖。
- 错误提示只说明「失败」，不回显完整代码列表。
