/**
 * 深色 / 浅色主题的 context 与读取钩子（2026-12-06）。
 *
 * 与 `lib/authContext.ts` 同一个理由拆文件：`lib/theme.tsx` 只导出 `ThemeProvider`
 * 组件，这里只放 context / 类型 / 钩子 —— 否则 `react/only-export-components`
 * 会让 Fast Refresh 退化成整页重载。
 */

import { createContext, useContext } from 'react'

export type Theme = 'light' | 'dark'

/** 本地记忆的键名；index.html 里的首帧脚本也读同一个键 */
export const THEME_STORAGE_KEY = 'fupan-theme'

export interface ThemeContextValue {
  theme: Theme
  toggle: () => void
}

export const ThemeContext = createContext<ThemeContextValue | null>(null)

export function useTheme(): ThemeContextValue {
  const value = useContext(ThemeContext)
  if (value === null) throw new Error('useTheme 必须在 ThemeProvider 内使用')
  return value
}
