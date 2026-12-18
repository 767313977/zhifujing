import { act, render, screen, waitFor } from '@testing-library/react'
import { useMemo } from 'react'
import { MemoryRouter } from 'react-router-dom'
import { beforeEach, expect, test, vi } from 'vitest'
import type { Me, WatchlistRow } from '../../api/types'

const mocks = vi.hoisted(() => ({
  watchlist: vi.fn(),
  authMe: vi.fn(),
  logout: vi.fn(),
}))

vi.mock('../../api/client', () => ({
  api: {
    watchlist: mocks.watchlist,
    authMe: mocks.authMe,
    logout: mocks.logout,
  },
  UNAUTHORIZED_EVENT: 'fupan:unauthorized',
  WATCHLIST_CHANGED_EVENT: 'fupan:watchlist-changed',
}))

import { AUTH_EVENT_KEY, AuthContext } from '../authContext'
import type { AuthValue } from '../authContext'
import { AuthProvider } from '../auth'
import { WatchlistProvider } from '../watchlist'
import { useWatchlist } from '../watchlistContext'

const ME_A: Me = { id: 1, username: 'synthetic-a', is_admin: false }
const ME_B: Me = { id: 2, username: 'synthetic-b', is_admin: false }

function deferred<T>() {
  let resolve!: (value: T) => void
  let reject!: (reason?: unknown) => void
  const promise = new Promise<T>((res, rej) => {
    resolve = res
    reject = rej
  })
  return { promise, resolve, reject }
}

function row(code: string, name: string): WatchlistRow {
  return { code, name, tags: null, note: null, added_at: '2026-11-01', latest_date: '2026-11-05', close: 10, pct_chg: 1 }
}

function authValue(me: Me | null, checking = false): AuthValue {
  return {
    me,
    checking,
    setUser: vi.fn(),
    sessionExpired: false,
    logout: async () => true,
    logoutPending: false,
    retryLogout: async () => true,
    waitForLogoutIdle: async () => ({ status: 'clear', live: 0, stale: 0 }),
  }
}

function Probe() {
  const value = useWatchlist()
  return (
    <div
      data-testid="wl"
      data-rows={(value.rows ?? []).map((item) => `${item.code}:${item.name}`).join(',')}
      data-codes={Array.from(value.codes).sort().join(',')}
      data-loading={String(Boolean(value.loading))}
      data-error={value.error ?? ''}
      data-watched={String(value.isWatched('600000'))}
    />
  )
}

function Harness({ me, checking = false }: { me: Me | null; checking?: boolean }) {
  const value = useMemo(() => authValue(me, checking), [me, checking])
  return (
    <AuthContext.Provider value={value}>
      <WatchlistProvider>
        <Probe />
      </WatchlistProvider>
    </AuthContext.Provider>
  )
}

function provider(me: Me | null, checking = false) {
  return <Harness me={me} checking={checking} />
}

function wl() {
  return screen.getByTestId('wl')
}

function RealAuthApp() {
  return (
    <MemoryRouter>
      <AuthProvider>
        <WatchlistProvider>
          <Probe />
        </WatchlistProvider>
      </AuthProvider>
    </MemoryRouter>
  )
}

beforeEach(() => {
  vi.restoreAllMocks()
  mocks.watchlist.mockReset()
  mocks.authMe.mockReset()
  mocks.logout.mockReset()
  window.localStorage.clear()
})

test('N14a 自选：A pending → 登出，迟到成功不得填回 rows/codes/error/loading', async () => {
  const pendingA = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValue(pendingA.promise)
  const view = render(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))
  expect(wl().dataset.loading).toBe('true')

  view.rerender(provider(null))
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.codes).toBe('')
  expect(wl().dataset.loading).toBe('false')

  await act(async () => {
    pendingA.resolve([row('600000', '合成A'), row('300750', '合成B')])
  })
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.codes).toBe('')
  expect(wl().dataset.error).toBe('')
  expect(wl().dataset.loading).toBe('false')
  expect(wl().dataset.watched).toBe('false')
  view.unmount()
})

test('N14b 自选：A pending → 登出，迟到失败不得写入 error/loading', async () => {
  const pendingA = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValue(pendingA.promise)
  const view = render(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))
  view.rerender(provider(null))

  await act(async () => {
    pendingA.reject(new Error('late watchlist boom'))
  })
  expect(wl().dataset.error).toBe('')
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.loading).toBe('false')
  view.unmount()
})

test('N15a 自选：A→B 换账号，A 迟到成功/失败与 finally 都不覆盖 B 当前状态', async () => {
  const pendingA = deferred<WatchlistRow[]>()
  const pendingB = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValueOnce(pendingA.promise).mockReturnValueOnce(pendingB.promise)
  const view = render(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))

  view.rerender(provider(ME_B))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(2))
  expect(wl().dataset.loading).toBe('true')

  // 旧 A 先返回：不得把 A 的行或 loading=false 写到 B 的请求上
  await act(async () => {
    pendingA.resolve([row('600000', 'A自选')])
  })
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.codes).toBe('')
  expect(wl().dataset.loading).toBe('true')

  await act(async () => {
    pendingB.resolve([row('300750', 'B自选')])
  })
  expect(wl().dataset.rows).toBe('300750:B自选')
  expect(wl().dataset.codes).toBe('300750')
  expect(wl().dataset.loading).toBe('false')
  expect(wl().dataset.error).toBe('')

  // 旧 A 的迟到失败也不能覆盖 B
  const pendingA2 = deferred<WatchlistRow[]>()
  const pendingB2 = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValueOnce(pendingA2.promise).mockReturnValueOnce(pendingB2.promise)
  view.rerender(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(3))
  view.rerender(provider(ME_B))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(4))
  await act(async () => {
    pendingB2.resolve([row('000001', 'B新自选')])
  })
  expect(wl().dataset.rows).toBe('000001:B新自选')
  await act(async () => {
    pendingA2.reject(new Error('stale A failure'))
  })
  expect(wl().dataset.rows).toBe('000001:B新自选')
  expect(wl().dataset.error).toBe('')
  expect(wl().dataset.loading).toBe('false')
  view.unmount()
})

