import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest'
import App from './App'
import {
  trimDisplayCells,
  type BackendEvent,
  type BackendSnapshot,
  type CommandCatalogResult,
  type FavoriteToggleResult,
  type PlaybackStatus,
  type SeekResult,
} from './shared'

vi.mock('./TerminalSurface', () => ({ TerminalSurface: () => <div data-testid="terminal" /> }))

const write = vi.fn()
const check = vi.fn(async () => undefined)
const install = vi.fn(async () => undefined)
const restart = vi.fn(async () => undefined)
const closeApp = vi.fn(async () => undefined)
const showMiniPlayer = vi.fn(async () => undefined)
const toggleFavorite = vi.fn(async (): Promise<FavoriteToggleResult> => ({ ok: true }))
const seek = vi.fn(async (): Promise<SeekResult> => ({ ok: true }))
const applyTheme = vi.fn(async (args: string[]) => ({ ok: true, palette: { name: args[0], colors: {} } }))
const homepageOpen = vi.fn(async () => ({ ok: true }))
const homepageRefresh = vi.fn(async () => ({ ok: true }))
const homepageConfigure = vi.fn(async () => ({ ok: true }))
const offlineHome = {
  schema_version: 2 as const, show_on_startup: true, online_enabled: false, state: 'offline' as const,
  refreshed_at: null, safe_message: null,
  sections: [{ key: 'culture', title: 'Music, art, and culture', items: [] }],
}
const safeCommandCatalog: CommandCatalogResult = {
  ok: true,
  catalog: {
    schema_version: 1,
    entries: [
      {
        key: 'pause', canonical: 'pause', category: 'Playback', summary: 'Pause playback', risk: 'state-changing',
        aliases: [], forms: [], availability: [],
      },
      {
        key: 'play', canonical: 'play', category: 'Playback', summary: 'Play library media', risk: 'state-changing',
        aliases: [], forms: [], availability: ['indexed-library'],
      },
      {
        key: 'playlist', canonical: 'playlist', category: 'Playlists', summary: 'Manage playlists', risk: 'state-changing',
        aliases: [], forms: [], availability: [],
      },
    ],
  },
}
const commandCatalog = vi.fn(async (): Promise<CommandCatalogResult> => safeCommandCatalog)
const listeners = new Set<(event: BackendEvent) => void>()
const backendEvent = (event: BackendEvent) => { for (const listener of [...listeners]) listener(event) }
let updateEvent: ((event: { state: string; version?: string; safeToInstall?: boolean; percent?: number }) => void) | undefined
let exitEvent: ((event: { code: number; intentional: boolean }) => void) | undefined
let backendSnapshot: BackendSnapshot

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
  library_index: null,
  queue_position: 1,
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

beforeEach(() => {
  localStorage.clear()
  write.mockClear()
  check.mockClear()
  install.mockClear()
  restart.mockClear()
  closeApp.mockClear()
  showMiniPlayer.mockClear()
  toggleFavorite.mockClear()
  toggleFavorite.mockResolvedValue({ ok: true })
  applyTheme.mockClear()
  homepageOpen.mockClear()
  homepageRefresh.mockClear()
  homepageConfigure.mockClear()
  seek.mockClear()
  seek.mockResolvedValue({ ok: true })
  commandCatalog.mockReset()
  commandCatalog.mockResolvedValue(safeCommandCatalog)
  listeners.clear()
  updateEvent = undefined
  exitEvent = undefined
  backendSnapshot = {
    ready: true,
    diagnostic: null,
    desktopNotice: null,
    closeButtonBehavior: 'tray',
    playbackState: 'idle',
    sleepActive: false,
    playback: null,
  }
  Object.defineProperty(window, 'mariana', {
    configurable: true,
    value: {
      terminal: { write, resize: vi.fn(), restart, history: async () => '', onData: () => () => {}, onExit: (callback: typeof exitEvent) => { exitEvent = callback; return () => {} } },
      backend: {
        snapshot: async () => backendSnapshot,
        commandCatalog,
        toggleFavorite,
        seek,
        applyTheme, homepageOpen, homepageRefresh, homepageConfigure,
        onEvent: (callback: typeof backendEvent) => {
          listeners.add(callback)
          return () => { listeners.delete(callback) }
        },
        lyricsStatus: async () => ({ ok: true }),
      },
      updates: { check, install, onState: (callback: typeof updateEvent) => { updateEvent = callback; return () => {} } },
      app: { close: closeApp, showMiniPlayer },
      openExternal: vi.fn(),
      platform: 'win32',
    },
  })
})

afterEach(cleanup)

