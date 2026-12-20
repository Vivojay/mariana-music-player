export type FavoriteStatus = {
  available: boolean
  /** Saved-favourite heart, independent of the star assessment. */
  is_favorite: boolean
  toggle_enabled: boolean
  unavailable_reason: string | null
  /** Zero means unrated; an older heart-only payload remains unrated. */
  rating?: number
  maximum?: 5
}

export type PlaybackChapterMarker = {
  title: string
  start_time: number
  end_time: number
  start_percent: number
  end_percent: number
  index: number
  count: number
  current: boolean
  liked?: boolean
}

export type PlaybackState =
  | 'idle'
  | 'resolving'
  | 'buffering'
  | 'playing'
  | 'paused'
  | 'seeking'
  | 'crossfading'
  | 'failed'
  | 'stopping'

export type PlaybackSource =
  | 'local'
  | 'youtube'
  | 'url'
  | 'podcast'
  | 'radio'
  | 'recommendation'

export type PlaybackStatus = {
  schema_version: 8
  state: PlaybackState
  display_state: string
  media_id: string | null
  title: string | null
  artist: string | null
  source: PlaybackSource | null
  position_seconds: number
  duration_seconds: number | null
  percent: number | null
  buffered_seconds: number
  playback_rate?: number
  finite: boolean
  live: boolean
  seekable: boolean
  library_index: number | null
  queue_position: number | null
  queue_count: number
  favorite: FavoriteStatus
  chapter: {
    title: string
    start_time: number
    end_time: number
    index?: number | null
    count?: number | null
  } | null
  /** Optional while restoring snapshots emitted by pre-v7 backends. */
  chapter_markers?: PlaybackChapterMarker[]
  replaygain_db: number
  live_leveling: boolean
  safe_error: string | null
  policy: {
    blocked: boolean
    playable: boolean
    unavailable_reason: string | null
  }
  region: {
    active: boolean
    start_seconds: number | null
    end_seconds: number | null
  }
}

export type PlaybackHotspotBin = {
  start_seconds: number
  end_seconds: number
  play_starts: number
  play_resumes: number
  pauses: number
  seek_destinations: number
  total: number
  intensity: number
  scaling: 'log1p'
}

export type PlaybackHotspots = {
  schema_version: 1
  media_id: string
  label: 'Personal interaction hotspots'
  scaling: 'log1p'
  bin_seconds: number
  bins: PlaybackHotspotBin[]
  activity?: { starts: number; finishes: number }
}

export type PlaybackResumeOffer = {
  schema_version: 1
  media_id: string
  position_seconds: number
  duration_seconds: number
}

export type HomepageItem = {
  catalogue?: {
    language: string, region: string, category: string,
    kind: 'programme' | 'station', health: string, validated_at: string
  }
  id: string
  title: string
  summary: string | null
  source: string
  published_at: string | null
  link: string | null
  logo_key?: string
  image_key: string | null
  image_mime: 'image/jpeg' | 'image/png' | 'image/webp' | null
}

export type HomepageSection = {
  key: string
  title: string
  items: HomepageItem[]
}

export type HomepageProjection = {
  schema_version: 2
  show_on_startup: boolean
  online_enabled: boolean
  state: 'offline' | 'loading' | 'ready' | 'stale' | 'partial' | 'error'
  refreshed_at: number | null
  safe_message: string | null
  sections: HomepageSection[]
  open_requested?: boolean
}

export type ArtworkStatus = {
  schema_version: 1
  media_id: string | null
  state: 'idle' | 'loading' | 'ready' | 'unavailable' | 'error' | 'disabled'
  available: boolean
  automatic_online: boolean
  cache_key: string | null
  mime_type: 'image/jpeg' | 'image/png' | 'image/webp' | null
  source: 'embedded' | 'adjacent' | 'cache' | 'provider' | null
  unavailable_reason: string | null
  save_result?: string
  show_requested?: boolean
}

export type DiscoveryTrack = {
  id: string
  title: string
  artist: string
  duration: number | null
  position: number
}

export type DiscoveryCandidate = Omit<DiscoveryTrack, 'position'> & {
  source: 'local' | 'youtube' | 'url' | 'podcast' | 'radio' | 'recommendation' | 'catalog'
  match: 'recording-id' | 'metadata' | 'provider-result' | 'published-media' | 'saved-media'
  playable: boolean
  published_at?: string
  explicit?: boolean
}

export type DiscoverySelection = {
  page?: number
  has_more?: boolean
  schema_version: 1
  request_id: string
  revision: number
  item_id: string
  state: 'loading' | 'tracks' | 'choices' | 'working' | 'complete' | 'error' | 'closed'
  title: string
  artist: string | null
  tracks: DiscoveryTrack[]
  candidates: DiscoveryCandidate[]
  message: string | null
}

