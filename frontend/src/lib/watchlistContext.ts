/**
 * 自选名单的 context 与读取钩子（2026-11-01 从 `lib/watchlist.tsx` 拆出）。
 *
 * 与 `lib/authContext.ts` 同一个理由：Provider 与钩子同文件导出会让 Fast Refresh
 * 退化成整页重载。这里只放 context + 类型 + 钩子，Provider 仍在 `lib/watchlist.tsx`。
 */

import { createContext, useContext } from 'react'
import type { WatchlistRow } from '../api/types'

export interface WatchlistValue {
  /** 自选代码集合。命中判断用 `isWatched`，不要直接读这个集合 */
  codes: Set<string>
  isWatched: (code: string) => boolean
  /** 自选完整行（R5.1：供只读终端复用，避免与全局名单重复请求；旧测试 mock 可省略） */
  rows?: WatchlistRow[]
  /** 名单是否正在请求 */
  loading?: boolean
  /** 当前身份的首轮名单是否已有结论（成功或失败）；用于避免首帧把"未加载"读成"空名单" */
  loaded?: boolean
  /** 名单请求失败原因；成功时为 null */
  error?: string | null
  /** 手动重拉（一般不用调，增删事件会自动触发） */
  refresh: () => Promise<void>
}

export const WatchlistContext = createContext<WatchlistValue | null>(null)

export function useWatchlist(): WatchlistValue {
  const value = useContext(WatchlistContext)
  if (value === null) {
    throw new Error('useWatchlist 必须在 WatchlistProvider 内使用')
  }
  return value
}
