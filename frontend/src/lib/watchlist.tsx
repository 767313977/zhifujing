/**
 * 自选股名单（全站共享一份）。
 *
 * 为什么要放在 context：`StockLink` 是全站统一的个股入口（十几个列表都在用），
 * 每个列表各拉一次 `/watchlist` 会重复几十个请求；更要紧的是「加/删自选之后，
 * 别的页面上的 ★ 还是旧的」。这里登录后拉一次，增删时由 api 层发事件触发刷新。
 *
 * 未登录不请求：`me` 为空时直接清空名单。登录页不渲染任何 `StockLink`，
 * 所以不会出现「没有 Provider 就报错」的情况。
 *
 * R5.2 身份/请求代次隔离：Provider 跨路由存活，refresh 不能再只看启动时的 `me`。
 * 快照绑定当前登录身份（owner）与请求序列：
 * - 身份改变（退出 / 换账号 / 会话撤销 / 多标签同步）时立即在渲染层遮蔽旧快照，
 *   并递增代次，使旧身份的在途响应（成功、失败、finally）全部作废；
 * - 同用户连续 refresh 采用 latest-wins，旧请求的 error / loading 不得覆盖新请求；
 * - Provider 卸载后迟到的响应不得再写入状态。
 * 正常登录共享一次 GET、增删事件刷新、旧页面 ★ 高亮保持原样。
 */

import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import type { ReactNode } from 'react'
import { api, WATCHLIST_CHANGED_EVENT } from '../api/client'
import type { WatchlistRow } from '../api/types'
import { useAuth } from './authContext'
import { WatchlistContext } from './watchlistContext'
import type { WatchlistValue } from './watchlistContext'

// context / 类型 / `useWatchlist` 都在 `lib/watchlistContext.ts`（拆开是为了 Fast Refresh）。
// 这里只放**组件** Provider，不要再从这里导出钩子。

interface WatchlistSnapshot {
  owner: string | null
  rows: WatchlistRow[]
  loading: boolean
  loaded: boolean
  error: string | null
}

const EMPTY_SNAPSHOT: WatchlistSnapshot = { owner: null, rows: [], loading: false, loaded: false, error: null }

function ownerKeyOf(me: { id: number; username: string } | null): string | null {
  return me === null ? null : `${me.id}:${me.username}`
}

export function WatchlistProvider({ children }: { children: ReactNode }) {
  const { me, checking } = useAuth()
  const owner = ownerKeyOf(me)
  const [snapshot, setSnapshot] = useState<WatchlistSnapshot>(EMPTY_SNAPSHOT)

  // 身份/代次引用在 layout effect 中同步更新（commit 后、任何随后微任务前），
  // 旧身份迟到的响应（成功/失败/finally）都会被代次检查丢弃。
  const ownerRef = useRef<string | null>(owner)
  const ownerGenerationRef = useRef(0)
  const requestSeqRef = useRef(0)
  const trackedOwnerRef = useRef<string | null>(owner)
  useLayoutEffect(() => {
    if (trackedOwnerRef.current !== owner) {
      trackedOwnerRef.current = owner
      ownerRef.current = owner
      ownerGenerationRef.current += 1
      requestSeqRef.current += 1
    }
  }, [owner])

  const mountedRef = useRef(true)
  useEffect(() => {
    mountedRef.current = true
    return () => {
      mountedRef.current = false
    }
  }, [])

  const refresh = useCallback(async () => {
    const requestOwner = ownerRef.current
    const generation = ownerGenerationRef.current
    const sequence = ++requestSeqRef.current
    const isCurrent = () =>
      mountedRef.current &&
      ownerRef.current === requestOwner &&
      ownerGenerationRef.current === generation &&
      requestSeqRef.current === sequence

    if (requestOwner === null) {
      setSnapshot((prev) =>
        prev.owner === null && prev.rows.length === 0 && !prev.loading && prev.error === null
          ? prev
          : { owner: null, rows: [], loading: false, loaded: false, error: null },
      )
      return
    }

    setSnapshot((prev) => {
      const base: WatchlistSnapshot =
        prev.owner === requestOwner ? prev : { owner: requestOwner, rows: [], loading: false, loaded: false, error: null }
      return { ...base, loading: true }
    })

    try {
      const next = await api.watchlist()
      // 旧身份 / 旧请求 / 已卸载：成功结果不得覆盖当前身份或更新请求
      if (!isCurrent()) return
      setSnapshot({ owner: requestOwner, rows: next, loading: false, loaded: true, error: null })
    } catch (err) {
      // 自选高亮是增强项：失败不能影响旧页面主体；但保留错误原因供只读终端显式展示
      if (!isCurrent()) return
      setSnapshot((prev) => ({
        owner: requestOwner,
        rows: prev.owner === requestOwner ? prev.rows : [],
        loading: false,
        loaded: true,
        error: err instanceof Error ? err.message : '自选股数据不可用',
      }))
    }
  }, [])

  // 首次确认登录态之后再拉；身份变化 / 登出时由代次与渲染层立即隔离
  useEffect(() => {
    if (checking) return
    if (owner === null) {
      // 未登录：作废所有在途请求并清空快照
      requestSeqRef.current += 1
      setSnapshot(EMPTY_SNAPSHOT)
      return
    }
    void refresh()
  }, [checking, owner, refresh])

  useEffect(() => {
    const onChange = () => {
      void refresh()
    }
    window.addEventListener(WATCHLIST_CHANGED_EVENT, onChange)
    return () => window.removeEventListener(WATCHLIST_CHANGED_EVENT, onChange)
  }, [refresh])

  // 渲染层按当前 owner 取数：身份切换后的首个 commit 就不会看到上一身份的行/错误/loading
  const visible: WatchlistSnapshot =
    snapshot.owner === owner
      ? snapshot
      : { owner, rows: [], loading: false, loaded: false, error: null }
  const codes = useMemo(() => new Set(visible.rows.map((row) => row.code)), [visible.rows])

  const value = useMemo<WatchlistValue>(
    () => ({
      codes,
      isWatched: (code: string) => codes.has(code),
      rows: visible.rows,
      loading: visible.loading,
      loaded: visible.loaded,
      error: visible.error,
      refresh,
    }),
    [codes, visible.rows, visible.loading, visible.loaded, visible.error, refresh],
  )

  return <WatchlistContext.Provider value={value}>{children}</WatchlistContext.Provider>
}
