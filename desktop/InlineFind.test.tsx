import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import { InlineFind } from './InlineFind'
import type { FindRow, MarianaDesktopApi } from './shared'

const findPage = vi.fn<MarianaDesktopApi['backend']['findPage']>()
const findAction = vi.fn<MarianaDesktopApi['backend']['findAction']>()

function row(key: string, number = 1): FindRow {
  return { key, number, title: key, detail: 'Album', mediaId: key, liked: false, blocked: false, canLike: true }
}

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] })
  vi.stubGlobal('mariana', { backend: { findPage, findAction } })
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  vi.useRealTimers()
  findPage.mockReset()
  findAction.mockReset()
})

const tick = async () => {
  await act(async () => { await vi.advanceTimersByTimeAsync(110) })
}

describe('Inline recording search', () => {
  it('ignores a late response after a different query mounts', async () => {
    let finish!: (value: { ok: true; total: number; rows: FindRow[] }) => void
    findPage.mockImplementationOnce(() => new Promise<Awaited<ReturnType<typeof findPage>>>(resolve => { finish = resolve }))
      .mockResolvedValueOnce({ ok: true, total: 1, rows: [row('Second')] })
    const view = render(<InlineFind line="find first" playback={null} />)
    await tick()
    expect(findPage).toHaveBeenCalledWith('find first', 0)
    view.rerender(<InlineFind line="find second" playback={null} />)
    await tick()
    expect(findPage).toHaveBeenLastCalledWith('find second', 0)
    await act(async () => { finish({ ok: true, total: 1, rows: [row('First')] }) })
    expect(screen.getByText('Second')).toBeVisible()
    expect(screen.queryByText('First')).toBeNull()
    view.rerender(<InlineFind line="find " playback={null} />)
    fireEvent.scroll(screen.getByRole('list'))
    await tick()
    expect(screen.queryByText('Second')).toBeNull()
    expect(screen.getByRole('status')).toHaveTextContent('Type a title, artist or album')
    expect(findPage).toHaveBeenCalledTimes(2)
  })

  it('retries at the same offset and deduplicates results within and across pages', async () => {
    findPage.mockRejectedValueOnce(new Error('Offline'))
      .mockResolvedValueOnce({ ok: true, total: 4, rows: [row('Echo'), row('Echo', 2)] })
      .mockResolvedValueOnce({ ok: true, total: 4, rows: [row('Echo', 3), row('Next', 4)] })
    render(<InlineFind line="find album" playback={null} />)
    await tick()
    expect(screen.getByRole('status')).toHaveTextContent('Offline')
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Retry search' })) })
    expect(screen.getByText('Echo')).toBeVisible()
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Show more' })) })
    expect(findPage.mock.calls).toEqual([['find album', 0], ['find album', 0], ['find album', 2]])
    expect(screen.getByText('Echo')).toBeVisible()
    expect(screen.getByText('Next')).toBeVisible()
    expect(screen.queryByRole('button', { name: 'Show more' })).toBeNull()
  })

  it('reloads the same query from zero after removing a favourite', async () => {
    const line = 'find album --in favourites'
    findPage.mockResolvedValueOnce({ ok: true, total: 1, rows: [{ ...row('Artist'), liked: true }] })
      .mockResolvedValueOnce({ ok: true, total: 0, rows: [] })
    findAction.mockResolvedValueOnce({ ok: true })
    render(<InlineFind line={line} playback={null} />)
    await tick()
    await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Unlike · Artist', pressed: true })) })
    expect(findAction).toHaveBeenCalledWith(line, 1, 'Artist', 'unlike')
    await tick()
    expect(findPage.mock.calls).toEqual([[line, 0], [line, 0]])
    expect(screen.getByRole('status')).toHaveTextContent('No matching recordings')
    expect(screen.queryByText('Artist')).toBeNull()
  })
})
