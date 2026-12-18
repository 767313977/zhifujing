import type { ReactNode } from 'react'

/**
 * 局部提示（A02 / A13）：只负责展示，不参与请求与错误处理。
 *
 * 用于「操作失败但查询结果仍有效」这类局部反馈，避免把操作错误当成查询错误。
 */
export default function DataNotice({
  tone = 'info',
  children,
  className = '',
}: {
  tone?: 'info' | 'warn' | 'error'
  children: ReactNode
  className?: string
}) {
  const toneClass =
    tone === 'error'
      ? 'border-danger/50 text-danger'
      : tone === 'warn'
        ? 'border-warn/50 text-warn'
        : 'border-line text-fg-muted'
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`flex flex-wrap items-center gap-2 border px-3 py-2 text-[12px] ${toneClass} ${className}`}
    >
      {children}
    </div>
  )
}
