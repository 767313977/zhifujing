import type { ReactNode } from 'react'

interface PanelProps {
  /** 面板标题。多数是纯文字；个股分析页把票名做成可点跳个股页的链接（故为 ReactNode） */
  title: ReactNode
  /** 标题右侧的补充信息（数量、口径说明等） */
  meta?: ReactNode
  children: ReactNode
  className?: string
  /** 首屏错峰浮现的延迟（毫秒） */
  delay?: number
  /**
   * 是否播「浮现」动画（默认开）。
   * 关掉的场景：**Tab 切换**后重新挂载的表格 —— 每切一次都重播一遍，像页面在抖
   * （2026-11-01 复查 P2-7）。
   */
  animate?: boolean
}

export default function Panel({
  title,
  meta,
  children,
  className = '',
  delay = 0,
  animate = true,
}: PanelProps) {
  return (
    <section
      className={`${animate ? 'panel rise' : 'panel'} ${className}`}
      style={animate ? { animationDelay: `${delay}ms` } : undefined}
    >
      <div className="panel-title">
        <h2
          className="m-0 min-w-0 text-fg"
          style={{ fontSize: 'inherit', fontWeight: 'inherit', letterSpacing: 'inherit' }}
        >
          {title}
        </h2>
        {/* 右上角是辅助信息（数量、口径），两处都要显式写：字号不写会跟着
            `.panel-title` 变成 15px，字重不写会继承它的 600 —— 那样这段就和
            一级标题抢视线了。12px + 常规字重 + 弱化色，才是「辅助注释」那一档。 */}
        {meta != null && (
          <span className="ml-auto text-[12px] font-normal tracking-normal text-fg-dim">
            {meta}
          </span>
        )}
      </div>
      {children}
    </section>
  )
}
