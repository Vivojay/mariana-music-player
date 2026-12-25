import { StudioDesk } from './StudioDesk'
import { PulseFX } from './PulseFX'
import { InlineFind } from './InlineFind'
import { isInlineFind, isNumberCommand } from './findCommands'
import { FrameControls, Shortcuts, TrackTools } from './StageControls'
import { PlayerIcon } from './PlayerIcon'
import { exploreCommandSuggestions } from './commandExplorer'
import { lazy, Suspense, useEffect, useMemo, useRef, useState } from 'react'
import {
  isCommandSuggestionProjectionCurrent,
  type CommandSuggestionProjection,
} from './commandCatalog'
import { acceptPlaybackStatusEvent, projectPlaybackStatus } from './playbackProjection'
import { projectPlaybackHotspots } from './playbackHotspots'
import { PlaybackStatusBar } from './PlaybackStatusBar'
import { LyricsDock } from './LyricsDock'
import { DockIcon } from './DockIcon'
import { ListeningDetails } from './ListeningDetails'
import { useArtworkStage } from './useArtworkStage'
import { coverMessage } from './coverMessage'
import { PlaybackTimeline } from './PlaybackTimeline'
import { MediaStudio } from './MediaStudio'
import '../web/player/terminal-chrome.css'
import { HomepagePanel } from './HomepagePanel'
import { projectLocalVideo, type LocalVideoStatus } from './localVideo'
import { projectArtworkStatus, projectHomepage } from './discoveryProjection'
import { StrudelPanel } from './StrudelPanel'
import { projectStrudelProjection, type StrudelProjection } from './strudelProjects'
import { ListeningControls } from './ListeningControls'
import { LibraryWorkspace } from './LibraryWorkspace'
import { libraryView } from './libraryBridge'
import { validateSeekIntent } from './playbackSeek'
import { readChapterSnapping, SNAP_CHAPTERS_KEY } from './seekPreferences'
import { isThemeName, readSelection, resolveTheme, selection, themes, themeStyle } from './themes'
import { AccountConnections } from './AccountConnections'
import { PaletteEditor } from './PaletteEditor'
import {
  formatChapterLabel,
  trimDisplayCells,
  type ArtworkStatus,
  type BackendEvent,
  type CommandCatalogResult,
  type CommandCatalogSnapshot,
  type HomepageProjection,
  type PlaybackHotspots,
  type PlaybackStatus,
  type UpdateState,
} from './shared'

const appIcon = new URL('../res/mariana-wave.png', import.meta.url).href
const TerminalSurface = lazy(() => import('./TerminalSurface').then(({ TerminalSurface }) => ({ default: TerminalSurface })))
const TIMER_PRESETS = [15, 30, 45, 60, 90]

type MediaView = 'queue' | 'playlists' | 'albums' | 'downloads' | 'audio'

type QueueNode = {
  type: 'group' | 'item'
  id: string
  path: string
  name?: string
  title?: string
  artist?: string
  strategy?: string
  atomic?: boolean
  active?: boolean
  children?: QueueNode[]
}

type PlaylistSummary = {
  id: string
  name: string
  description?: string
  revision: number
  tracks: number
}

type AlbumSummary = {
  id: string
  title: string
  artist?: string
  date?: string
  country?: string
  edition?: string
  tracks?: Array<{ position: string; title: string; artist?: string; status: string }>
}

type DownloadSummary = {
  job_id: string
  kind: string
  state: string
  completed_items: number
  total_items: number
  error?: string
}

function quoteCommand(value: string): string {
  return `"${value.replaceAll('"', '""')}"`
}

function queueTitle(value = ''): string {
  return /^(?:[a-z]:[\\/]|\\\\|\/|file:\/\/)/i.test(value) ? value.split(/[\\/]/).at(-1) || value : value
}

function QueueTree({ nodes }: { nodes: QueueNode[] }) {
  if (!nodes.length) return <p className="empty-state">The queue is empty.</p>
  return (
    <ol className="queue-tree">
      {nodes.map((node) => (
        <li key={node.id} className={node.active ? 'active' : ''}>
          <span className={`queue-node ${node.type}`}>
            <code>{node.path}</code>
            <strong title={node.type === 'item' ? node.title : undefined}>{node.type === 'group' ? node.name : queueTitle(node.title)}</strong>
            {node.artist && <small>{node.artist}</small>}
            {node.type === 'group' && <small>{node.strategy}{node.atomic ? ' / atomic' : ''}</small>}
          </span>
          {node.children && <QueueTree nodes={node.children} />}
        </li>
      ))}
    </ol>
  )
}

function sendCommand(command: string) {
  window.mariana.terminal.write(`${command}\r`)
}

function formatRemaining(value: unknown): string {
  const total = Math.max(0, Math.round(Number(value) || 0))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor((total % 3600) / 60)
  const seconds = total % 60
  return [hours, minutes, seconds].map((part) => String(part).padStart(2, '0')).join(':')
}

