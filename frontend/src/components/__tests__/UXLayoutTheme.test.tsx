import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { useEffect, useState } from 'react'
import type { ReactNode } from 'react'
import { MemoryRouter, Route, Routes } from 'react-router-dom'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { CHART } from '../../lib/chart'
import { AuthContext } from '../../lib/authContext'
import { ThemeProvider } from '../../lib/theme'
import Layout from '../Layout'
import NotFound from '../../pages/NotFound'
import { useChartThemeVersion } from '../ChartFrame'

function authValue(isAdmin = false) {
  return {
    me: { id: 1, username: isAdmin ? 'admin' : 'member', is_admin: isAdmin },
    checking: false,
    setUser: () => {},
    sessionExpired: false,
    logout: async () => true,
    logoutPending: false,
    retryLogout: async () => true,
    waitForLogoutIdle: async () => ({ status: 'clear' as const, live: 0, stale: 0 }),
  }
}

function mountAt(path: string, isAdmin = false, children?: ReactNode) {
  const content = children ?? (
    <Layout>
      <div>内容</div>
    </Layout>
  )
  return render(
    <MemoryRouter initialEntries={[path]}>
      <AuthContext.Provider value={authValue(isAdmin) as never}>
        <ThemeProvider>{content}</ThemeProvider>
      </AuthContext.Provider>
    </MemoryRouter>,
  )
}

beforeEach(() => {
  document.documentElement.dataset.theme = 'light'
  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: false,
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })),
  )
})

afterEach(() => {
  vi.unstubAllGlobals()
})

test('A05：管理员与普通用户导航分组差异可见', () => {
  const adminView = mountAt('/', true)
  expect(screen.getByRole('button', { name: /系统/ })).toBeTruthy()
  adminView.unmount()
  mountAt('/', false)
  expect(screen.queryByRole('button', { name: /系统/ })).toBeNull()
})

test('A05：精确匹配不误高亮父入口，返回旧页与未知路由有回首页入口', () => {
  const view = mountAt('/patterns/track')
  const patterns = screen.getByRole('link', { name: '形态选股' })
  expect(patterns.getAttribute('aria-current')).toBeNull()
  fireEvent.click(screen.getByRole('button', { name: /选股/ }))
  const track = within(screen.getByRole('menu')).getByRole('menuitem', { name: '胜率跟踪' })
  expect(track.getAttribute('aria-current')).toBe('page')
  view.unmount()

  mountAt(
    '/no-such-page',
    false,
    <Routes>
      <Route path="/" element={<div>首页内容</div>} />
      <Route path="*" element={<NotFound />} />
    </Routes>,
  )
  expect(screen.getByText('页面不存在')).toBeTruthy()
  fireEvent.click(screen.getByRole('link', { name: /回首页/ }))
  expect(screen.getByText('首页内容')).toBeTruthy()
})

function StatefulChild({ onMount }: { onMount: () => void }) {
  const [value, setValue] = useState('草稿')
  useEffect(() => {
    onMount()
  }, [onMount])
  return <input aria-label="草稿输入" value={value} onChange={(e) => setValue(e.target.value)} />
}

function ChartProbe() {
  const version = useChartThemeVersion()
  return (
    <span data-testid="chart-color" data-version={version}>
      {CHART.fg}
    </span>
  )
}

test('A11：切主题不重挂内容（输入保留），图表展示层随 data-theme 刷新', async () => {
  const mounts = vi.fn()
  render(
    <MemoryRouter>
      <AuthContext.Provider value={authValue() as never}>
        <ThemeProvider>
          <Layout>
            <StatefulChild onMount={mounts} />
            <ChartProbe />
          </Layout>
        </ThemeProvider>
      </AuthContext.Provider>
    </MemoryRouter>,
  )
  const input = screen.getByLabelText('草稿输入') as HTMLInputElement
  fireEvent.change(input, { target: { value: '未保存草稿' } })
  expect(mounts).toHaveBeenCalledTimes(1)
  expect(screen.getByTestId('chart-color').textContent).toBe('#1f2328')

  fireEvent.click(screen.getByRole('button', { name: '切换到深色模式' }))
  await waitFor(() => expect(document.documentElement.dataset.theme).toBe('dark'))
  // 主内容树保持稳定：输入不丢、不重挂
  expect((screen.getByLabelText('草稿输入') as HTMLInputElement).value).toBe('未保存草稿')
  expect(mounts).toHaveBeenCalledTimes(1)
  // 图表颜色随后刷新为深色主题
  await waitFor(() =>
    expect(screen.getByTestId('chart-color').textContent).toBe('#d4dce2'),
  )
})

test('A10：分组菜单支持方向键、Esc 关闭并回焦按钮', async () => {
  mountAt('/')
  const trigger = screen.getByRole('button', { name: /选股/ })
  fireEvent.click(trigger)
  const menu = screen.getByRole('menu')
  await waitFor(() => expect(document.activeElement?.textContent).toBe('选股池'))
  fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowDown' })
  expect((document.activeElement as HTMLElement).textContent).toBe('研究工作台')
  fireEvent.keyDown(document.activeElement as Element, { key: 'ArrowUp' })
  expect((document.activeElement as HTMLElement).textContent).toBe('选股池')
  fireEvent.keyDown(menu, { key: 'Escape' })
  expect(screen.queryByRole('menu')).toBeNull()
  expect(document.activeElement).toBe(trigger)
})

test('A10：手机抽屉 Tab 闭环、Esc 回焦、滚动锁恢复、跨断点自动关闭', async () => {
  mountAt('/')
  const trigger = screen.getByRole('button', { name: '打开导航菜单' })
  trigger.focus()
  fireEvent.click(trigger)
  const dialog = screen.getByRole('dialog')
  expect(document.body.style.overflow).toBe('hidden')
  const focusables = dialog.querySelectorAll<HTMLElement>(
    'a[href], button:not([disabled]), input:not([disabled]), select:not([disabled]), textarea:not([disabled]), [tabindex]:not([tabindex="-1"])',
  )
  const first = focusables[0]
  const last = focusables[focusables.length - 1]
  last.focus()
  fireEvent.keyDown(document, { key: 'Tab' })
  expect(document.activeElement).toBe(first)
  fireEvent.keyDown(document, { key: 'Tab', shiftKey: true })
  expect(document.activeElement).toBe(last)

  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => ({
      matches: query.includes('1024'),
      media: query,
      addEventListener: () => {},
      removeEventListener: () => {},
      addListener: () => {},
      removeListener: () => {},
      dispatchEvent: () => false,
    })),
  )
  fireEvent(window, new Event('resize'))
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(document.body.style.overflow).toBe('')
  expect(document.activeElement).toBe(trigger)

  fireEvent.click(trigger)
  await screen.findByRole('dialog')
  fireEvent.keyDown(document, { key: 'Escape' })
  await waitFor(() => expect(screen.queryByRole('dialog')).toBeNull())
  expect(document.activeElement).toBe(trigger)
})