export type ArtworkDataResult = {
  ok: true
  dataUrl: string
} | {
  ok: false
  error: string
}

export function formatChapterLabel(chapter: PlaybackStatus['chapter']): string {
  if (!chapter) return ''
  const title = chapter.title?.trim() ?? ''
  const index = Number(chapter.index)
  const count = Number(chapter.count)
  const position = Number.isInteger(index) && Number.isInteger(count) && index >= 1 && index <= count
    ? `Ch ${index}/${count}`
    : ''
  return position && title ? `${position} · ${title}` : position || title
}

type BackendEventName = 'starting' | 'ready' | 'playback' | 'fx-pulse' | 'hotspots' | 'resume-offer' | 'video' | 'video-window' | 'desktop-download' | 'homepage' | 'discovery' | 'artwork' | 'lyrics' | 'equalizer' | 'crossfade' | 'strudel' | 'strudel-render-requested' | 'station' | 'sleep' | 'broadcast' | 'loudness' | 'queue' | 'playlist' | 'album' | 'download' | 'theme' | 'desktop-open' | 'desktop-preferences' | 'desktop-notice' | 'publisher-blocked' | 'focus-recovery' | 'update-safe' | 'update-prepared' | 'shutdown-ack' | 'fatal-error' | 'control-result'

export type BackendEvent = {
  event: Exclude<BackendEventName, 'playback'>
  payload: Record<string, unknown>
  timestamp: number
} | {
  event: 'playback'
  payload: PlaybackStatus
  timestamp: number
}

export type BackendSnapshot = {
  ready: boolean
  diagnostic: string | null
  desktopNotice: string | null
  closeButtonBehavior: 'tray' | 'quit'
  playbackState: string
  sleepActive: boolean
  playback: PlaybackStatus | null
  strudel?: import('./strudelProjects.js').StrudelProjection | null
  focusRecovery?: import('./focusRecovery.js').FocusRecovery | null
  hotspots?: PlaybackHotspots | null
  homepage?: HomepageProjection | null
  artwork?: ArtworkStatus | null
  video?: import('./localVideo.js').LocalVideoStatus | null
}

export type MiniPlayerSnapshot = {
  ready: boolean
  diagnostic: string | null
  playback: PlaybackStatus | null
  hotspots?: PlaybackHotspots | null
  video?: import('./localVideo.js').LocalVideoStatus | null
  videoTimestamp?: number | null
  artwork?: ArtworkStatus | null
}

export type FindRow = {number:number; key:string; title:string; detail:string; mediaId:string | null;
  liked:boolean; blocked:boolean; canLike:boolean}
export type FindIntent = 'play' | 'like' | 'unlike' | 'block' | 'unblock'
export type LibraryRow = { number: number; title: string; detail: string; key: string }
export type LibraryPage = { rows: LibraryRow[]; total: number; offset: number }

export type StreamPage = {
  count: number
  seconds: number
  partial: boolean
  plays: { started: number; seconds: number }[]
}

export type StageData = {
  mode: 'off' | 'once' | 'infinite'
  cache: 'local' | 'cached' | 'saving' | 'stream'
  wave: 'offer' | 'pending' | 'ready' | 'unavailable'
  download: boolean
  peaks: number[]
}
export type PulseMeter = {
  revision?: number; editor?: unknown; fresh?: boolean; warning?: string
  enabled: boolean; pending: boolean; fault: boolean; phase?: number; input?: number; output?: number
  alignment?: number; history?: number; delay?: number; level?: number; timeSlot?: number; volumeSlot?: number
  hold?: boolean; notes?: number[]; ports?: string[]; midiError?: boolean
}
export type DesktopControlResult = {
  palette?: { name: string; colors: unknown }
  studio?: unknown
  pulse?: PulseMeter
  languageText?: string
  streams?: StreamPage
  capture?: boolean
  ok: boolean
  error?: string
  library?: LibraryPage
  players?: string[]
  labels?: string[]
  mediaStatus?: string
  pending?: boolean
}

export type PlayerStageResult = DesktopControlResult & { stage?: StageData }
export type FavoriteToggleResult = DesktopControlResult

export type SeekResult = DesktopControlResult

export type CommandCatalogRisk = 'read-only' | 'state-changing' | 'destructive' | 'external-action'

export type CommandCatalogForm = {
  tokens: string[]
  argument_kinds: string[]
  flags: string[]
}

