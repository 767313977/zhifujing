/**
 * 复制文本到剪贴板。返回是否成功（**不抛异常**，失败由调用方给提示文案）。
 *
 * 不用 `navigator.clipboard`：它只在**安全上下文**（HTTPS / localhost）可用，
 * 而站点在云端是 `http://IP:8080`、本机用手机走局域网也是 `http://10.x.x.x`，
 * 那两种环境调用会直接抛错。textarea + `execCommand` 这套老办法都能用。
 *
 * 临时 textarea 只是复制的脚手架：用完必须**还原用户原来的焦点、选区与滚动位置**，
 * 否则点一次复制会把光标从输入框里抢走、或把用户选中的正文清掉。
 *
 * 调用方自己管「已复制」的状态与定时器（两个页面的时长和文案都不同）。
 */
export function copyText(value: string): boolean {
  const active = document.activeElement instanceof HTMLElement ? document.activeElement : null
  const selection = document.getSelection()
  const ranges: Range[] = []
  if (selection !== null) {
    for (let i = 0; i < selection.rangeCount; i += 1) {
      ranges.push(selection.getRangeAt(i).cloneRange())
    }
  }
  const scrollX = window.scrollX
  const scrollY = window.scrollY

  const box = document.createElement('textarea')
  box.value = value
  // 放到视口外，避免复制瞬间页面跳动
  box.style.position = 'fixed'
  box.style.top = '-1000px'
  document.body.appendChild(box)
  let ok = false
  try {
    box.select()
    ok = document.execCommand('copy')
  } catch {
    ok = false
  } finally {
    document.body.removeChild(box)
  }

  if (active !== null) active.focus({ preventScroll: true })
  if (selection !== null) {
    selection.removeAllRanges()
    for (const range of ranges) selection.addRange(range)
  }
  if (window.scrollX !== scrollX || window.scrollY !== scrollY) {
    window.scrollTo(scrollX, scrollY)
  }
  return ok
}