describe('Mariana desktop shell', () => {
  it('opens Home from the existing startup preference and does not reopen on a passive update', async () => {
    backendSnapshot.homepage = offlineHome
    render(<App />)
    const home = await screen.findByRole('region', { name: 'Mariana Flow' })
    expect(within(home).getByRole('heading', { name: 'Mariana Home' })).toBeVisible()
    await within(home).findByRole('button', { name: 'Enable online discovery' })
    expect(within(home).getByRole('button', { name: 'Refresh' })).toBeDisabled()
    fireEvent.click(within(home).getByRole('button', { name: 'Settings' }))
    fireEvent.click(within(home).getByRole('checkbox', { name: 'Enable online discovery' }))
    await waitFor(() => expect(homepageConfigure).toHaveBeenCalledWith('online', true))
    fireEvent.click(within(home).getByRole('button', { name: 'Commands' }))
    act(() => backendEvent?.({ event: 'homepage', timestamp: Date.now(), payload: offlineHome }))
    expect(screen.queryByRole('region', { name: 'Mariana Flow' })).not.toBeInTheDocument()
  })

  it('honors startup off and opens Home on the explicit native event', async () => {
    const manual = { ...offlineHome, show_on_startup: false, online_enabled: true, state: 'ready' as const }
    backendSnapshot.homepage = manual
    render(<App />)
    const open = screen.getByRole('button', { name: 'Flow' })
    await waitFor(() => expect(open).toHaveAttribute('aria-pressed', 'false'))
    expect(screen.queryByRole('region', { name: 'Mariana Flow' })).not.toBeInTheDocument()
    fireEvent.click(open)
    expect(open).toHaveAttribute('aria-pressed', 'true')
    expect(screen.getByRole('region', { name: 'Mariana Flow' })).toBeVisible()
    fireEvent.click(screen.getByRole('button', { name: 'Console' }))
    expect(open).toHaveAttribute('aria-pressed', 'false')
    act(() => backendEvent?.({ event: 'homepage', timestamp: Date.now(), payload: { ...manual, open_requested: true } }))
    const home = await screen.findByRole('region', { name: 'Mariana Flow' })
    fireEvent.click(within(home).getByRole('button', { name: 'Refresh' }))
    await waitFor(() => expect(homepageRefresh).toHaveBeenCalledTimes(1))
  })

  it('renders display-only command suggestions from the typed catalog boundary', async () => {
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.focus(input)
    await waitFor(() => expect(commandCatalog).toHaveBeenCalledWith({ includeCompatibility: true }))
    const listbox = screen.getByRole('listbox', { name: 'Available commands' })
    await waitFor(() => expect(within(listbox).getAllByRole('option')).toHaveLength(3))
    expect(listbox).toBeVisible()
    expect(input).toHaveAttribute('aria-haspopup', 'listbox')
    expect(input).toHaveAttribute('aria-expanded', 'true')
    expect(input).toHaveAttribute('aria-controls', 'command-suggestion-list')
    expect(input).toHaveAttribute('aria-describedby', 'command-suggestion-status')
    expect(input).not.toHaveAttribute('aria-busy')
    expect(listbox).toHaveAttribute('id', 'command-suggestion-list')
    const options = within(listbox).getAllByRole('option')
    expect(options.map((option) => option.textContent)).toEqual([
      expect.stringContaining('pause'),
      expect.stringContaining('play'),
      expect.stringContaining('playlist'),
    ])
    expect(options.map((option) => option.getAttribute('aria-selected'))).toEqual(['true', 'false', 'false'])
    expect(input).toHaveAttribute('aria-activedescendant', options[0].id)
    expect(within(input.closest('header')!).getByRole('status')).toHaveTextContent('3 command suggestions. Enter runs your command. Tab completes.')
    expect(write).not.toHaveBeenCalled()
  })

  it('accepts a keyboard selection into the controlled field without executing or injecting terminal text', async () => {
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.change(input, { target: { value: 'pla' } })
    const listbox = screen.getByRole('listbox', { name: 'Available commands' })
    await within(listbox).findByText('Play library media')
    const options = within(listbox).getAllByRole('option')
    expect(options[0]).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(input, { key: 'ArrowUp' })
    expect(options[1]).toHaveAttribute('aria-selected', 'true')
    expect(input).toHaveAttribute('aria-activedescendant', options[1].id)
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(options[0]).toHaveAttribute('aria-selected', 'true')
    expect(input).toHaveAttribute('aria-activedescendant', options[0].id)
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    expect(options[1]).toHaveAttribute('aria-selected', 'true')
    fireEvent.keyDown(input, { key: 'Tab' })

    expect(input).toHaveValue('playlist')
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('listbox', { name: 'Available commands' })).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
    expect(toggleFavorite).not.toHaveBeenCalled()
    expect(seek).not.toHaveBeenCalled()

    fireEvent.change(input, { target: { value: 'pla' } })
    await within(screen.getByRole('listbox', { name: 'Available commands' })).findByText('Play library media')
    expect(commandCatalog).toHaveBeenCalledTimes(1)
  })

  it('sends the exact command once on Enter and clears the explorer', async () => {
    render(<App />)
    await screen.findByTitle('Backend: ready')
    const input = screen.getByRole('combobox', { name: 'Explore commands' })
    fireEvent.change(input, { target: { value: 'sleep status' } })
    expect(write).not.toHaveBeenCalled()
    fireEvent.keyDown(input, { key: 'Enter' })
    expect(input).toHaveValue('')
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(write.mock.calls).toEqual([['sleep status\r']])
  })

  it('reopens deterministically from the keyboard after Escape', async () => {
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.change(input, { target: { value: 'pla' } })
    await within(screen.getByRole('listbox', { name: 'Available commands' })).findByText('Play library media')
    fireEvent.keyDown(input, { key: 'Escape' })
    fireEvent.keyDown(input, { key: 'ArrowUp' })

    let listbox = screen.getByRole('listbox', { name: 'Available commands' })
    await waitFor(() => expect(within(listbox).getAllByRole('option')).toHaveLength(2))
    let options = within(listbox).getAllByRole('option')
    expect(options.at(-1)).toHaveAttribute('aria-selected', 'true')
    expect(input).toHaveAttribute('aria-activedescendant', options.at(-1)?.id)

    fireEvent.keyDown(input, { key: 'Escape' })
    fireEvent.keyDown(input, { key: 'ArrowDown' })
    listbox = screen.getByRole('listbox', { name: 'Available commands' })
    await waitFor(() => expect(within(listbox).getAllByRole('option')).toHaveLength(2))
    options = within(listbox).getAllByRole('option')
    expect(options[0]).toHaveAttribute('aria-selected', 'true')
    expect(input).toHaveAttribute('aria-activedescendant', options[0].id)
  })

  it('exposes safe loading and no-result states without a stale active option', async () => {
    let resolveCatalog: ((result: CommandCatalogResult) => void) | undefined
    commandCatalog.mockImplementationOnce(() => new Promise((resolve) => { resolveCatalog = resolve }))
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.focus(input)
    expect(await within(input.closest('header')!).findByRole('status')).toHaveTextContent('Loading command suggestions')
    expect(input).toHaveAttribute('aria-busy', 'true')
    expect(input).toHaveAttribute('aria-controls', 'command-suggestion-list')
    expect(input).not.toHaveAttribute('aria-activedescendant')
    expect(screen.getByRole('listbox', { name: 'Available commands' })).toHaveAttribute('aria-busy', 'true')
    let listbox = screen.getByRole('listbox', { name: 'Available commands' })
    expect(within(listbox).queryByRole('option')).not.toBeInTheDocument()

    await act(async () => { resolveCatalog?.(safeCommandCatalog) })
    await within(listbox).findByText('Pause playback')
    fireEvent.change(input, { target: { value: 'zzz' } })

    await waitFor(() => expect(within(input.closest('header')!).getByRole('status')).toHaveTextContent('No command suggestions'))
    expect(input).not.toHaveAttribute('aria-busy')
    expect(input).toHaveAttribute('aria-controls', 'command-suggestion-list')
    expect(input).not.toHaveAttribute('aria-activedescendant')
    listbox = screen.getByRole('listbox', { name: 'Available commands' })
    expect(listbox).not.toHaveAttribute('aria-busy')
    expect(within(listbox).queryByRole('option')).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
  })

  it('accepts a pointer selection into the controlled field without executing it', async () => {
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.change(input, { target: { value: 'pla' } })
    await screen.findByText('Play library media')
    const listbox = screen.getByRole('listbox', { name: 'Available commands' })
    fireEvent.click(within(listbox).getByText('Play library media').closest('[role="option"]') as HTMLElement)

    expect(input).toHaveValue('play')
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(screen.queryByRole('listbox', { name: 'Available commands' })).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
    expect(toggleFavorite).not.toHaveBeenCalled()
    expect(seek).not.toHaveBeenCalled()
  })

  it('rejects Tab completion while the visible projection is stale', async () => {
    let resolveCatalog: ((result: CommandCatalogResult) => void) | undefined
    commandCatalog.mockImplementationOnce(() => new Promise((resolve) => { resolveCatalog = resolve }))
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.focus(input)
    await screen.findByText('Loading command suggestions')
    fireEvent.change(input, { target: { value: 'pla' } })
    await screen.findByText('Loading command suggestions')
    fireEvent.keyDown(input, { key: 'Tab' })

    expect(input).toHaveValue('pla')
    expect(input).toHaveAttribute('aria-expanded', 'true')
    expect(input).not.toHaveAttribute('aria-activedescendant')
    expect(write).not.toHaveBeenCalled()
    await act(async () => { resolveCatalog?.(safeCommandCatalog) })
    expect(await within(screen.getByRole('listbox', { name: 'Available commands' })).findByText(
      'Play library media',
    )).toBeVisible()
  })

  it('closes suggestions with Escape while preserving the display query', async () => {
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.change(input, { target: { value: 'pla' } })
    await within(screen.getByRole('listbox', { name: 'Available commands' })).findByText('Play library media')
    fireEvent.keyDown(input, { key: 'Escape' })

    expect(input).toHaveValue('pla')
    expect(input).toHaveAttribute('aria-expanded', 'false')
    expect(input).not.toHaveAttribute('aria-controls')
    expect(input).not.toHaveAttribute('aria-activedescendant')
    expect(input).not.toHaveAttribute('aria-describedby')
    expect(screen.queryByRole('listbox', { name: 'Available commands' })).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
  })

  it('projects the latest input from one in-flight catalog request', async () => {
    let resolveCatalog: ((result: CommandCatalogResult) => void) | undefined
    commandCatalog.mockImplementationOnce(() => new Promise((resolve) => { resolveCatalog = resolve }))
    render(<App />)
    const input = screen.getByRole('combobox', { name: 'Explore commands' })

    fireEvent.focus(input)
    await waitFor(() => expect(commandCatalog).toHaveBeenCalledTimes(1))
    fireEvent.change(input, { target: { value: 'pla' } })
    expect(commandCatalog).toHaveBeenCalledTimes(1)
    await act(async () => {
      resolveCatalog?.({
        ok: true,
        catalog: {
          schema_version: 1,
          entries: [
            {
              key: 'play', canonical: 'play', category: 'Playback', summary: 'Play library media',
              risk: 'state-changing', aliases: [], forms: [], availability: ['indexed-library'],
            },
            {
              key: 'playlist', canonical: 'playlist', category: 'Playlists', summary: 'Manage playlists',
              risk: 'state-changing', aliases: [], forms: [], availability: [],
            },
            {
              key: 'now', canonical: 'now', category: 'Playback', summary: 'Unrelated command',
              risk: 'read-only', aliases: [], forms: [], availability: [],
            },
          ],
        },
      })
    })
    expect(await screen.findByText('Play library media')).toBeVisible()
    expect(screen.queryByText('Unrelated command')).not.toBeInTheDocument()
    expect(input).toHaveValue('pla')
    expect(write).not.toHaveBeenCalled()
  })

  it('renders the PTY surface and all visual presets', async () => {
    const { container } = render(<App />)
    fireEvent.click(screen.getByRole('button', { name: 'Console' }))
    expect(await screen.findByTestId('terminal')).toBeVisible()
    expect(container.querySelector('main')).toHaveClass('platform-win32')
    const options = screen.getByLabelText('Terminal theme').querySelectorAll('option')
    expect([...options].map((option) => option.textContent)).toEqual([
      'Mariana Aurora', 'Windows Terminal Acrylic', 'Kitty / Catppuccin', 'Gruvbox Dark',
      'Classic Amp', 'Napster Blue', 'Dracula', 'Vampire Velvet', 'Vamp After Dark', 'Redblood',
    ])
  })

  it('opens a requested desktop panel from the backend terminal', () => {
    render(<App />)
    const open = (panel: string) => act(() => backendEvent?.({
      event: 'desktop-open', payload: { panel }, timestamp: 1,
    }))
    open('queue')
    expect(screen.getByLabelText('Queue tree')).toBeVisible()
    open('downloads')
    expect(screen.getByLabelText('Downloads', { selector: 'section' })).toBeVisible()
    open('sleep')
    expect(screen.getByLabelText('Sleep timer')).toBeVisible()
    open('station')
    expect(screen.getByLabelText('Station upcoming tracks')).toBeVisible()
    open('mini')
    expect(showMiniPlayer).toHaveBeenCalledOnce()
    expect(write).not.toHaveBeenCalled()
  })

  it('opens the Mini-player through the typed app boundary', () => {
    render(<App />)

    fireEvent.click(screen.getByRole('button', { name: 'Open Mini-player' }))

    expect(showMiniPlayer).toHaveBeenCalledOnce()
    expect(write).not.toHaveBeenCalled()
  })

  it('keeps favourite control disabled until structured backend readiness arrives', async () => {
    backendSnapshot = {
      ready: false,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'idle',
      sleepActive: false,
      playback: null,
    }
    render(<App />)

    expect(screen.getByText('Waiting for backend')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add to favourites' })).toBeDisabled()
    expect(document.querySelector('.backend-dot.starting')).toBeInTheDocument()

    act(() => {
      backendEvent?.({ event: 'ready', payload: {}, timestamp: 1 })
      backendEvent?.({ event: 'playback', payload: playbackStatus(), timestamp: 2 })
    })
    await waitFor(() => expect(document.querySelector('.backend-dot.ready')).toBeInTheDocument())
    expect(screen.getByRole('button', { name: 'Add to favourites' })).not.toBeDisabled()

    act(() => backendEvent?.({ event: 'starting', payload: {}, timestamp: 3 }))
    expect(document.querySelector('.backend-dot.starting')).toBeInTheDocument()
    expect(screen.getByText('Waiting for backend')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add to favourites' })).toBeDisabled()
  })

  it('shows the fixed safe backend readiness diagnostic', async () => {
    backendSnapshot = {
      ready: false,
      diagnostic: 'Backend control channel did not become ready',
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'idle',
      sleepActive: false,
      playback: null,
    }
    render(<App />)

    const diagnostic = 'Backend control channel did not become ready'
    expect(await screen.findByRole('alert')).toHaveTextContent(diagnostic)
    expect(screen.getByLabelText('Playback status')).toHaveTextContent(diagnostic)
    expect(document.querySelector('.backend-dot.error')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Add to favourites' })).toBeDisabled()
  })

  it('shows only safe desktop integration diagnostics', async () => {
    backendSnapshot.desktopNotice = 'System tray is unavailable; the close button will quit Mariana'
    render(<App />)

    const dock = within(screen.getByLabelText('Desktop operational status'))
    expect(await dock.findByRole('status')).toHaveTextContent('System tray is unavailable')
    act(() => backendEvent?.({
      event: 'desktop-notice',
      payload: { message: 'C:\\private\\tray.png?token=secret' },
      timestamp: 1,
    }))
    expect(dock.getByRole('status')).toHaveTextContent('Desktop integration is unavailable')
    expect(dock.getByRole('status')).not.toHaveTextContent('private')
  })

  it('routes sleep controls through the real CLI command path', () => {
    render(<App />)
    fireEvent.click(screen.getByText('◷ Sleep'))
    fireEvent.click(screen.getByText('15 min'))
    expect(write).toHaveBeenCalledWith('sleep 15m pause\r')
  })

  it('supports a custom stop timer and manual update checks', () => {
    render(<App />)
    fireEvent.click(screen.getByText('◷ Sleep'))
    fireEvent.change(screen.getByLabelText('Custom timer duration'), { target: { value: '1h30m' } })
    fireEvent.change(screen.getByLabelText('Timer action'), { target: { value: 'stop' } })
    fireEvent.click(screen.getByText('Start'))
    expect(write).toHaveBeenCalledWith('sleep 1h30m stop\r')
    expect(screen.getByLabelText('Player status')).toHaveTextContent('Update idle')
    fireEvent.click(screen.getByRole('button', { name: 'Check for updates' }))
    expect(check).toHaveBeenCalledOnce()
  })

  it('renders structured loudness and broadcast state without issuing fake commands', () => {
    render(<App />)
    act(() => {
      backendEvent?.({ event: 'loudness', payload: { replaygain_db: -4.25, live_leveling: false }, timestamp: 1 })
      backendEvent?.({ event: 'broadcast', payload: { state: 'live', codec: 'opus', reconnects: 2 }, timestamp: 2 })
    })
    expect(screen.getByText(/-4\.3 dB/)).toBeInTheDocument()
    expect(screen.getByText(/live · opus · ↻2/)).toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
  })

  it('renders projected playback passively while preserving operational footer chips', () => {
    render(<App />)
    act(() => {
      backendEvent?.({ event: 'playback', payload: playbackStatus({
        title: 'Desktop Track', artist: 'Desktop Artist', source: 'youtube',
        position_seconds: 30, duration_seconds: 120, percent: 25,
        queue_position: 3, queue_count: 9,
      }), timestamp: 1 })
    })
    const status = within(screen.getByLabelText('Playback status'))
    const identity = within(status.getByTitle('Desktop Artist — Desktop Track'))
    expect(identity.getByText('Desktop Track')).toBeVisible()
    expect(identity.getByText('Desktop Artist')).toBeVisible()
    expect(identity.getByText('YouTube')).toBeVisible()
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '25')
    expect(screen.getByLabelText('Queue item 3 of 9')).toBeInTheDocument()
    expect(screen.getByLabelText('Desktop operational status')).toHaveTextContent('PTY')
    expect(screen.getByLabelText('Desktop operational status')).toHaveTextContent('RG')
    expect(screen.getByLabelText('Desktop operational status')).toHaveTextContent('Cast idle')
    expect(screen.getByRole('button', { name: 'Station recommendations' })).toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
  })

  it('renders only current validated playback projections', () => {
    render(<App />)
    act(() => backendEvent?.({
      event: 'playback',
      payload: {
        ...playbackStatus({ title: 'Safe current track' }),
        original_uri: 'https://signed.invalid/media?token=secret',
        resolver_data: { cookie: 'private' },
      } as PlaybackStatus,
      timestamp: 10,
    }))
    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Safe current track')
    expect(screen.getByLabelText('Playback status')).not.toHaveTextContent('signed.invalid')

    act(() => backendEvent?.({
      event: 'playback',
      payload: playbackStatus({ title: 'Stale track' }),
      timestamp: 9,
    }))
    act(() => backendEvent?.({
      event: 'playback',
      payload: playbackStatus({ title: 'C:\\Users\\Name\\private.mp3' }),
      timestamp: 11,
    }))

    expect(screen.getByLabelText('Playback status')).toHaveTextContent('Safe current track')
    expect(screen.queryByText(/Stale track|private\.mp3/)).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
    expect(toggleFavorite).not.toHaveBeenCalled()
    expect(seek).not.toHaveBeenCalled()
  })

  it('toggles favourites through typed backend control and settles from playback projection', async () => {
    let resolveToggle: ((value: { ok: boolean; error?: string }) => void) | undefined
    toggleFavorite.mockImplementationOnce(() => new Promise((resolve) => { resolveToggle = resolve }))
    backendSnapshot = {
      ready: true,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'playing',
      sleepActive: false,
      playback: playbackStatus(),
    }
    render(<App />)

    const add = await screen.findByRole('button', { name: 'Add to favourites', pressed: false })
    expect(add).toBeEnabled()
    fireEvent.click(add)
    fireEvent.click(add)
    expect(toggleFavorite).toHaveBeenCalledOnce()
    expect(toggleFavorite).toHaveBeenCalledWith('track-1')
    expect(write).not.toHaveBeenCalled()
    expect(screen.getByRole('button', { name: 'Updating favourite' })).toBeDisabled()

    act(() => backendEvent?.({ event: 'playback', payload: playbackStatus({
      favorite: { available: true, is_favorite: true, toggle_enabled: true, unavailable_reason: null, rating: 0, maximum: 5 },
    }), timestamp: 2 }))
    await act(async () => { resolveToggle?.({ ok: true }) })
    expect(screen.getByRole('button', { name: 'Remove from favourites', pressed: true })).toHaveClass('active')
  })

  it('tracks CLI favourite changes and clears stale state on track changes', () => {
    render(<App />)
    act(() => backendEvent?.({ event: 'playback', payload: playbackStatus({
      favorite: { available: true, is_favorite: true, toggle_enabled: true, unavailable_reason: null, rating: 0, maximum: 5 },
    }), timestamp: 1 }))
    expect(screen.getByRole('button', { name: 'Remove from favourites', pressed: true })).toHaveClass('active')

    act(() => backendEvent?.({ event: 'playback', payload: playbackStatus({
      media_id: 'unbound-track',
      title: 'Direct local file',
      favorite: {
        available: false,
        is_favorite: false,
        toggle_enabled: false,
        unavailable_reason: 'Only indexed local media can be added to favourites',
        rating: 0,
        maximum: 5,
      },
    }), timestamp: 2 }))
    expect(screen.getByRole('button', { name: 'Add to favourites' })).toBeDisabled()
    expect(screen.getByTitle('Only indexed local media can be added to favourites')).toBeInTheDocument()
  })

  it('shows a safe backend favourite error without changing projected state', async () => {
    toggleFavorite.mockResolvedValueOnce({ ok: false, error: 'Current media changed; try again' })
    backendSnapshot = {
      ready: true,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'playing',
      sleepActive: false,
      playback: playbackStatus(),
    }
    render(<App />)
    const favoriteButton = await screen.findByRole('button', { name: 'Add to favourites', pressed: false })
    await waitFor(() => expect(favoriteButton).toBeEnabled())
    fireEvent.click(favoriteButton)
    expect(await screen.findByRole('alert')).toHaveTextContent('Current media changed; try again')
    await waitFor(() => expect(screen.getByRole('button', { name: 'Add to favourites' })).not.toBeDisabled())
    expect(write).not.toHaveBeenCalled()
  })

  it('sends one typed seek request and waits for authoritative playback projection', async () => {
    let resolveSeek: ((value: SeekResult) => void) | undefined
    seek.mockImplementationOnce(() => new Promise((resolve) => { resolveSeek = resolve }))
    backendSnapshot = {
      ready: true,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'playing',
      sleepActive: false,
      playback: playbackStatus(),
    }
    render(<App />)

    const target = await screen.findByRole('button', { name: 'Seek playback position' })
    await waitFor(() => expect(target).toBeEnabled())
    vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
      x: 0, y: 0, left: 0, right: 200, top: 0, bottom: 10, width: 200, height: 10,
      toJSON: () => ({}),
    })
    fireEvent.click(target, { clientX: 100, detail: 1 })
    fireEvent.click(target, { clientX: 150, detail: 1 })
    expect(seek).toHaveBeenCalledOnce()
    expect(seek).toHaveBeenCalledWith('track-1', 50)
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '10')
    expect(write).not.toHaveBeenCalled()

    act(() => backendEvent?.({
      event: 'playback', payload: playbackStatus({ position_seconds: 50, percent: 50 }), timestamp: 2,
    }))
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '50')
    await act(async () => { resolveSeek?.({ ok: true }) })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Seek playback position' })).toBeEnabled())
  })

  it('shows a safe seek error without moving authoritative progress', async () => {
    seek.mockResolvedValueOnce({ ok: false, error: 'Current media changed; try again' })
    backendSnapshot = {
      ready: true,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'paused',
      sleepActive: false,
      // Keep the timeline still while the backend rejects the seek.
      playback: playbackStatus({ state: 'paused', display_state: 'Paused' }),
    }
    render(<App />)
    const target = await screen.findByRole('button', { name: 'Seek playback position' })
    vi.spyOn(target, 'getBoundingClientRect').mockReturnValue({
      x: 0, y: 0, left: 0, right: 100, top: 0, bottom: 10, width: 100, height: 10,
      toJSON: () => ({}),
    })
    fireEvent.click(target, { clientX: 50, detail: 1 })
    expect(await screen.findByRole('alert')).toHaveTextContent('Current media changed; try again')
    expect(screen.getByRole('progressbar')).toHaveAttribute('value', '10')
    expect(write).not.toHaveBeenCalled()
  })

  it('renders playback chapters and the next ten station tracks from structured events', () => {
    render(<App />)
    act(() => {
      backendEvent?.({ event: 'playback', payload: playbackStatus({ chapter: { title: 'A very long 章 chapter title', start_time: 10, end_time: 20, index: 17, count: 23 } }), timestamp: 1 })
      backendEvent?.({
        event: 'station',
        payload: {
          state: 'ready', scope: 'hybrid', ready_ahead: 10, progress: 'ready 10/10',
          next: Array.from({ length: 10 }, (_, index) => ({ id: `${index}`, title: `Track ${index + 1}`, artist: 'Artist', reasons: ['similar artist'] })),
        },
        timestamp: 2,
      })
    })
    expect(screen.getByTitle('Ch 17/23 · A very long 章 chapter title')).toHaveTextContent('Ch 17/23 · A very long 章 chapter title')
    fireEvent.click(screen.getByRole('button', { name: 'Station recommendations' }))
    expect(screen.getByLabelText('Station upcoming tracks')).toBeVisible()
    expect(screen.getByText('Track 10')).toBeInTheDocument()
    expect(screen.getAllByText('similar artist')).toHaveLength(10)
    fireEvent.click(screen.getByRole('button', { name: 'Close station tracks' }))
    expect(screen.queryByLabelText('Station upcoming tracks')).not.toBeInTheDocument()
    expect(write).not.toHaveBeenCalled()
  })

  it('restores the latest playback projection from the backend snapshot', async () => {
    backendSnapshot = {
      ready: true,
      diagnostic: null,
      desktopNotice: null,
      closeButtonBehavior: 'tray',
      playbackState: 'paused',
      sleepActive: false,
      playback: playbackStatus({
        state: 'paused',
        display_state: 'Paused',
        chapter: { title: 'Restored chapter', start_time: 20, end_time: 40 },
      }),
    }
    render(<App />)
    expect(await screen.findByTitle('Restored chapter')).toHaveTextContent('Restored chapter')
    expect(write).not.toHaveBeenCalled()
  })

  it('projects queue, playlist, album, and download events into CLI-backed controls', () => {
    render(<App />)
    act(() => {
      backendEvent?.({
        event: 'queue', payload: {
          count: 1,
          tree: [{ type: 'group', id: 'group-1', path: '1', name: 'Album group', strategy: 'custom', atomic: true, children: [
            { type: 'item', id: 'item-1', path: '1.1', title: 'Queue Song', artist: 'Queue Artist', source: 'local', active: true },
          ] }],
        }, timestamp: 1,
      })
      backendEvent?.({ event: 'playlist', payload: { playlists: [{ id: 'playlist-1', name: 'Night Mix', revision: 2, tracks: 8 }] }, timestamp: 2 })
      backendEvent?.({ event: 'download', payload: { job_id: 'job-1', kind: 'album', state: 'running', completed_items: 2, total_items: 4 }, timestamp: 3 })
    })
    expect(screen.getByRole('button', { name: 'Open queue tree' })).toHaveTextContent('1')
    expect(screen.getByRole('button', { name: 'Open downloads' })).toHaveTextContent('1')

    fireEvent.click(screen.getByRole('button', { name: 'Open media workspace' }))
    expect(screen.getByLabelText('Queue tree')).toHaveTextContent('Album group')
    expect(screen.getByLabelText('Queue tree')).toHaveTextContent('Queue Song')
    fireEvent.click(screen.getByRole('button', { name: 'Playlists' }))
    const playlists = within(screen.getByRole('region', { name: 'Playlists' }))
    fireEvent.click(playlists.getByRole('button', { name: 'Play' }))
    expect(write).toHaveBeenCalledWith('playlist play "Night Mix"\r')

    fireEvent.click(screen.getByRole('button', { name: 'Albums' }))
    fireEvent.change(screen.getByLabelText('Search albums'), { target: { value: 'Daft Punk Discovery' } })
    fireEvent.click(within(screen.getByRole('region', { name: 'Albums' })).getByRole('button', { name: 'Search' }))
    expect(write).toHaveBeenCalledWith('album search "Daft Punk Discovery"\r')
    act(() => backendEvent?.({ event: 'album', payload: { view: 'search', results: [{ id: 'album-1', title: 'Discovery', artist: 'Daft Punk', date: '2001' }] }, timestamp: 4 }))
    expect(screen.getByLabelText('Albums')).toHaveTextContent('Discovery')
    fireEvent.click(screen.getByRole('button', { name: 'Details' }))
    expect(write).toHaveBeenCalledWith('album show album-1\r')

    fireEvent.click(screen.getByRole('button', { name: 'Downloads' }))
    act(() => backendEvent({ event: 'download', timestamp: 5, payload: {
      job_id: 'job-2', kind: 'album', state: 'running', completed_items: 1, total_items: 5,
    } }))
    const jobs = within(screen.getByRole('region', { name: 'Downloads' }))
    const album = jobs.getByRole('article', { name: 'Download job job-1' })
    expect(album).toHaveTextContent('2/4 tracks')
    expect(within(album).getByRole('progressbar', { name: 'Download progress for job-1' }))
      .toHaveAttribute('value', '50')
    write.mockClear()
    fireEvent.click(within(album).getByRole('button', { name: 'Pause' }))
    expect(write).toHaveBeenCalledExactlyOnceWith('download-ya pause job-1\r')
    act(() => backendEvent({ event: 'download', timestamp: 6, payload: {
      job_id: 'job-1', kind: 'album', state: 'paused', completed_items: 2, total_items: 4,
    } }))
    const other = jobs.getByRole('article', { name: 'Download job job-2' })
    expect(within(other).getByRole('button', { name: 'Pause' })).toBeEnabled()
    fireEvent.click(within(album).getByRole('button', { name: 'Resume' }))
    expect(write).toHaveBeenCalledTimes(2)
    expect(write).toHaveBeenLastCalledWith('download-ya resume job-1\r')
  })

  it('trims Unicode labels by terminal display cells', () => {
    expect(trimDisplayCells('short', 64)).toBe('short')
    expect(trimDisplayCells('A界BC', 4)).toBe('A界…')
  })

  it('validates persisted appearance settings and routes search and restart controls', () => {
    localStorage.setItem('mariana.theme', 'not-a-theme')
    localStorage.setItem('mariana.fontSize', 'not-a-number')
    const searches: Array<{ query: string; direction: string; tabId: number }> = []
    window.addEventListener('mariana-search', (event) => searches.push((event as CustomEvent<{ query: string; direction: string; tabId: number }>).detail), { once: true })
    render(<App />)
    expect(screen.getByLabelText('Terminal theme')).toHaveValue('aurora')
    fireEvent.change(screen.getByLabelText('Search terminal'), { target: { value: 'decoder' } })
    fireEvent.click(screen.getByTitle('Restart Mariana session'))
    expect(searches).toEqual([{ query: 'decoder', direction: 'incremental', tabId: 1 }])
    expect(restart).toHaveBeenCalledOnce()
  })

  it('reflects backend lifecycle, timer countdown, and safe updater states', () => {
    render(<App />)
    act(() => {
      backendEvent?.({ event: 'sleep', payload: { active: true, remaining_seconds: 61 }, timestamp: 1 })
      updateEvent?.({ state: 'downloading', percent: 49.6 })
    })
    expect(screen.getByRole('button', { name: /00:01:01/ })).toBeInTheDocument()
    expect(screen.getByLabelText('Player status')).toHaveTextContent('Update 50%')
    expect(screen.getByRole('button', { name: 'Check for updates' })).toBeDisabled()

    act(() => updateEvent?.({ state: 'downloaded', version: '0.7.1', safeToInstall: false }))
    const pending = screen.getByRole('button', { name: 'Install update' })
    expect(pending).toHaveAttribute('title', 'Update ready when idle')
    expect(pending).toBeDisabled()
    act(() => updateEvent?.({ state: 'downloaded', version: '0.7.1', safeToInstall: true }))
    const ready = screen.getByRole('button', { name: 'Install update' })
    expect(ready).toHaveTextContent('Install 0.7.1')
    expect(ready).toBeEnabled()
    fireEvent.click(ready)
    expect(install).toHaveBeenCalledOnce()

    act(() => backendEvent?.({ event: 'fatal-error', payload: {}, timestamp: 2 }))
    expect(document.querySelector('.backend-dot.error')).toBeInTheDocument()
    act(() => exitEvent?.({ code: 1, intentional: false }))
    expect(document.querySelector('.backend-dot.stopped')).toBeInTheDocument()
    expect(closeApp).not.toHaveBeenCalled()
  })

  it('opens the shortcut guide from the shell without sending PTY input', () => {
    render(<App />)
    const dialog = document.querySelector<HTMLDialogElement>('dialog.shortcut-list')!
    const showModal = vi.fn()
    Object.defineProperty(dialog, 'showModal', { value: showModal })
    fireEvent.keyDown(dialog.querySelector('input')!, { key: '/', ctrlKey: true })
    expect(showModal).not.toHaveBeenCalled()
    fireEvent.keyDown(window, { key: '/', ctrlKey: true })
    expect(showModal).toHaveBeenCalledOnce()
    expect(write).not.toHaveBeenCalled()
  })

  it('supports keyboard timer toggle and cancellation through the PTY', () => {
    render(<App />)
    fireEvent.keyDown(window, { key: 'P', ctrlKey: true, shiftKey: true })
    expect(screen.getByLabelText('Sleep timer')).toBeVisible()
    fireEvent.click(screen.getByText('Cancel active timer'))
    expect(write).toHaveBeenCalledWith('sleep cancel\r')
  })

  it('adds and closes shared-session terminal views and syncs themes through the backend', async () => {
    render(<App />)
    fireEvent.click(screen.getByLabelText('New terminal view'))
    expect(screen.getByRole('tab', { name: 'View 2' })).toHaveAttribute('aria-selected', 'true')
    fireEvent.change(screen.getByLabelText('Terminal theme'), { target: { value: 'kitty' } })
    expect(applyTheme).toHaveBeenCalledWith(['kitty'])
    await waitFor(() => expect(screen.getByLabelText('Terminal theme')).toHaveValue('kitty'))
    expect(localStorage.getItem('mariana.theme')).toBe('kitty')
    expect(write).not.toHaveBeenCalled()
    fireEvent.click(screen.getByLabelText('Close View 2'))
    expect(screen.queryByRole('tab', { name: 'View 2' })).not.toBeInTheDocument()
  })

  it('closes an exited view, restarts surviving views, and closes the app after the last view exits', () => {
    render(<App />)
    fireEvent.click(screen.getByLabelText('New terminal view'))
    act(() => exitEvent?.({ code: 0, intentional: true }))
    expect(screen.queryByRole('tab', { name: 'View 2' })).not.toBeInTheDocument()
    expect(screen.getByRole('tab', { name: 'View 1' })).toHaveAttribute('aria-selected', 'true')
    expect(restart).toHaveBeenCalledOnce()
    expect(closeApp).not.toHaveBeenCalled()

    act(() => exitEvent?.({ code: 0, intentional: true }))
    expect(closeApp).toHaveBeenCalledOnce()
  })
})