export type CommandCatalogEntry = {
  key: string
  canonical: string
  category: string
  summary: string
  risk: CommandCatalogRisk
  aliases: string[]
  forms: CommandCatalogForm[]
  availability: string[]
}

export type CommandCatalogSnapshot = {
  schema_version: 1
  entries: CommandCatalogEntry[]
}

export type CommandCatalogOptions = {
  includeCompatibility?: boolean
  typedPrefix?: string
}

export type CommandCatalogResult = {
  ok: true
  catalog: CommandCatalogSnapshot
} | {
  ok: false
  error: string
}

function displayCells(value: string): number {
  return Array.from(value).reduce((total, character) => {
    if (/\p{Mark}/u.test(character)) return total
    return total + ((character.codePointAt(0) || 0) > 0xff ? 2 : 1)
  }, 0)
}

export function trimDisplayCells(value: string, maximum: number): string {
  if (displayCells(value) <= maximum) return value
  let result = ''
  let cells = 0
  for (const character of Array.from(value)) {
    const width = /\p{Mark}/u.test(character) ? 0 : (character.codePointAt(0) || 0) > 0xff ? 2 : 1
    if (cells + width > maximum - 1) break
    result += character
    cells += width
  }
  return `${result.trimEnd()}…`
}

export type UpdateState = {
  state: 'disabled' | 'idle' | 'checking' | 'available' | 'downloading' | 'downloaded' | 'error'
  version?: string
  percent?: number
  message?: string
  safeToInstall?: boolean
}

export type TerminalExit = {
  code: number
  intentional: boolean
}

export type DesktopVideoControls = {
  videoStatus?(): Promise<DesktopControlResult>
  videoConfigure?(mediaId: string, mode: 'audio' | 'video'): Promise<DesktopControlResult>
  videoFilter?(mediaId: string, preset: string, threshold?: number): Promise<DesktopControlResult>
  videoCaptionFile?(mediaId: string, replace: boolean): Promise<DesktopControlResult>
  videoCaptionSelect?(mediaId: string, revision: number, trackId: string): Promise<DesktopControlResult>
  videoCaptionLanguages?(mediaId: string, languages: string[]): Promise<DesktopControlResult>
  videoCaptionAutomatic?(mediaId: string): Promise<DesktopControlResult>
  videoCaptionConfigure?(mediaId: string, action: 'on' | 'off' | 'clear' | 'shift' | 'set-offset', value?: number): Promise<DesktopControlResult>
  videoAudioOffset?(mediaId: string, value: number, relative: boolean): Promise<DesktopControlResult>
}