test('N16 自选：同用户连续 refresh latest-wins（旧成功/旧失败/旧 finally 均不得覆盖）', async () => {
  const p1 = deferred<WatchlistRow[]>()
  const p2 = deferred<WatchlistRow[]>()
  const p3 = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValueOnce(p1.promise).mockReturnValueOnce(p2.promise).mockReturnValueOnce(p3.promise)
  const view = render(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))
  await act(async () => {
    p1.resolve([row('600000', '初始')])
  })
  expect(wl().dataset.rows).toBe('600000:初始')
  expect(wl().dataset.watched).toBe('true')

  // 两次增删事件触发连续刷新，后发 p3 晚返回；先到的 p2 必须忽略（含 finally loading）
  await act(async () => {
    window.dispatchEvent(new Event('fupan:watchlist-changed'))
    window.dispatchEvent(new Event('fupan:watchlist-changed'))
  })
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(3))
  await act(async () => {
    p2.resolve([row('600000', '过期快照'), row('111111', '旧加入')])
  })
  expect(wl().dataset.rows).toBe('600000:初始')
  expect(wl().dataset.loading).toBe('true')
  await act(async () => {
    p3.resolve([row('600000', '最新'), row('300750', '新加入')])
  })
  expect(wl().dataset.rows).toBe('600000:最新,300750:新加入')
  expect(wl().dataset.loading).toBe('false')
  expect(wl().dataset.error).toBe('')

  // 再一次：旧失败 p4 晚于新成功 p5 返回，不得覆盖 error/rows
  const p4 = deferred<WatchlistRow[]>()
  const p5 = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValueOnce(p4.promise).mockReturnValueOnce(p5.promise)
  await act(async () => {
    window.dispatchEvent(new Event('fupan:watchlist-changed'))
    window.dispatchEvent(new Event('fupan:watchlist-changed'))
  })
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(5))
  await act(async () => {
    p5.resolve([row('600000', '最新2'), row('888888', '新加入2')])
  })
  await act(async () => {
    p4.reject(new Error('stale refresh failure'))
  })
  expect(wl().dataset.rows).toBe('600000:最新2,888888:新加入2')
  expect(wl().dataset.error).toBe('')
  expect(wl().dataset.loading).toBe('false')
  view.unmount()
})

test('N17a 多标签 auth 信号（logout-start）立即遮蔽自选并忽略迟到响应', async () => {
  const pendingA = deferred<WatchlistRow[]>()
  mocks.authMe.mockResolvedValue(ME_A)
  mocks.watchlist.mockReturnValue(pendingA.promise)
  render(<RealAuthApp />)
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))
  expect(wl().dataset.loading).toBe('true')

  act(() => {
    window.dispatchEvent(
      new StorageEvent('storage', {
        key: AUTH_EVENT_KEY,
        newValue: JSON.stringify({ type: 'logout-start', at: Date.now() }),
      }),
    )
  })
  await waitFor(() => expect(wl().dataset.loading).toBe('false'))
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.codes).toBe('')

  await act(async () => {
    pendingA.resolve([row('600000', 'A迟到')])
  })
  expect(wl().dataset.rows).toBe('')
  expect(wl().dataset.codes).toBe('')
  expect(wl().dataset.error).toBe('')
  expect(wl().dataset.watched).toBe('false')
})

test('N17b Provider 卸载后迟到响应不再写入；重挂只显示新身份数据；正常共享 GET/星标保持', async () => {
  const pendingA = deferred<WatchlistRow[]>()
  mocks.watchlist.mockReturnValueOnce(pendingA.promise)
  const first = render(provider(ME_A))
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(1))
  first.unmount()

  await act(async () => {
    pendingA.resolve([row('600000', '卸载后迟到')])
  })

  mocks.watchlist.mockResolvedValueOnce([row('300750', 'B唯一')])
  const second = render(provider(ME_B))
  await waitFor(() => expect(wl().dataset.rows).toBe('300750:B唯一'))
  expect(wl().dataset.rows).not.toContain('600000')
  expect(mocks.watchlist).toHaveBeenCalledTimes(2)
  second.unmount()

  // 正常共享行为：登录一份 GET，增删事件刷新一次，★ 命中不变
  mocks.watchlist.mockReset()
  mocks.watchlist.mockResolvedValue([row('600000', '正常自选')])
  const third = render(provider(ME_A))
  await waitFor(() => expect(wl().dataset.rows).toBe('600000:正常自选'))
  expect(mocks.watchlist).toHaveBeenCalledTimes(1)
  expect(wl().dataset.watched).toBe('true')
  await act(async () => {
    window.dispatchEvent(new Event('fupan:watchlist-changed'))
  })
  await waitFor(() => expect(mocks.watchlist).toHaveBeenCalledTimes(2))
  expect(wl().dataset.watched).toBe('true')
  third.unmount()
})
