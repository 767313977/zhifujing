import { useCallback, useEffect, useMemo, useState } from 'react'
import type { ReactNode } from 'react'
import { THEME_STORAGE_KEY, ThemeContext } from './themeContext'
import type { Theme } from './themeContext'

/**
 * 全站深色 / 浅色主题（2026-12-06）。
 *
 * 主题落在 `<html data-theme="light|dark">` 上，CSS 只覆盖颜色令牌（见 index.css），
 * 组件里的语义类名不用改。首帧的主题由 index.html 里的内联脚本先定好，
 * 这里只负责：读回当前值、切换、持久化。
 */

/** 读 index.html 已经定好的主题；脚本失效时退回浅色 */
function readTheme(): Theme {
  return document.documentElement.dataset.theme === 'dark' ? 'dark' : 'light'
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<Theme>(readTheme)

  useEffect(() => {
    document.documentElement.dataset.theme = theme
    try {
      window.localStorage.setItem(THEME_STORAGE_KEY, theme)
    } catch {
      // 隐私模式下 localStorage 不可用：本次会话内仍可切换，只是记不住
    }
  }, [theme])

  const toggle = useCallback(() => {
    setTheme((current) => (current === 'dark' ? 'light' : 'dark'))
  }, [])

  const value = useMemo(() => ({ theme, toggle }), [theme, toggle])

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>
}
