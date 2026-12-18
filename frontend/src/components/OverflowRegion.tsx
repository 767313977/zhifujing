import type { ReactNode } from 'react'

/**
 * 横向滚动区（A08）：表格只在区块内部横滑，键盘可聚焦，溢出时给出可见提示。
 * 纯展示包装，不改变表格列、数据与排序。
 */
export default function OverflowRegion({
  label,
  children,
  className = '',
  bodyClassName = '',
}: {
  label: string
  children: ReactNode
  className?: string
  bodyClassName?: string
}) {
  return (
    <div
      role="region"
      aria-label={label}
      tabIndex={0}
      className={`overflow-x-auto outline-none focus-visible:outline-2 focus-visible:outline-offset-[-2px] focus-visible:outline-accent ${className}`}
    >
      <div className={bodyClassName}>{children}</div>
      <div className="px-3 py-1 text-[11px] text-fg-muted md:hidden" aria-hidden>
        左右滑动或聚焦后横向滚动查看完整表格
      </div>
    </div>
  )
}
