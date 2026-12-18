import { useEffect, useState } from 'react'

/**
 * 图表主题刷新订阅（A11）。
 *
 * `lib/chart.ts` 的 `CHART` 在取值瞬间读 `<html data-theme>`；主题 Provider 在
 * effect 里切换该属性。这里监听属性变化并返回递增版本号，供各图表 option 的
 * **展示层** memo 作为依赖 —— 不涉及取数、请求与业务计算。
 */
export function useChartThemeVersion(): number {
  const [version, setVersion] = useState(0)
  useEffect(() => {
    if (typeof MutationObserver === 'undefined' || typeof document === 'undefined') return
    const target = document.documentElement
    const observer = new MutationObserver(() => {
      setVersion((value) => value + 1)
    })
    observer.observe(target, { attributes: true, attributeFilter: ['data-theme'] })
    return () => observer.disconnect()
  }, [])
  return version
}