export type MarianaDesktopApi = {
  terminal: {
    write(data: string): void
    resize(cols: number, rows: number): void
    restart(): Promise<void>
    history(): Promise<string>
    onData(callback: (data: string) => void, replayHistory?: boolean): () => void
    onExit(callback: (event: TerminalExit) => void): () => void
  }
  backend: DesktopVideoControls & {
    snapshot(): Promise<BackendSnapshot>
    startQueue(): Promise<DesktopControlResult>
    applyTheme(args: string[]): Promise<DesktopControlResult>
    homepageMedia(itemId: string): Promise<DesktopControlResult>
    findPage(line:string, offset:number): Promise<DesktopControlResult & {rows?:FindRow[]; total?:number}>
    findAction(line:string, number:number, key:string, intent:FindIntent): Promise<DesktopControlResult>
    listeningHistory(mode: string, offset: number): Promise<DesktopControlResult & {rows?: {key: string; title: string; detail: string; playable: boolean}[]; more?: boolean}>
    playHistory(key: string): Promise<DesktopControlResult>
    libraryPage(query: string, offset: number): Promise<DesktopControlResult>
    librarySelect(number: number, key: string, intent: 'play' | 'queue'): Promise<DesktopControlResult>
    commandCatalog(options?: CommandCatalogOptions): Promise<CommandCatalogResult>
    toggleFavorite(mediaId: string): Promise<FavoriteToggleResult>
    setRating(mediaId: string, rating: number): Promise<DesktopControlResult>
    replay(mediaId: string): Promise<DesktopControlResult>
    seek(mediaId: string, targetSeconds: number): Promise<SeekResult>
    onEvent(callback: (event: BackendEvent) => void): () => void
    play(mediaId: string): Promise<DesktopControlResult>
    pause(mediaId: string): Promise<DesktopControlResult>
    previous(mediaId: string): Promise<DesktopControlResult>
    next(mediaId: string): Promise<DesktopControlResult>
    videoWindow(open: boolean): Promise<DesktopControlResult>
    equalizerStatus(): Promise<import('./equalizer.js').EqualizerResult>
    equalizerConfigure(intent: import('./equalizer.js').EqualizerIntent): Promise<import('./equalizer.js').EqualizerResult>
    discoveryBegin(itemId: string, requestId: string, page?: number): Promise<DesktopControlResult>
    discoveryChoose(requestId: string, revision: number, choiceId: string, intent: 'versions' | 'play' | 'queue'): Promise<DesktopControlResult>
    discoveryCancel(requestId: string): Promise<DesktopControlResult>
    downloadCurrent(mediaId: string, format: 'mp3' | 'mp4'): Promise<DesktopControlResult>
    downloadStatus(): Promise<DesktopControlResult>
    homepageRefresh(): Promise<DesktopControlResult>
    homepageOpen(): Promise<DesktopControlResult>
    homepageConfigure(setting: 'startup' | 'online', enabled: boolean): Promise<DesktopControlResult>
    homepageImageData(cacheKey: string): Promise<ArtworkDataResult>
    focusRecoveryRetry(): Promise<DesktopControlResult>
    mediaStudio?(intent: import('./mediaStudioProtocol.js').StudioAction): Promise<import('./mediaStudioProtocol.js').StudioResult>
    chapterLike(mediaId: string, start: number, liked: boolean): Promise<DesktopControlResult>
    languageText?(mediaId:string,ticket:number,target:string,start:boolean): Promise<DesktopControlResult>
    studio?(kind: string): Promise<DesktopControlResult>
    pulse?(request: Record<string, unknown>): Promise<DesktopControlResult>
    playerStage?(mediaId: string, action: 'status' | 'loop' | 'wave' | 'prepare'): Promise<PlayerStageResult>
    streamTimes(mediaId: string, offset: number): Promise<DesktopControlResult>
    lyricsStatus(): Promise<DesktopControlResult>
    lyricsRequest(mediaId: string, refresh: boolean, extras?: boolean): Promise<DesktopControlResult>
    lyricsSearch(mediaId: string, title: string, artist: string): Promise<DesktopControlResult>
    lyricsPick(mediaId: string, choice: number, ticket: number): Promise<DesktopControlResult>
    lyricsOffset(mediaId: string, offsetMs: number): Promise<DesktopControlResult>
    lyricsHide(): Promise<DesktopControlResult>
    artworkConfigure(enabled: boolean): Promise<DesktopControlResult>
    artworkShow(mediaId: string, fetch: boolean): Promise<DesktopControlResult>
    artworkDownload(mediaId: string): Promise<DesktopControlResult>
    artworkData(cacheKey: string): Promise<ArtworkDataResult>
    crossfadeConfigure(seconds: number): Promise<DesktopControlResult>
    accounts?(args: string[]): Promise<import('./connectionProjection.js').AccountReply>
    strudelOpen(): Promise<DesktopControlResult>
    strudelSave(input: import('./strudelProjects.js').StrudelSaveInput): Promise<DesktopControlResult>
    strudelDelete(projectId: string, revision: number): Promise<DesktopControlResult>
    strudelPreview(input: import('./strudelProjects.js').StrudelPreviewInput): Promise<DesktopControlResult>
  }
  updates: {
    check(): Promise<void>
    install(): Promise<boolean>
    onState(callback: (state: UpdateState) => void): () => void
  }
  clipboard: {
    writeText(value: string): Promise<void>
  }
  app: {
    windowControl?(action: 'minimize' | 'maximize' | 'close'): Promise<void>
    close(): Promise<void>
    showMiniPlayer(): Promise<void>
  }
  openExternal(url: string): Promise<void>
  platform: string
}

export type MarianaMiniPlayerApi = Required<DesktopVideoControls> & {
  artworkData?(cacheKey: string): Promise<ArtworkDataResult>
  waveform?(mediaId: string, intent: 'wave' | 'prepare'): Promise<PlayerStageResult>
  downloadCurrent(mediaId: string, format: 'mp3' | 'mp4'): Promise<DesktopControlResult>
  downloadStatus(): Promise<DesktopControlResult>
  snapshot(): Promise<MiniPlayerSnapshot>
  onSnapshot(callback: (snapshot: MiniPlayerSnapshot) => void): () => void
  play(mediaId: string): Promise<DesktopControlResult>
  pause(mediaId: string): Promise<DesktopControlResult>
  previous(mediaId: string): Promise<DesktopControlResult>
  next(mediaId: string): Promise<DesktopControlResult>
  showMain(): Promise<void>
  seek(mediaId: string, targetSeconds: number): Promise<SeekResult>
  hide(): Promise<void>
  platform: string
}