export default function App() {
  const [palette, setPalette] = useState(readSelection)
  const themeName = palette.name
  const [holiday, setHoliday] = useState(() => localStorage.getItem('mariana.decorations') || 'auto')
  const [occasion, setOccasion] = useState('')
  const [verse, setVerse] = useState<{ label: string; line: string; poet: string } | null>(null)
  const greeting = holiday === 'vacation'
    ? { label: 'On vacation', line: 'The long way home has room for one more song.', poet: '' }
    : holiday === 'off' || !occasion ? null : verse
  useEffect(() => {
    const value = holiday === 'off' ? '' : holiday === 'vacation' ? 'vacation' : occasion
    document.documentElement.dataset.occasion = value
    try {
      localStorage.setItem('mariana.occasion', value)
      localStorage.setItem('mariana.decorations', holiday)
    } catch { /* Theme remains local to this window. */ }
  }, [holiday, occasion])
  const [fontSize, setFontSize] = useState(() => {
    const stored = Number(localStorage.getItem('mariana.fontSize') || 14)
    return Number.isFinite(stored) ? Math.max(10, Math.min(24, stored)) : 14
  })
  const [reducedMotion, setReducedMotion] = useState(() => matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [homepage, setHomepage] = useState<HomepageProjection | null>(null)
  const [homeVideo, setHomeVideo] = useState<LocalVideoStatus | null>(null)
  const [homeOpen, setHomeOpen] = useState(true)
  const [consolePopup, setConsolePopup] = useState(false)
  const [consoleVisited, setConsoleVisited] = useState(false)
  const [libraryOpen, setLibraryOpen] = useState(false)
  const [librarySearch, setLibrarySearch] = useState({ query: '', revision: 0, focus: false })
  const commandInput = useRef<HTMLInputElement>(null)
  const [homeArtwork, setHomeArtwork] = useState<ArtworkStatus | null>(null)
  const viewChosen = useRef(false)
  const [homeSettingsOpen, setHomeSettingsOpen] = useState(false)
  const [homeRefreshing, setHomeRefreshing] = useState(false)
  const [homeConfiguring, setHomeConfiguring] = useState(false)
  const [homeError, setHomeError] = useState<string | null>(null)
  const [strudel, setStrudel] = useState<StrudelProjection | null>(null)
  const [strudelOpen, setStrudelOpen] = useState(false)
  const [accountsOpen,setAccountsOpen] = useState(false)
  const [timerOpen, setTimerOpen] = useState(false)
  const [customTimer, setCustomTimer] = useState('30m')
  const [timerAction, setTimerAction] = useState<'pause' | 'stop'>('pause')
  const [timerStatus, setTimerStatus] = useState<Record<string, unknown>>({ active: false })
  const [search, setSearch] = useState('')
  const autocompleteGenerationRef = useRef(0)
  const autocompleteRequestRef = useRef({ typedPrefix: '', generation: 0 })
  const autocompleteInitialSelectionRef = useRef<'first' | 'last'>('first')
  const autocompleteCatalogRef = useRef<CommandCatalogSnapshot | null>(null)
  const autocompleteCatalogRequestRef = useRef<Promise<CommandCatalogResult> | null>(null)
  const [autocompleteRequest, setAutocompleteRequest] = useState({ typedPrefix: '', generation: 0 })
  const [autocompleteOpen, setAutocompleteOpen] = useState(false)
  const [autocompletePending, setAutocompletePending] = useState(false)
  const [autocompleteError, setAutocompleteError] = useState(false)
  const [autocompleteProjection, setAutocompleteProjection] = useState<CommandSuggestionProjection | null>(null)
  const [autocompleteActiveIndex, setAutocompleteActiveIndex] = useState(0)
  const [tabs, setTabs] = useState([{ id: 1, title: 'View 1' }])
  const [activeTab, setActiveTab] = useState(1)
  const tabsRef = useRef(tabs)
  const activeTabRef = useRef(activeTab)
  const [update, setUpdate] = useState<UpdateState>({ state: 'idle' })
  const [backendState, setBackendState] = useState('starting')
  const [backendDiagnostic, setBackendDiagnostic] = useState<string | null>(null)
  const [desktopNotice, setDesktopNotice] = useState<string | null>(null)
  const [broadcastStatus, setBroadcastStatus] = useState<Record<string, unknown>>({ state: 'idle' })
  const [loudnessStatus, setLoudnessStatus] = useState<Record<string, unknown>>({ replaygain_db: 0, live_leveling: false })
  const [playbackStatus, setPlaybackStatus] = useState<PlaybackStatus | null>(null)
  const [hotspots, setHotspots] = useState<PlaybackHotspots | null>(null)
  const [snapChapters, setSnapChapters] = useState(readChapterSnapping)
  const playbackStatusRef = useRef<PlaybackStatus | null>(null)
  const playbackEventTimestampRef = useRef<number | null>(null)
  const favoritePendingRef = useRef(false)
  const favoriteRequestEpoch = useRef(0)
  const [favoritePending, setFavoritePending] = useState(false)
  const [favoriteError, setFavoriteError] = useState<string | null>(null)
  const seekPendingRef = useRef(false)
  const seekRequestEpoch = useRef(0)
  const [seekPending, setSeekPending] = useState(false)
  const [seekError, setSeekError] = useState<string | null>(null)
  const [stationStatus, setStationStatus] = useState<Record<string, unknown>>({ state: 'stopped', next: [] })
  const [stationOpen, setStationOpen] = useState(false)
  const [mediaOpen, setMediaOpen] = useState(false)
  const [mediaView, setMediaView] = useState<MediaView>('queue')
  const [queueTree, setQueueTree] = useState<QueueNode[]>([])
  const [queueCount, setQueueCount] = useState(0)
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([])
  const [albumResults, setAlbumResults] = useState<AlbumSummary[]>([])
  const [selectedAlbum, setSelectedAlbum] = useState<AlbumSummary | undefined>()
  const [albumQuery, setAlbumQuery] = useState('')
  const [downloads, setDownloads] = useState<DownloadSummary[]>([])
  const applyTheme = async (args: string[]) => {
    try {
      const result = await window.mariana.backend.applyTheme(args)
      if (result.ok && result.palette && isThemeName(result.palette.name)) {
        setPalette(selection(result.palette.name, result.palette.colors))
      } else {
        setDesktopNotice(result.error || 'Could not apply this theme.')
      }
    } catch {
      setDesktopNotice('Could not reach the player to save this theme.')
    }
  }
  const theme = useMemo(() => resolveTheme(palette), [palette])
  const backendFailed = backendState === 'error' || backendState === 'stopped'
  const style = useMemo(() => themeStyle(theme), [theme])

  useEffect(() => {
    for (const [key, value] of Object.entries(style)) document.documentElement.style.setProperty(key, String(value))
    localStorage.setItem('mariana.theme', palette.name)
    localStorage.setItem('mariana.themeColors', JSON.stringify(palette))
  }, [palette, style])
  useEffect(() => {
    localStorage.setItem('mariana.fontSize', String(fontSize))
  }, [fontSize])
  useEffect(() => {
    const syncSnapping = (event: StorageEvent) => {
      if (event.key === SNAP_CHAPTERS_KEY || event.key === null) setSnapChapters(readChapterSnapping())
    }
    window.addEventListener('storage', syncSnapping)
    return () => window.removeEventListener('storage', syncSnapping)
  }, [])

  useEffect(() => {
    tabsRef.current = tabs
    activeTabRef.current = activeTab
  }, [tabs, activeTab])

  useEffect(() => {
    let strudelEventReceived = false
    let playbackEventReceived = false
    let hotspotsEventReceived = false
    let homepageEventReceived = false
    let homeVideoEventReceived = false
    let artworkEventReceived = false
    let lifecycleEventReceived = false
    let homepageInitialized = false
    let active = true
    const receiveHomepage = (value: unknown) => {
      const projected = projectHomepage(value)
      if (!projected) return false
      setHomepage(projected)
      if (projected.open_requested) setHomeOpen(true)
      else if (!homepageInitialized && !viewChosen.current) {
        setHomeOpen(projected.show_on_startup)
        if (!projected.show_on_startup) setConsoleVisited(true)
      }
      homepageInitialized = true
      return true
    }
    const receivePlaybackStatus = (next: PlaybackStatus | null): boolean => {
      const projected = next === null ? null : projectPlaybackStatus(next)
      if (next !== null && !projected) return false
      if (playbackStatusRef.current?.media_id !== projected?.media_id) {
        setHotspots(null)
        favoriteRequestEpoch.current += 1
        favoritePendingRef.current = false
        setFavoritePending(false)
        seekRequestEpoch.current += 1
        seekPendingRef.current = false
        setSeekPending(false)
      }
      playbackStatusRef.current = projected
      setFavoriteError(null)
      setSeekError(null)
      setPlaybackStatus(projected)
      return true
    }
    const loadSnapshot = () => void window.mariana.backend.snapshot().then((snapshot) => {
      if (!active) return
      if (!lifecycleEventReceived && snapshot.ready) {
        setBackendState('ready')
        setBackendDiagnostic(null)
      } else if (!lifecycleEventReceived && snapshot.diagnostic) {
        setBackendState('error')
        setBackendDiagnostic(snapshot.diagnostic)
      }
      setTimerStatus((current) => ({ ...current, active: snapshot.sleepActive }))
      setDesktopNotice(snapshot.desktopNotice)
      if (!strudelEventReceived && snapshot.strudel) setStrudel(snapshot.strudel)
      if (!playbackEventReceived) receivePlaybackStatus(snapshot.playback)
      if (!hotspotsEventReceived) setHotspots(projectPlaybackHotspots(snapshot.hotspots))
      if (!homepageEventReceived) receiveHomepage(snapshot.homepage)
      if (!homeVideoEventReceived) setHomeVideo(projectLocalVideo(snapshot.video))
      if (!artworkEventReceived) setHomeArtwork(projectArtworkStatus(snapshot.artwork))
    })
    const backend = window.mariana.backend.onEvent((event: BackendEvent) => {
      if ((event.event === 'ready' || event.event === 'theme') && typeof event.payload.occasion === 'string') {
        setOccasion(event.payload.occasion)
        const value = event.payload.verse
        const parts: Record<string, unknown> = value && typeof value === 'object' ? value as Record<string, unknown> : {}
        const { label, line, poet } = parts
        setVerse(typeof label === 'string' && typeof line === 'string' && typeof poet === 'string'
          ? { label, line, poet } : null)
      }
      if (event.event === 'starting') {
        lifecycleEventReceived = true
        setVerse(null)
        homepageEventReceived = true
        homepageInitialized = false
        setHomepage(null)
        artworkEventReceived = true
        setHomeArtwork(null)
        setHomeSettingsOpen(false)
        setHomeError(null)
        homeVideoEventReceived = true
        setHomeVideo(null)
        playbackEventReceived = true
        hotspotsEventReceived = true
        setHotspots(null)
        playbackEventTimestampRef.current = null
        setBackendState('starting')
        setBackendDiagnostic(null)
        receivePlaybackStatus(null)
      }
      if (event.event === 'ready') {
        lifecycleEventReceived = true
        setBackendState('ready')
        setBackendDiagnostic(null)
        const name = String(event.payload.theme || '')
        if (isThemeName(name)) setPalette(selection(name, event.payload.theme_colors))
      }
      if (event.event === 'fatal-error') {
        lifecycleEventReceived = true
        seekRequestEpoch.current += 1
        seekPendingRef.current = false
        setSeekPending(false)
        setSeekError(null)
        setBackendState('error')
        setBackendDiagnostic(
          event.payload.message === 'Backend control channel did not become ready'
            ? event.payload.message
            : 'Backend reported a startup error',
        )
      }
      if (event.event === 'homepage' && receiveHomepage(event.payload)) homepageEventReceived = true
      if (event.event === 'artwork') {
        const next = projectArtworkStatus(event.payload)
        if (next) {
          artworkEventReceived = true
          setHomeArtwork(next)
          if (next.save_result) setDesktopNotice(coverMessage(next))
        }
      }
      if (event.event === 'video') {
        const next = projectLocalVideo(event.payload)
        if (next) {
          homeVideoEventReceived = true
          setHomeVideo((current) => current?.handle && current.handle === next.handle && current.media_id === next.media_id
            ? current : next.state === 'ready' ? next : null)
        }
      }
      if (event.event === 'strudel') {
        const next = projectStrudelProjection(event.payload)
        if (next) {
          strudelEventReceived = true
          setStrudel(next)
          if (next.open_requested) setStrudelOpen(true)
        }
      }
      if (event.event === 'desktop-open') {
        const panel = event.payload.panel
        if (panel === 'waveform') {
          window.dispatchEvent(new CustomEvent('mariana:toggle-waveform', {detail: event.payload.media_id}))
        } else if (panel === 'console') {
          viewChosen.current = true
          setConsoleVisited(true)
          setLibraryOpen(false)
          setHomeOpen(false)
        } else if (panel === 'queue' || panel === 'playlists' || panel === 'albums' || panel === 'downloads') {
          setMediaView(panel)
          setMediaOpen(true)
        } else if (panel === 'sleep') setTimerOpen(true)
        else if (panel === 'station') setStationOpen(true)
        else if (panel === 'mini') void window.mariana.app.showMiniPlayer()
      }
      if (event.event === 'sleep') setTimerStatus(event.payload)
      if (event.event === 'broadcast') setBroadcastStatus(event.payload)
      if (event.event === 'loudness') setLoudnessStatus(event.payload)
      if (event.event === 'playback') {
        const accepted = acceptPlaybackStatusEvent(
          event.payload,
          event.timestamp,
          playbackEventTimestampRef.current,
        )
        if (accepted && receivePlaybackStatus(accepted.status)) {
          playbackEventTimestampRef.current = accepted.timestamp
          playbackEventReceived = true
        }
      }
      if (event.event === 'hotspots') {
        const next = projectPlaybackHotspots(event.payload)
        if (next?.media_id && next.media_id === playbackStatusRef.current?.media_id) {
          hotspotsEventReceived = true
          setHotspots(next)
        }
      }
      if (event.event === 'station') setStationStatus(event.payload)
      if (event.event === 'queue') {
        setQueueTree(Array.isArray(event.payload.tree) ? event.payload.tree as QueueNode[] : [])
        setQueueCount(Number(event.payload.count || 0))
      }
      if (event.event === 'playlist') {
        setPlaylists(Array.isArray(event.payload.playlists) ? event.payload.playlists as PlaylistSummary[] : [])
      }
      if (event.event === 'album') {
        if (event.payload.view === 'search') {
          setAlbumResults(Array.isArray(event.payload.results) ? event.payload.results as AlbumSummary[] : [])
          setSelectedAlbum(undefined)
        } else if (event.payload.album && typeof event.payload.album === 'object') {
          setSelectedAlbum(event.payload.album as AlbumSummary)
        }
      }
      if (event.event === 'download') {
        if (Array.isArray(event.payload.jobs)) {
          setDownloads(event.payload.jobs as DownloadSummary[])
        } else if (event.payload.job_id) {
          const job = event.payload as DownloadSummary
          setDownloads((current) => [job, ...current.filter((item) => item.job_id !== job.job_id)])
        }
      }
      if (event.event === 'theme') {
        const name = String(event.payload.name || '')
        if (isThemeName(name)) setPalette(selection(name, event.payload.colors))
      }
      if (event.event === 'publisher-blocked' && typeof event.payload.url === 'string') {
        const viewer = (window as Window & { MarianaPublisherViewer?: { blocked(url: string): void } }).MarianaPublisherViewer
        viewer?.blocked(event.payload.url)
      }
      if (event.event === 'desktop-notice') {
        setDesktopNotice(
          event.payload.message === 'System tray is unavailable; the close button will quit Mariana'
            ? event.payload.message
            : 'Desktop integration is unavailable',
        )
      }
    })
    const updater = window.mariana.updates.onState(setUpdate)
    const exited = window.mariana.terminal.onExit((event) => {
      lifecycleEventReceived = true
      if (!event.intentional) {
        setBackendState('stopped')
        setBackendDiagnostic(previous => previous || 'Backend process stopped')
        return
      }
      const currentTabs = tabsRef.current
      if (currentTabs.length === 1) {
        void window.mariana.app.close()
        return
      }
      const exitingId = activeTabRef.current
      const index = currentTabs.findIndex((tab) => tab.id === exitingId)
      const remaining = currentTabs.filter((tab) => tab.id !== exitingId)
      const nextActive = remaining[Math.max(0, index - 1)].id
      tabsRef.current = remaining
      activeTabRef.current = nextActive
      setTabs(remaining)
      setActiveTab(nextActive)
      setBackendState('starting')
      setBackendDiagnostic(null)
      void window.mariana.terminal.restart()
    })
    const shortcut = (event: KeyboardEvent) => {
      if (libraryView.commandShortcut(event) && commandInput.current) {
        event.preventDefault()
        commandInput.current.focus()
      } else if (event.ctrlKey && event.shiftKey && event.key.toLowerCase() === 'p') {
        event.preventDefault()
        setTimerOpen((open) => !open)
      }
    }
    window.addEventListener('keydown', shortcut)
    loadSnapshot()
    return () => { active = false; backend(); updater(); exited(); window.removeEventListener('keydown', shortcut) }
  }, [])

  useEffect(() => {
    if (!autocompleteOpen || isInlineFind(autocompleteRequest.typedPrefix)) return
    const request = autocompleteRequest
    let cancelled = false
    const cachedCatalog = autocompleteCatalogRef.current
    let catalogRequest: Promise<CommandCatalogResult>
    if (cachedCatalog) {
      catalogRequest = Promise.resolve({ ok: true, catalog: cachedCatalog })
    } else {
      catalogRequest = autocompleteCatalogRequestRef.current
        ?? window.mariana.backend.commandCatalog({ includeCompatibility: true })
      autocompleteCatalogRequestRef.current = catalogRequest
      void catalogRequest.then((result) => {
        if (result.ok) autocompleteCatalogRef.current = result.catalog
      }).catch(() => undefined).finally(() => {
        if (autocompleteCatalogRequestRef.current === catalogRequest) {
          autocompleteCatalogRequestRef.current = null
        }
      })
    }
    void catalogRequest.then((result) => {
      if (cancelled) return
      const current = autocompleteRequestRef.current
      if (current.generation !== request.generation || current.typedPrefix !== request.typedPrefix) return
      if (!result.ok) {
        setAutocompleteProjection(null)
        setAutocompletePending(false)
        setAutocompleteError(true)
        return
      }
      const projection = exploreCommandSuggestions(result.catalog, request)
      if (!isCommandSuggestionProjectionCurrent(projection, current.typedPrefix, current.generation)) return
      setAutocompleteProjection(projection)
      setAutocompleteActiveIndex(
        autocompleteInitialSelectionRef.current === 'last'
          ? Math.max(0, projection.suggestions.length - 1)
          : 0,
      )
      setAutocompletePending(false)
    }).catch(() => {
      if (cancelled) return
      const current = autocompleteRequestRef.current
      if (current.generation !== request.generation || current.typedPrefix !== request.typedPrefix) return
      setAutocompleteProjection(null)
      setAutocompletePending(false)
      setAutocompleteError(true)
    })
    return () => { cancelled = true }
  }, [autocompleteOpen, autocompleteRequest])

  const closeHomepage = () => {
    viewChosen.current = true
    setConsoleVisited(true)
    setLibraryOpen(false)
    setHomeOpen(false)
    setHomeSettingsOpen(false)
  }

  const openHomepage = () => {
    viewChosen.current = true
    setLibraryOpen(false)
    setHomeOpen(true)
  }

  const openLibrary = (query?: string, focus = false) => {
    viewChosen.current = true
    setLibraryOpen(true)
    setMediaOpen(false)
    if (query !== undefined) setLibrarySearch(current => ({ query, revision: current.revision + 1, focus }))
  }

  const setOnlineArtwork = async (enabled: boolean) => {
    setHomeError(null)
    setHomeConfiguring(true)
    try {
      const result = await window.mariana.backend.artworkConfigure(enabled)
      if (!result.ok) setHomeError(result.error || 'Could not update artwork settings')
    } catch {
      setHomeError('Could not update artwork settings')
    } finally {
      setHomeConfiguring(false)
    }
  }

  const [transportBusy, setTransportBusy] = useState(false)
  const [transportError, setTransportError] = useState('')
  const playing = playbackStatus?.state === 'playing' || playbackStatus?.state === 'crossfading'
  const activeTrack = !!playbackStatus?.media_id && (playing || playbackStatus.state === 'paused')
  const idle = !playbackStatus || ['idle', 'failed'].includes(playbackStatus.state)
  const canControl = backendState === 'ready' && !transportBusy
  const queueReady = (playbackStatus?.queue_count || queueCount) > 0
  const controlFlowPlayback = async (action: 'toggle' | 'previous' | 'next') => {
    const status = playbackStatusRef.current
    if (!canControl) return
    setTransportError('')
    if (idle && action === 'toggle' && !queueReady) {
      openLibrary()
      return
    }
    setTransportBusy(true)
    try {
      const backend = window.mariana.backend
      const operation = action === 'toggle' ? (status?.state === 'paused' ? 'play' : 'pause') : action
      const result = idle && action === 'toggle'
        ? await backend.startQueue()
        : status?.media_id && activeTrack ? await backend[operation](status.media_id) : null
      if (!result?.ok) setTransportError(result?.error || 'Playback changed. Try again.')
    } catch {
      setTransportError('Playback controls unavailable. Restart Mariana.')
    } finally {
      setTransportBusy(false)
    }
  }

  const refreshHomepage = async () => {
    setHomeError(null)
    setHomeRefreshing(true)
    try {
      const result = await window.mariana.backend.homepageRefresh()
      if (!result.ok) setHomeError(result.error || 'Could not refresh Home')
    } catch {
      setHomeError('Could not refresh Home')
    } finally {
      setHomeRefreshing(false)
    }
  }

  const configureHomepage = async (setting: 'startup' | 'online', enabled: boolean) => {
    setHomeError(null)
    setHomeConfiguring(true)
    try {
      const result = await window.mariana.backend.homepageConfigure(setting, enabled)
      if (!result.ok) setHomeError(result.error || 'Could not update Home settings')
    } catch {
      setHomeError('Could not update Home settings')
    } finally {
      setHomeConfiguring(false)
    }
  }

  const startTimer = (duration: string) => {
    sendCommand(`sleep ${duration} ${timerAction}`)
    setTimerOpen(false)
  }

  const toggleFavorite = async () => {
    const mediaId = playbackStatusRef.current?.media_id
    if (!mediaId || favoritePendingRef.current) return
    favoritePendingRef.current = true
    const epoch = favoriteRequestEpoch.current
    setFavoritePending(true)
    setFavoriteError(null)
    let result
    try {
      result = await window.mariana.backend.toggleFavorite(mediaId)
    } catch {
      result = { ok: false, error: 'Favourite update failed' }
    }
    if (epoch !== favoriteRequestEpoch.current) return
    favoritePendingRef.current = false
    setFavoritePending(false)
    if (!result.ok) setFavoriteError(result.error || 'Favourite update failed')
  }

  const replayPendingRef = useRef(false)
  const [replayPending, setReplayPending] = useState(false)
  const [replayFailure, setReplayFailure] = useState<{ mediaId: string; error: string } | null>(null)
  const replayCurrent = async () => {
    const mediaId = playbackStatusRef.current?.media_id
    if (backendState !== 'ready' || !mediaId || replayPendingRef.current) return
    replayPendingRef.current = true
    setReplayPending(true)
    setReplayFailure(null)
    try {
      const result = await window.mariana.backend.replay(mediaId)
      if (!result.ok) setReplayFailure({ mediaId, error: result.error || 'Could not replay this track' })
    } catch {
      setReplayFailure({ mediaId, error: 'Replay is unavailable' })
    } finally {
      replayPendingRef.current = false
      setReplayPending(false)
    }
  }

  const seekPlayback = async (targetSeconds: number, mediaId = playbackStatusRef.current?.media_id) => {
    const status = playbackStatusRef.current
    const validation = validateSeekIntent(
      status,
      mediaId,
      targetSeconds,
      backendState === 'ready',
    )
    if (!validation.ok || seekPendingRef.current || !status?.media_id) return
    seekPendingRef.current = true
    const epoch = seekRequestEpoch.current
    setSeekPending(true)
    setSeekError(null)
    let result
    try {
      result = await window.mariana.backend.seek(status.media_id, validation.targetSeconds)
    } catch {
      result = { ok: false, error: 'Seek failed' }
    }
    if (epoch !== seekRequestEpoch.current) return
    seekPendingRef.current = false
    setSeekPending(false)
    if (!result.ok) setSeekError(result.error || 'Seek failed')
  }

  const requestSearch = (direction: 'incremental' | 'next' | 'previous', query = search) => {
    window.dispatchEvent(new CustomEvent('mariana-search', { detail: { query, direction, tabId: activeTab } }))
  }

  const requestCommandSuggestions = (typedPrefix: string, initialSelection: 'first' | 'last' = 'first') => {
    const request = { typedPrefix, generation: autocompleteGenerationRef.current + 1 }
    autocompleteGenerationRef.current = request.generation
    autocompleteRequestRef.current = request
    autocompleteInitialSelectionRef.current = initialSelection
    setAutocompleteRequest(request)
    setAutocompleteProjection(null)
    setAutocompleteActiveIndex(0)
    setAutocompleteError(false)
    setAutocompletePending(!isInlineFind(typedPrefix) && !isNumberCommand(typedPrefix))
    setAutocompleteOpen(!isNumberCommand(typedPrefix))
  }

  const closeCommandSuggestions = () => {
    autocompleteGenerationRef.current += 1
    autocompleteRequestRef.current = {
      typedPrefix: autocompleteRequestRef.current.typedPrefix,
      generation: autocompleteGenerationRef.current,
    }
    setAutocompleteOpen(false)
    setAutocompletePending(false)
    setAutocompleteError(false)
    setAutocompleteProjection(null)
    setAutocompleteActiveIndex(0)
  }

  const acceptCommandSuggestion = (
    suggestionKey: string,
    expectedRequest: { typedPrefix: string; generation: number },
  ) => {
    const current = autocompleteRequestRef.current
    const projection = autocompleteProjection
    if (
      !autocompleteOpen
      || !projection
      || current.generation !== expectedRequest.generation
      || current.typedPrefix !== expectedRequest.typedPrefix
      || !isCommandSuggestionProjectionCurrent(projection, current.typedPrefix, current.generation)
    ) return
    const suggestion = projection.suggestions.find((candidate) => candidate.key === suggestionKey)
    if (!suggestion) return

    const accepted = {
      typedPrefix: suggestion.display_label,
      generation: autocompleteGenerationRef.current + 1,
    }
    autocompleteGenerationRef.current = accepted.generation
    autocompleteRequestRef.current = accepted
    setAutocompleteRequest(accepted)
    setAutocompleteOpen(false)
    setAutocompletePending(false)
    setAutocompleteError(false)
    setAutocompleteProjection(null)
    setAutocompleteActiveIndex(0)
  }

  const addTab = () => {
    const id = Math.max(0, ...tabs.map((tab) => tab.id)) + 1
    setTabs((current) => [...current, { id, title: `View ${id}` }])
    setActiveTab(id)
    closeHomepage()
  }

  const closeTab = (id: number) => {
    if (tabs.length === 1) return
    const index = tabs.findIndex((tab) => tab.id === id)
    const remaining = tabs.filter((tab) => tab.id !== id)
    setTabs(remaining)
    if (activeTab === id) setActiveTab(remaining[Math.max(0, index - 1)].id)
  }

  useArtworkStage(playbackStatus, homeArtwork, controlFlowPlayback, seekPlayback,
    canControl && activeTrack, playbackStatus?.seekable === true && !seekPending && backendState === 'ready', snapChapters)
  const chapterLabel = formatChapterLabel(playbackStatus?.chapter ?? null)
  const stationTracks = Array.isArray(stationStatus.next)
    ? stationStatus.next as Array<{ id?: string; title?: string; artist?: string; reasons?: string[] }>
    : []
  const activeDownloads = downloads.filter((job) => ['queued', 'running', 'paused'].includes(job.state)).length
  const seekEnabled = validateSeekIntent(
    playbackStatus,
    playbackStatus?.media_id,
    playbackStatus?.position_seconds,
    backendState === 'ready',
  ).ok
  const commandSuggestions = autocompleteProjection
    && isCommandSuggestionProjectionCurrent(
      autocompleteProjection,
      autocompleteRequest.typedPrefix,
      autocompleteRequest.generation,
    )
    ? autocompleteProjection.suggestions
    : []
  const floating = consolePopup && (homeOpen || libraryOpen)
  const scope = JSON.stringify([homeOpen, libraryOpen, activeTab])
  const [popupScope, setPopupScope] = useState(scope)
  if (scope !== popupScope) {
    setPopupScope(scope)
    setConsolePopup(false)
  }
  useEffect(()=>{
    if (!floating) return
    const escape = (event:KeyboardEvent) => {
      if (event.key==='Escape' && !document.querySelector('dialog[open]')) {
        setConsolePopup(false)
      }
    }
    window.addEventListener('keydown',escape)
    return ()=>window.removeEventListener('keydown',escape)
  },[floating])
  const showingFind = autocompleteOpen && isInlineFind(autocompleteRequest.typedPrefix)
  const activeSuggestionId = autocompleteOpen && commandSuggestions.length
    ? `command-suggestion-${autocompleteRequest.generation}-${autocompleteActiveIndex}`
    : undefined
  const commandSuggestionStatus = (() => {
    if (autocompletePending) return 'Loading command suggestions'
    if (autocompleteError) return 'Command suggestions unavailable'
    if (!commandSuggestions.length) return 'No command suggestions'
    const label = commandSuggestions.length === 1 ? 'suggestion' : 'suggestions'
    return `${commandSuggestions.length} command ${label}. Enter runs your command. Tab completes.`
  })()

  return (
    <main className={`app platform-${window.mariana.platform} theme-${themeName}`} style={style}>
      <header className="titlebar">
        <div className="brand" aria-label="Mariana">
          <img className="brand-mark" src={appIcon} alt="" /><span>mariana</span>
          <span className={`backend-dot ${backendState}`} title={`Backend: ${backendState}`} />
        </div>
        <div className="title-actions">
          <div className="command-autocomplete" onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) closeCommandSuggestions()
          }} onKeyDown={event => {
            if (event.key === 'Escape') {
              event.preventDefault()
              commandInput.current?.focus()
              closeCommandSuggestions()
            }
          }}>
            <span aria-hidden="true">&gt;</span>
            <input
              ref={commandInput}
              role="combobox"
              aria-label="Explore commands"
              aria-keyshortcuts="/"
              aria-autocomplete="list"
              aria-haspopup={showingFind ? "dialog" : "listbox"}
              aria-expanded={autocompleteOpen}
              aria-controls={showingFind ? 'command-find-results' : autocompleteOpen ? 'command-suggestion-list' : undefined}
              aria-activedescendant={activeSuggestionId}
              aria-busy={autocompletePending || undefined}
              aria-describedby={autocompleteOpen && !showingFind ? 'command-suggestion-status' : undefined}
              autoComplete="off"
              spellCheck={false}
              placeholder="Explore commands"
              value={autocompleteRequest.typedPrefix}
              onFocus={() => {
                if (!autocompleteOpen) requestCommandSuggestions(autocompleteRequestRef.current.typedPrefix)
              }}
              onChange={(event) => requestCommandSuggestions(event.target.value)}
              onKeyDown={(event) => {
                if (event.nativeEvent.isComposing) return
                if (event.key === 'Enter') {
                  event.preventDefault()
                  const line = event.currentTarget.value.trim()
                  if (!line) return
                  if (backendState !== 'ready') {
                    setDesktopNotice('The player is still starting. Press Enter again when ready.')
                    return
                  }
                  if (showingFind && /^[rl]?f(?:ind)?\s/i.test(line)) {
                    sendCommand(line)
                    return
                  }
                  closeCommandSuggestions()
                  event.currentTarget.blur()
                  setConsoleVisited(true)
                  setConsolePopup(homeOpen || libraryOpen)
                  sendCommand(line)
                  requestAnimationFrame(()=>document.querySelector<HTMLElement>(
                    '.terminal-pane:not([hidden]) .xterm-helper-textarea')?.focus())
                  const cleared = {...autocompleteRequestRef.current, typedPrefix: ''}
                  autocompleteRequestRef.current = cleared
                  setAutocompleteRequest(cleared)
                  return
                }
                if (showingFind) {
                  if (event.key === 'ArrowDown') {
                    event.preventDefault()
                    document.querySelector<HTMLButtonElement>('#command-find-results button:enabled')?.focus()
                  }
                  return
                }
                if (event.key === 'Tab' && !event.shiftKey && commandSuggestions.length) {
                  event.preventDefault()
                  const suggestion = commandSuggestions[autocompleteActiveIndex]
                  if (suggestion) acceptCommandSuggestion(suggestion.key, autocompleteRequest)
                  return
                }
                if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
                  event.preventDefault()
                  if (!autocompleteOpen) {
                    requestCommandSuggestions(
                      autocompleteRequestRef.current.typedPrefix,
                      event.key === 'ArrowUp' ? 'last' : 'first',
                    )
                    return
                  }
                  if (!commandSuggestions.length) return
                  const direction = event.key === 'ArrowDown' ? 1 : -1
                  setAutocompleteActiveIndex((index) => (
                    (index + direction + commandSuggestions.length) % commandSuggestions.length
                  ))
                }
              }}
            />
            <kbd className="command-shortcut" aria-hidden="true">/</kbd>
            {showingFind && <InlineFind key={autocompleteRequest.typedPrefix} line={autocompleteRequest.typedPrefix} playback={playbackStatus} />}
            {autocompleteOpen && !showingFind && (
              <div className="command-suggestion-popover">
                <p
                  id="command-suggestion-status"
                  className="command-suggestion-count"
                  role="status"
                  aria-live="polite"
                >
                  {commandSuggestionStatus}
                </p>
                <ul
                  id="command-suggestion-list"
                  role="listbox"
                  aria-label="Available commands"
                  aria-busy={autocompletePending || undefined}
                >
                  {!autocompletePending && !autocompleteError && commandSuggestions.map((suggestion, index) => (
                    <li
                      id={`command-suggestion-${autocompleteRequest.generation}-${index}`}
                      key={suggestion.key}
                      role="option"
                      aria-selected={index === autocompleteActiveIndex}
                      className={index === autocompleteActiveIndex ? 'active' : ''}
                      onMouseEnter={() => setAutocompleteActiveIndex(index)}
                      onMouseDown={(event) => event.preventDefault()}
                      onClick={() => acceptCommandSuggestion(suggestion.key, autocompleteRequest)}
                    >
                      <span className="command-suggestion-identity">
                        <strong>{suggestion.display_label}</strong>
                        {suggestion.matched_alias && <code>{suggestion.matched_alias}</code>}
                      </span>
                      <span>{suggestion.detail}</span>
                      <small>{suggestion.category} / {suggestion.risk}</small>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
          <div className="search-box">
            <span aria-hidden="true">⌕</span>
            <input
              aria-label="Search terminal"
              placeholder="Find output"
              value={search}
              onChange={(event) => { setSearch(event.target.value); requestSearch('incremental', event.target.value) }}
              onKeyDown={(event) => {
                if (event.key === 'Enter') requestSearch(event.shiftKey ? 'previous' : 'next')
                if (event.key === 'Escape') { setSearch(''); requestSearch('incremental', '') }
              }}
            />
            <button title="Find previous" aria-label="Find previous" onClick={() => requestSearch('previous')}>↑</button>
            <button title="Find next" aria-label="Find next" onClick={() => requestSearch('next')}>↓</button>
          </div>
          <label className="theme-select"><select aria-label="Terminal theme" value={themeName} onChange={(event) => {
            void applyTheme([event.target.value])
          }}>
            {Object.entries(themes).map(([id, value]) => <option key={id} value={id}>{value.name}</option>)}
          </select></label>
          <label className="theme-select"><select aria-label="Occasion decorations" value={holiday}
            onChange={event => setHoliday(event.target.value)}>
            <option value="auto">Local holidays</option><option value="vacation">Vacation</option>
            <option value="off">No decorations</option>
          </select></label>
          <PaletteEditor key={themeName} theme={theme} onSave={(key, color) => void applyTheme(['color', key, color])}
            onReset={() => void applyTheme(['reset'])} />
          <button aria-expanded={strudelOpen} onClick={() => {
            void window.mariana.backend.strudelOpen().then(result => {
              if (!result.ok) setDesktopNotice(result.error || 'The pattern editor could not open.')
            }).catch(() => setDesktopNotice('The pattern editor could not open.'))
          }}>Strudel</button>
          <button aria-expanded={accountsOpen} onClick={()=>setAccountsOpen(open=>!open)}>Connections</button>
          <button title="Decrease terminal font size" aria-label="Decrease terminal font size" onClick={() => setFontSize((value) => Math.max(10, value - 1))}>A−</button>
          <button title="Increase terminal font size" aria-label="Increase terminal font size" onClick={() => setFontSize((value) => Math.min(24, value + 1))}>A+</button>
          <button className={timerStatus.active ? 'active' : ''} aria-expanded={timerOpen} onClick={() => setTimerOpen((open) => !open)}>
            ◷ {timerStatus.active ? formatRemaining(timerStatus.remaining_seconds) : 'Sleep'}
          </button>
          <button aria-expanded={mediaOpen} aria-label="Open media workspace" onClick={() => setMediaOpen((open) => !open)}>Media</button>
          <button type="button" aria-label="Open Mini-player" onClick={() => void window.mariana.app.showMiniPlayer()}>Mini</button>
          <Shortcuts status={playbackStatus} seek={s=>void seekPlayback(s)} />
          <button title="Restart Mariana session" aria-label="Restart Mariana session" onClick={() => void window.mariana.terminal.restart()}>↻</button>
        </div>
        <FrameControls />
      </header>

      <nav className="tabbar" aria-label="Player view">
        <button type="button" className="desktop-home-button" aria-pressed={homeOpen && !libraryOpen} onClick={openHomepage}>Flow</button>
        <button type="button" className="desktop-home-button" aria-pressed={libraryOpen} onClick={() => openLibrary()}>Library</button>
        <button type="button" className="desktop-home-button" aria-pressed={!homeOpen && !libraryOpen} onClick={closeHomepage}>Console</button>
        {tabs.map((tab) => (
          <div key={tab.id} className={`terminal-tab ${activeTab === tab.id ? 'active' : ''}`}>
            <button role="tab" aria-selected={activeTab === tab.id} onClick={() => { setActiveTab(tab.id); closeHomepage() }}>{tab.title}</button>
            {tabs.length > 1 && <button className="tab-close" aria-label={`Close ${tab.title}`} onClick={() => closeTab(tab.id)}>×</button>}
          </div>
        ))}
        <button className="tab-add" aria-label="New terminal view" title="New terminal view" onClick={addTab}>+</button>
        <span>Shared Mariana session</span>
      </nav>

      <div className="desktop-player-view">
        {(!homeOpen || consoleVisited) && <section className={'terminal-frame mariana-desktop-terminal'+(floating ? ' is-output':'')} aria-label="Mariana terminal" aria-hidden={(!floating && (homeOpen || libraryOpen)) || undefined} inert={!floating && (homeOpen || libraryOpen)}>
          {floating && <button className="dismiss-output" type="button" title="Hide console without cancelling the running command" onClick={()=>setConsolePopup(false)}>Hide · Esc</button>}
          <div className="terminal-lights" aria-hidden="true"><i>›_</i><span>Mariana Console</span></div>
          <Suspense fallback={<p role="status">Opening console…</p>}>{tabs.map((tab) => (
            <div key={tab.id} className="terminal-pane" hidden={activeTab !== tab.id}>
              <TerminalSurface theme={theme} fontSize={fontSize} reducedMotion={reducedMotion} tabId={tab.id} interactive={floating || (!homeOpen && !libraryOpen)} />
            </div>
          ))}</Suspense>
        </section>}

        {backendFailed && (homeOpen || libraryOpen) && (
          <section className="backend-failure" role="alert">
            <h2>Mariana’s player is unavailable</h2>
            <p>{backendDiagnostic || 'The local player stopped.'}</p>
            <button type="button" onClick={closeHomepage}>Open Console</button>
          </section>
        )}
        {!backendFailed && libraryOpen && <LibraryWorkspace ready={backendState === 'ready'} search={librarySearch} />}
        {!backendFailed && homeOpen && !libraryOpen && (
          <div className={greeting ? 'desktop-flow-view with-verse' : 'desktop-flow-view'}>
            {greeting && <div className="occasion-verse">
              <strong>{greeting.label}</strong>
              <em>{greeting.poet ? '“' + greeting.line + '”' : greeting.line}</em>
              {greeting.poet && <span>— {greeting.poet}</span>}
            </div>}
            <HomepagePanel homepage={homepage} error={homeError} refreshing={homeRefreshing}
              onClose={closeHomepage} onRefresh={() => void refreshHomepage()}
              onOpenSettings={() => setHomeSettingsOpen((open) => !open)}
              onEnableDiscovery={() => void configureHomepage('online', true)}
              onOpenLink={(link) => { void window.mariana.openExternal(link).catch(() => setHomeError('Could not open this source')) }}
              loadImage={window.mariana.backend.homepageImageData}
              selectionApi={window.mariana.backend} backendReady={backendState === 'ready'}
              playback={playbackStatus} video={homeVideo} reducedMotion={reducedMotion}
              artwork={homeArtwork} loadArtwork={window.mariana.backend.artworkData}
              onTransport={(action) => void controlFlowPlayback(action)}
              onOpenLibrary={() => openLibrary()}
              onOpenMedia={(view = 'queue') => { setMediaView(view); setMediaOpen(true) }}
              active={!strudelOpen && !accountsOpen}
              settings={homeSettingsOpen ? (
                <fieldset className="homepage-settings" disabled={!homepage || homeConfiguring}>
                  <legend>Home settings</legend>
                  <label><input type="checkbox" checked={Boolean(homepage?.show_on_startup)}
                    onChange={(event) => void configureHomepage('startup', event.target.checked)} /> Open in Flow</label>
                  <label><input type="checkbox" checked={Boolean(homepage?.online_enabled)}
                    onChange={(event) => void configureHomepage('online', event.target.checked)} /> Enable online discovery</label>
                  <label><input type="checkbox" disabled={!homeArtwork} checked={Boolean(homeArtwork?.automatic_online)}
                    onChange={(event) => void setOnlineArtwork(event.target.checked)} /> Fetch artwork for current tracks</label>
                </fieldset>
              ) : undefined}
            />
          </div>
        )}
      </div>

      <footer className="statusbar" aria-label="Playback and player status">
        <div className="desktop-player-row">
          <div className="desktop-transport" role="group" aria-label="Player controls">
            <button type="button" aria-label="Previous track" data-shortcut="Previous · Shift P" title="Previous track" disabled={!canControl || !activeTrack}
              onClick={() => void controlFlowPlayback('previous')}><PlayerIcon name="previous" /></button>
            <button type="button" aria-label={playing ? 'Pause' : 'Play'} data-shortcut={playing ? 'Pause · Space' : 'Play · Space'} disabled={!canControl || !(activeTrack || idle)}
              title={idle ? (queueReady ? 'Play the first queue item' : 'Choose a track from Library') : playing ? 'Pause' : 'Play'}
              onClick={() => void controlFlowPlayback('toggle')}><PlayerIcon name={playing ? 'pause' : 'play'} /></button>
            <button type="button" aria-label="Next track" data-shortcut="Next · Shift N" title="Next track" disabled={!canControl || !activeTrack}
              onClick={() => void controlFlowPlayback('next')}><PlayerIcon name="next" /></button>
          </div>
          {playbackStatus?.media_id && <TrackTools key={playbackStatus.media_id} status={playbackStatus} error={setTransportError} />}
          <PlaybackStatusBar
            status={playbackStatus}
            unavailableReason={backendDiagnostic}
            favoritePending={favoritePending}
            favoriteError={favoriteError}
            onToggleFavorite={() => void toggleFavorite()}
            reducedMotion={reducedMotion}
            artwork={homeArtwork?.media_id === playbackStatus?.media_id ? homeArtwork : null}
            loadArtwork={window.mariana.backend.artworkData}
            activity={hotspots?.media_id === playbackStatus?.media_id ? hotspots?.activity : undefined}
            onReplay={() => void replayCurrent()}
            replayDisabled={backendState !== 'ready' || replayPending || seekPending}
            seekError={replayFailure && replayFailure.mediaId === playbackStatus?.media_id ? replayFailure.error : seekError}
            timeline={playbackStatus && <PlaybackTimeline status={playbackStatus} seekEnabled={seekEnabled}
              seekPending={seekPending} snapChapters={snapChapters} hotspots={hotspots}
              onSeek={(targetSeconds, mediaId) => void seekPlayback(targetSeconds, mediaId)} />}
          />
        </div>
        {transportError && <div role="status">{transportError} <button type="button"
          onClick={() => setTransportError('')}>Dismiss</button></div>}
        <div className="statusbar-operations" aria-label="Desktop operational status">
          <div className="dock-actions" role="group" aria-label="Player tools">
            <LyricsDock ready={backendState === 'ready'} status={playbackStatus} />
            {playbackStatus?.media_id && <ListeningDetails key={playbackStatus.media_id}
              status={playbackStatus} defaultSnap={snapChapters} />}
            <StudioDesk ready={backendState === 'ready'} send={sendCommand} />
            <PulseFX ready={backendState === 'ready'} status={playbackStatus}
              explore={prefix => {
                setConsolePopup(false)
                commandInput.current?.focus()
                requestCommandSuggestions(prefix)
              }} />
            <MediaStudio ready={backendState === 'ready'} status={playbackStatus} />
            <button type="button" aria-expanded={stationOpen} aria-label="Station recommendations"
              title={'Station · ' + String(stationStatus.state || 'stopped') + ' · ' + Number(stationStatus.ready_ahead || 0) + '/10 ready'}
              onClick={() => setStationOpen(open => !open)}>
              <DockIcon name="station" /><span>Station</span>
              {Number(stationStatus.ready_ahead) > 0 && <small>{Number(stationStatus.ready_ahead)}/10</small>}
            </button>
            <button type="button" aria-label="Open queue tree" title={'Queue · ' + queueCount}
              onClick={() => { setMediaView('queue'); setMediaOpen(true) }}>
              <DockIcon name="queue" /><span>Queue</span><small>{queueCount.toLocaleString()}</small>
            </button>
            {activeDownloads > 0 && <button type="button" aria-label="Open downloads" title="Downloads"
              onClick={() => { setMediaView('downloads'); setMediaOpen(true) }}>
              <DockIcon name="downloads" /><span>Downloads</span><small>{activeDownloads}</small>
            </button>}
            <button type="button" role="switch" aria-checked={!reducedMotion} aria-label="Motion"
              title={reducedMotion ? 'Turn motion on' : 'Turn motion off'} onClick={() => setReducedMotion(value => !value)}>
              <DockIcon name="motion" /><span>Motion</span><i className="dock-switch" aria-hidden="true" />
            </button>
            {update.state === 'downloaded' ? (
              <button type="button" className="update-ready" disabled={!update.safeToInstall}
                title={update.safeToInstall ? 'Install update' : 'Update ready when idle'}
                aria-label="Install update" onClick={() => void window.mariana.updates.install()}>
                <DockIcon name="downloads" /><span>{update.safeToInstall ? 'Install ' + update.version : 'Install when idle'}</span>
              </button>
            ) : (
              <button type="button" title="Check for updates" aria-label="Check for updates"
                disabled={['checking', 'downloading'].includes(String(update.state))}
                onClick={() => void window.mariana.updates.check()}>
                <DockIcon name="refresh" /><span>Updates</span>
              </button>
            )}
          </div>
          <details className="player-diagnostics">
            <summary>Player status{broadcastStatus.error ? ' · Check cast' : ''}</summary>
            <div className="dock-readings" role="group" aria-label="Player status">
            <span title="Terminal connection"><i data-state={backendState} aria-hidden="true" />PTY {backendState} · {window.mariana.platform}</span>
            <span title="Program loudness normalization">RG {Number(loudnessStatus.replaygain_db || 0).toFixed(1)} dB{loudnessStatus.live_leveling ? ' · live' : ''}</span>
            <span title={String(broadcastStatus.error || 'Icecast source status')}>Cast {String(broadcastStatus.state || 'idle')}{broadcastStatus.codec ? ' · ' + String(broadcastStatus.codec) : ''}{broadcastStatus.reconnects ? ' · ↻' + String(broadcastStatus.reconnects) : ''}</span>
            <span>Station {String(stationStatus.state || 'stopped')}</span>
            <span aria-live="polite">Update {update.state === 'downloading' ? Math.round(update.percent || 0) + '%' : update.state}</span>
            </div>
          </details>
          {chapterLabel && <span className="chapter-status" title={chapterLabel}>{trimDisplayCells(chapterLabel, 64)}</span>}
          {desktopNotice && <span role="status" className="dock-notice" title={desktopNotice}>{desktopNotice}</span>}
        </div>
      </footer>

      {strudelOpen && <div className="studio-backdrop"><StrudelPanel projection={strudel} api={window.mariana.backend} onClose={() => setStrudelOpen(false)} /></div>}
      {accountsOpen && <AccountConnections close={()=>setAccountsOpen(false)} />}
      {timerOpen && (
        <aside className="timer-popover" aria-label="Sleep timer">
          <div className="popover-heading"><strong>Sleep timer</strong><button onClick={() => setTimerOpen(false)}>×</button></div>
          <p>Fade through the final 10 minutes, then {timerAction}.</p>
          <div className="preset-grid">{TIMER_PRESETS.map((minutes) => <button key={minutes} onClick={() => startTimer(`${minutes}m`)}>{minutes} min</button>)}</div>
          <div className="timer-custom">
            <input aria-label="Custom timer duration" value={customTimer} onChange={(event) => setCustomTimer(event.target.value)} />
            <select aria-label="Timer action" value={timerAction} onChange={(event) => setTimerAction(event.target.value as 'pause' | 'stop')}><option value="pause">Pause</option><option value="stop">Stop</option></select>
            <button className="primary" onClick={() => startTimer(customTimer)}>Start</button>
          </div>
          <button className="cancel-timer" onClick={() => { sendCommand('sleep cancel'); setTimerOpen(false) }}>Cancel active timer</button>
        </aside>
      )}
      {stationOpen && (
        <aside className="station-popover" aria-label="Station upcoming tracks">
          <div className="popover-heading">
            <strong>Station · next {stationTracks.length}</strong>
            <button aria-label="Close station tracks" onClick={() => setStationOpen(false)}>×</button>
          </div>
          <p>
            {String(stationStatus.scope || 'hybrid')} · {String(stationStatus.progress || stationStatus.state || 'stopped')}
          </p>
          <ol>
            {stationTracks.map((track, index) => (
              <li key={track.id || `${track.title}-${index}`}>
                <strong>{track.title || 'Untitled track'}</strong>
                {track.artist && <span>{track.artist}</span>}
                {track.reasons?.length && <small>{track.reasons.join(' · ')}</small>}
              </li>
            ))}
          </ol>
          {!stationTracks.length && <p>No validated recommendations are ready yet.</p>}
        </aside>
      )}
      {mediaOpen && (
        <aside className="media-drawer" aria-label="Media workspace">
          <div className="popover-heading">
            <strong>Media workspace</strong>
            <button aria-label="Close media workspace" onClick={() => setMediaOpen(false)}>Close</button>
          </div>
          <nav aria-label="Media workspace sections">
            {(['queue', 'playlists', 'albums', 'downloads', 'audio'] as MediaView[]).map((view) => (
              <button key={view} className={mediaView === view ? 'active' : ''} onClick={() => setMediaView(view)}>
                {view[0].toUpperCase() + view.slice(1)}
              </button>
            ))}
          </nav>
          {mediaView === 'audio' && (
            <ListeningControls key={backendState} ready={backendState === 'ready'} status={playbackStatus}
              seekEnabled={seekEnabled && !seekPending} onSeek={(target) => void seekPlayback(target)} />
          )}
          {mediaView === 'queue' && (
            <section aria-label="Queue tree">
              <div className="drawer-actions">
                <button onClick={() => sendCommand('queue previous')}>Previous</button>
                <button onClick={() => sendCommand('queue next')}>Next</button>
                <button onClick={() => sendCommand('queue undo')}>Undo</button>
                <button onClick={() => sendCommand('queue order shuffle')}>Shuffle</button>
              </div>
              <QueueTree nodes={queueTree} />
            </section>
          )}
          {mediaView === 'playlists' && (
            <section aria-label="Playlists">
              {!playlists.length && <p className="empty-state">No playlists have been created.</p>}
              {playlists.map((playlist) => (
                <article className="media-card" key={playlist.id}>
                  <div><strong>{playlist.name}</strong><small>{playlist.tracks} tracks / revision {playlist.revision}</small></div>
                  <div className="card-actions">
                    <button onClick={() => sendCommand(`playlist play ${quoteCommand(playlist.name)}`)}>Play</button>
                    <button onClick={() => sendCommand(`playlist queue ${quoteCommand(playlist.name)}`)}>Queue</button>
                  </div>
                </article>
              ))}
            </section>
          )}
          {mediaView === 'albums' && (
            <section aria-label="Albums">
              <form className="album-search" onSubmit={(event) => { event.preventDefault(); if (albumQuery.trim()) sendCommand(`album search ${quoteCommand(albumQuery.trim())}`) }}>
                <input aria-label="Search albums" placeholder="Artist or album" value={albumQuery} onChange={(event) => setAlbumQuery(event.target.value)} />
                <button type="submit">Search</button>
              </form>
              {selectedAlbum && (
                <article className="selected-album">
                  <strong>{selectedAlbum.title}</strong><span>{selectedAlbum.artist}</span>
                  <ol>{selectedAlbum.tracks?.map((track) => <li key={track.position}>{track.position} {track.title} <small>{track.status}</small></li>)}</ol>
                </article>
              )}
              {albumResults.map((album) => (
                <article className="media-card" key={album.id}>
                  <div><strong>{album.title}</strong><small>{album.artist || 'Unknown artist'}{album.date ? ` / ${album.date}` : ''}</small></div>
                  <div className="card-actions">
                    <button onClick={() => sendCommand(`album show ${album.id}`)}>Details</button>
                    <button onClick={() => sendCommand(`album play ${album.id}`)}>Play</button>
                    <button onClick={() => sendCommand(`album queue ${album.id}`)}>Queue</button>
                  </div>
                </article>
              ))}
            </section>
          )}
          {mediaView === 'downloads' && (
            <section aria-label="Downloads">
              {!downloads.length && <p className="empty-state">No download jobs.</p>}
              {downloads.map((job) => {
                const overall = job.total_items ? Math.round((job.completed_items / job.total_items) * 100) : 0
                return (
                  <article className="download-card" key={job.job_id} aria-label={`Download job ${job.job_id}`}>
                    <div><strong>{job.kind} / {job.state}</strong><code>{job.job_id}</code></div>
                    <progress aria-label={`Download progress for ${job.job_id}`} max="100" value={overall}>{overall}%</progress>
                    <small>{job.completed_items}/{job.total_items} tracks{job.error ? ` / ${job.error}` : ''}</small>
                    <div className="card-actions">
                      {job.state === 'running' && <button onClick={() => sendCommand(`download-ya pause ${job.job_id}`)}>Pause</button>}
                      {job.state === 'paused' && <button onClick={() => sendCommand(`download-ya resume ${job.job_id}`)}>Resume</button>}
                      {['queued', 'running', 'paused'].includes(job.state) && <button onClick={() => sendCommand(`download-ya cancel ${job.job_id}`)}>Cancel</button>}
                    </div>
                  </article>
                )
              })}
            </section>
          )}
        </aside>
      )}
    </main>
  )
}
