import { act, cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import MiniPlayerApp from './MiniPlayerApp'
import { projectMiniPlayerControls } from './miniPlayerControls'
import type { MarianaMiniPlayerApi, MiniPlayerSnapshot, PlaybackStatus } from './shared'

const showMain = vi.fn(async () => undefined)
const hide = vi.fn(async () => undefined)
const play = vi.fn(async () => ({ ok: true }))
const pause = vi.fn(async () => ({ ok: true }))
const downloadCurrent = vi.fn(async () => ({ ok: true }))
const downloadStatus = vi.fn(async () => ({ ok: true }))
const previous = vi.fn(async () => ({ ok: true }))
const next = vi.fn(async () => ({ ok: true }))
const seek = vi.fn<(mediaId: string, targetSeconds: number) => Promise<{ ok: boolean; error?: string }>>()
let snapshot: MiniPlayerSnapshot
let receiveSnapshot: ((next: MiniPlayerSnapshot) => void) | undefined

beforeEach(() => {
  showMain.mockClear()
  hide.mockClear()
  play.mockClear()
  pause.mockClear()
  downloadCurrent.mockClear()
  downloadStatus.mockClear()
  previous.mockClear()
  next.mockClear()
  seek.mockReset().mockResolvedValue({ ok: true })
  receiveSnapshot = undefined
  snapshot = { ready: false, diagnostic: null, playback: null }
  const api: MarianaMiniPlayerApi = {
    videoStatus: async () => ({ ok: true }),
    videoConfigure: async () => ({ ok: true }),
    videoFilter: async () => ({ ok: true }),
    videoCaptionFile: async () => ({ ok: true }),
    videoCaptionSelect: async () => ({ ok: true }),
    videoCaptionLanguages: async () => ({ ok: true }),
    videoCaptionAutomatic: async () => ({ ok: true }),
    videoCaptionConfigure: async () => ({ ok: true }),
    videoAudioOffset: async () => ({ ok: true }),
    snapshot: async () => snapshot,
    onSnapshot: (callback) => {
      receiveSnapshot = callback
      return () => { receiveSnapshot = undefined }
    },
    play,
    pause,
    previous,
    next,
    seek,
    downloadCurrent,
    downloadStatus,
    showMain,
    hide,
    platform: 'win32',
  }
  Object.defineProperty(window, 'marianaMini', { configurable: true, value: api })
})

const playbackStatus = (overrides: Partial<PlaybackStatus> = {}): PlaybackStatus => ({
  schema_version: 8,
  state: 'playing',
  display_state: 'Playing',
  media_id: 'track-1',
  title: 'Track',
  artist: 'Artist',
  source: 'local',
  position_seconds: 10,
  duration_seconds: 100,
  percent: 10,
  buffered_seconds: 2,
  finite: true,
  live: false,
  seekable: true,
  library_index: 1,
  queue_position: 2,
  queue_count: 3,
  favorite: { available: true, is_favorite: false, toggle_enabled: true, unavailable_reason: null, rating: 0, maximum: 5 },
  chapter: null,
  chapter_markers: [],
  replaygain_db: 0,
  live_leveling: false,
  safe_error: null,
  policy: { blocked: false, playable: true, unavailable_reason: null },
  region: { active: false, start_seconds: null, end_seconds: null },
  ...overrides,
})

afterEach(cleanup)

describe('Mini-player lifecycle surface', () => {
  it('selects play or pause strictly from the authoritative playback state', () => {
    expect(projectMiniPlayerControls({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ state: 'playing' }),
    }).toggleAction).toBe('pause')
    expect(projectMiniPlayerControls({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ state: 'paused' }),
    }).toggleAction).toBe('play')
  })

  it('disables controls when the backend or action state is unavailable', () => {
    const unavailable = projectMiniPlayerControls({
      ready: false,
      diagnostic: null,
      playback: playbackStatus(),
    })
    expect(unavailable.toggleAction).toBeNull()
    expect(unavailable.previousEnabled).toBe(false)
    expect(unavailable.nextEnabled).toBe(false)

    const invalidState = projectMiniPlayerControls({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ state: 'buffering' }),
    })
    expect(invalidState.toggleAction).toBeNull()
    expect(invalidState.previousEnabled).toBe(false)
    expect(invalidState.nextEnabled).toBe(false)

    const firstQueueItem = projectMiniPlayerControls({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ queue_position: 1, queue_count: 3 }),
    })
    expect(firstQueueItem.previousEnabled).toBe(false)
    expect(firstQueueItem.nextEnabled).toBe(true)

    const lastQueueItem = projectMiniPlayerControls({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ queue_position: 3, queue_count: 3 }),
    })
    expect(lastQueueItem.previousEnabled).toBe(true)
    expect(lastQueueItem.nextEnabled).toBe(false)
  })

  it('sends pause, previous, and next through only their narrow preload methods', async () => {
    snapshot = { ready: true, diagnostic: null, playback: playbackStatus() }
    render(<MiniPlayerApp />)
    const pauseButton = await screen.findByRole('button', { name: 'Pause' })
    await waitFor(() => expect(pauseButton).toBeEnabled())

    fireEvent.click(pauseButton)
    await waitFor(() => expect(pause).toHaveBeenCalledWith('track-1'))
    await waitFor(() => expect(pauseButton).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
    await waitFor(() => expect(previous).toHaveBeenCalledWith('track-1'))
    await waitFor(() => expect(screen.getByRole('button', { name: 'Next' })).toBeEnabled())
    fireEvent.click(screen.getByRole('button', { name: 'Next' }))
    await waitFor(() => expect(next).toHaveBeenCalledWith('track-1'))
    expect(play).not.toHaveBeenCalled()
  })

  it('sends play only for a paused projection', async () => {
    snapshot = { ready: true, diagnostic: null, playback: playbackStatus({ state: 'paused' }) }
    render(<MiniPlayerApp />)
    const playButton = await screen.findByRole('button', { name: 'Play' })
    await waitFor(() => expect(playButton).toBeEnabled())

    fireEvent.click(playButton)

    await waitFor(() => expect(play).toHaveBeenCalledWith('track-1'))
    expect(pause).not.toHaveBeenCalled()
  })

  it('sends the seekbar target for the shown recording and follows authoritative updates', async () => {
    let finishSeek: ((result: { ok: boolean }) => void) | undefined
    seek.mockImplementationOnce(() => new Promise((resolve) => { finishSeek = resolve }))
    snapshot = { ready: true, diagnostic: null, playback: playbackStatus({ state: 'paused' }) }
    render(<MiniPlayerApp />)
    const track = await screen.findByRole('button', { name: 'Seek playback position' })
    vi.spyOn(track, 'getBoundingClientRect').mockReturnValue({
      x: 10, y: 0, left: 10, right: 210, width: 200, height: 24, top: 0, bottom: 24,
      toJSON: () => ({}),
    })
    fireEvent.click(track, { clientX: 84.5, detail: 1 })
    expect(seek).toHaveBeenCalledExactlyOnceWith('track-1', 37.25)
    expect(track).toBeDisabled()
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '10%')
    await act(async () => {
      receiveSnapshot?.({ ...snapshot, playback: playbackStatus({ state: 'paused', position_seconds: 37.25, percent: 37.25 }) })
      finishSeek?.({ ok: true })
    })
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuetext', '37%')
    expect(track).toBeEnabled()
  })

  it('releases a pending seek after backend loss even if the media ID survives', async () => {
    let finish!: (value: { ok: boolean; error?: string }) => void
    seek.mockImplementationOnce(() => new Promise(resolve => { finish = resolve }))
    snapshot = { ready: true, diagnostic: null, playback: playbackStatus({ state: 'paused' }) }
    render(<MiniPlayerApp />)
    const track = await screen.findByRole('button', { name: 'Seek playback position' })
    vi.spyOn(track, 'getBoundingClientRect').mockReturnValue({
      x: 0, y: 0, left: 0, right: 100, width: 100, height: 24, top: 0, bottom: 24, toJSON: () => ({}),
    })
    fireEvent.click(track, { clientX: 50, detail: 1 })
    expect(track).toBeDisabled()
    act(() => receiveSnapshot?.({ ...snapshot, ready: false }))
    act(() => receiveSnapshot?.(snapshot))
    expect(screen.getByRole('button', { name: 'Seek playback position' })).toBeEnabled()
    await act(async () => finish({ ok: false, error: 'Stale seek' }))
    expect(screen.queryByText('Stale seek')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Play' })).toBeEnabled()
  })

  it('restores its safe snapshot and receives lifecycle updates', async () => {
    render(<MiniPlayerApp />)

    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Waiting for backend')
    await waitFor(() => expect(receiveSnapshot).toBeDefined())
    act(() => receiveSnapshot?.({ ready: false, diagnostic: 'Backend unavailable', playback: null }))
    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Backend unavailable')
  })

  it('does not let a delayed initial snapshot replace a newer streamed state', async () => {
    let resolveInitial: ((value: MiniPlayerSnapshot) => void) | undefined
    window.marianaMini.snapshot = () => new Promise((resolve) => { resolveInitial = resolve })
    render(<MiniPlayerApp />)
    await waitFor(() => expect(receiveSnapshot).toBeDefined())

    act(() => receiveSnapshot?.({ ready: false, diagnostic: 'Current backend state', playback: null }))
    await act(async () => resolveInitial?.({ ready: false, diagnostic: 'Stale initial state', playback: null }))

    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Current backend state')
  })

  it('keeps the newest video revision only within the current recording', async () => {
    render(<MiniPlayerApp />)
    await waitFor(() => expect(receiveSnapshot).toBeDefined())
    const send = (id: string, revision: number, state: 'preparing' | 'off') =>
      act(() => receiveSnapshot?.({ ready: true, diagnostic: null, playback: playbackStatus({media_id: id}),
        video: {revision, state, media_id: id, handle: null, error: null, position_seconds: 10, playing: false,
          audio_offset_ms: 0, captions: {available: false, enabled: false, label: null, source: null,
            auto_status: 'idle', offset_ms: 0, text: null}},
      }))
    send('track-1', 3, 'preparing')
    expect(screen.getByRole('main')).toHaveClass('is-video')
    send('track-1', 2, 'off')
    expect(screen.getByRole('main')).toHaveClass('is-video')
    send('track-2', 1, 'off')
    expect(screen.getByRole('main')).not.toHaveClass('is-video')
  })

  it('ignores malformed Mini-player projections and renders only allowlisted fields', async () => {
    render(<MiniPlayerApp />)
    await waitFor(() => expect(receiveSnapshot).toBeDefined())

    act(() => receiveSnapshot?.({
      ready: true,
      diagnostic: null,
      playback: {
        ...playbackStatus({ title: 'Safe Mini-player track' }),
        original_uri: 'https://signed.invalid/media?token=secret',
      } as PlaybackStatus,
    }))
    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Safe Mini-player track')
    expect(screen.getByLabelText('Playback status')).not.toHaveTextContent('signed.invalid')

    act(() => receiveSnapshot?.({
      ready: true,
      diagnostic: null,
      playback: playbackStatus({ title: 'C:\\Users\\Name\\private.mp3' }),
    }))
    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Safe Mini-player track')
    expect(play).not.toHaveBeenCalled()
    expect(pause).not.toHaveBeenCalled()
    expect(previous).not.toHaveBeenCalled()
    expect(next).not.toHaveBeenCalled()
  })

  it('closes the keyboard guide before hiding the Mini-player', () => {
    render(<MiniPlayerApp />)
    fireEvent.keyDown(window, { key: '/', ctrlKey: true })
    expect(screen.getByRole('dialog', {name: 'Keyboard shortcuts'})).toBeVisible()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(screen.queryByRole('dialog')).toBeNull()
    expect(hide).not.toHaveBeenCalled()
    fireEvent.keyDown(window, { key: 'Escape' })
    expect(hide).toHaveBeenCalledOnce()
  })

  it('shows the main window and hides through narrow lifecycle actions', () => {
    render(<MiniPlayerApp />)

    fireEvent.click(screen.getByRole('button', { name: 'Show Mariana' }))
    fireEvent.click(screen.getByRole('button', { name: 'Hide Mini-player' }))
    fireEvent.keyDown(window, { key: 'Escape' })

    expect(showMain).toHaveBeenCalledOnce()
    expect(hide).toHaveBeenCalledTimes(2)
  })
})
