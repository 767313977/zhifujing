import { afterEach, expect, test, vi } from 'vitest'
import { copyText } from '../clipboard'

afterEach(() => {
  delete (document as unknown as { execCommand?: unknown }).execCommand
  document.body.innerHTML = ''
  window.getSelection()?.removeAllRanges()
  vi.restoreAllMocks()
})

function stubExecCommand(impl: () => boolean) {
  const exec = vi.fn(impl)
  Object.defineProperty(document, 'execCommand', { configurable: true, value: exec })
  return exec
}

test('复制成功返回 true，临时 textarea 不残留', () => {
  const exec = stubExecCommand(() => true)
  expect(copyText('002077\n002843')).toBe(true)
  expect(exec).toHaveBeenCalledWith('copy')
  expect(document.querySelectorAll('textarea')).toHaveLength(0)
})

test('execCommand 返回 false 时如实返回失败', () => {
  stubExecCommand(() => false)
  expect(copyText('002077')).toBe(false)
  expect(document.querySelectorAll('textarea')).toHaveLength(0)
})

test('execCommand 抛异常时返回失败且清理节点', () => {
  stubExecCommand(() => {
    throw new Error('denied')
  })
  expect(copyText('002077')).toBe(false)
  expect(document.querySelectorAll('textarea')).toHaveLength(0)
})

test('复制后焦点回到原来的元素', () => {
  stubExecCommand(() => true)
  const button = document.createElement('button')
  button.textContent = '复制'
  document.body.appendChild(button)
  button.focus()

  copyText('002077')

  expect(document.activeElement).toBe(button)
})

test('复制后恢复用户原有的选区', () => {
  stubExecCommand(() => true)
  const div = document.createElement('div')
  div.textContent = 'hello world'
  document.body.appendChild(div)
  const range = document.createRange()
  range.setStart(div.firstChild!, 0)
  range.setEnd(div.firstChild!, 5)
  const selection = window.getSelection()!
  selection.removeAllRanges()
  selection.addRange(range)

  copyText('002077')

  expect(window.getSelection()?.toString()).toBe('hello')
})
