import { PlayerIcon } from './PlayerIcon'
import { CurrentCover } from './NowPlayingTitle'
import { useEffect, useId, useRef, useState, type ReactNode } from 'react'
import { ReleaseSelection, type ReleaseSelectionApi } from './ReleaseSelection'
import { homepageSearch } from './homepageSearch'
import { homepageVideoPreview, type HomepageVideoPreview } from './homepageVideo'
import './homepagePanel.css'
import type { LocalVideoStatus } from './localVideo'
import type { ArtworkDataResult, ArtworkStatus, HomepageItem, HomepageProjection, PlaybackStatus } from './shared'
import './flow.css'
import './editorialHome.css'
import '../web/player/publisher-viewer.js'
import '../web/player/publisher-viewer.css'
import { featuredStories, initialEditorialLayout, publisherName, tickerStory, type EditorialLayout } from './editorialHome'

const listening = (globalThis as typeof globalThis & { MarianaListening?: {
  titles: string[]
  chart(index: number, external: (url: string) => void): void
  article(item: HomepageItem, request: (id: string) => Promise<unknown>, external: (url: string) => void): void
  close(): void
} }).MarianaListening
const coverPhoto = new URL('./home-cover.webp', import.meta.url).href
const sectionOrder = ['following-news', 'on-tour', 'culture', 'publisher-editions', 'pitchfork-news', 'releases', 'artist-spotlight', 'local']

type HomepagePanelProps = {
  homepage: HomepageProjection | null
  error?: string | null
  refreshing?: boolean
  onClose(): void
  onRefresh(): void
  onOpenSettings(): void
  onEnableDiscovery(): void
  onOpenLink(url: string): void
  loadImage(cacheKey: string): Promise<ArtworkDataResult>
  settings?: ReactNode
  active?: boolean
  selectionApi?: ReleaseSelectionApi
  backendReady?: boolean
  playback?: PlaybackStatus | null
  artwork?: ArtworkStatus | null
  loadArtwork(cacheKey: string): Promise<ArtworkDataResult>
  onTransport(action: 'toggle' | 'previous' | 'next'): void
  onOpenMedia(view?: 'queue' | 'playlists'): void
  onOpenLibrary?(): void
  video?: LocalVideoStatus | null
  reducedMotion?: boolean
}

function useCachedImage(key: string | null | undefined, loadImage: (key: string) => Promise<ArtworkDataResult>) {
  const [loaded, setLoaded] = useState<{ cacheKey: string, dataUrl: string } | null>(null)

  useEffect(() => {
    let current = true
    if (!key) return
    void loadImage(key).then((result) => {
      if (current && result.ok) setLoaded({ cacheKey: key, dataUrl: result.dataUrl })
    }).catch(() => {})
    return () => { current = false }
  }, [key, loadImage])
  return loaded && loaded.cacheKey === key ? loaded.dataUrl : null
}

function useNearViewport(enabled: boolean) {
  const ref = useRef<HTMLDivElement>(null)
  const [visible, setVisible] = useState(false)
  useEffect(() => {
    const target = ref.current
    if (!enabled || visible || !target) return
    if (typeof IntersectionObserver === 'undefined') return
    const observer = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) setVisible(true)
    }, { rootMargin: '180px' })
    observer.observe(target)
    return () => observer.disconnect()
  }, [enabled, visible])
  return { ref, visible: visible || (enabled && typeof IntersectionObserver === 'undefined') }
}

const marks = {
  article: <path d="M3 4h12v12H3zM6 8h6m-6 2.5h6m-6 2.5h4M15 7h2v8a1 1 0 0 1-1 1" />,
  show: <path d="M3 7V5h14v2a2.5 2.5 0 0 0 0 5v3H3v-3a2.5 2.5 0 0 0 0-5Zm9-2v2m0 2v2m0 2v2" />,
  music: <><circle cx="10" cy="10" r="7" /><circle cx="10" cy="10" r="2" /><path d="M5 10a5 5 0 0 1 5-5m5 5a5 5 0 0 1-5 5" /></>,
  artist: <><circle cx="10" cy="6.5" r="3" /><path d="M4 16a6 6 0 0 1 12 0" /></>,
  local: <path d="M3 7h14m-2-3H5m0 6h10v6H5z" />,
  source: <><path d="M7 13l6-6m-4 0h4v4" /><rect x="3.5" y="3.5" width="13" height="13" rx="3" /></>,
} as const

function cardMark(item: HomepageItem) {
  if (item.id.startsWith('show:')) return 'show'
  if (item.id.startsWith('local')) return 'local'
  if (item.id.startsWith('release:')) return 'music'
  if (item.id.startsWith('spotlight:')) return 'artist'
  if (item.id.startsWith('destination:')) return 'source'
  return 'article'
}

function openPublisher(item: HomepageItem, external: HomepagePanelProps['onOpenLink']) {
  if (!item.link) return
  const viewer = (window as Window & { MarianaPublisherViewer?: {
    open(url: string, title: string, summary: string | null, external: (url: string) => void): boolean
  } }).MarianaPublisherViewer
  if (!viewer?.open(item.link, item.title, item.summary, external)) external(item.link)
}

function EditorialCard({ item, kind, canFindMedia, loadImage, onOpenLink, onSelect, selectionPending = false, related = [] }: {
  item: HomepageItem
  kind: string
  canFindMedia: boolean
  loadImage: HomepagePanelProps['loadImage']
  onOpenLink: HomepagePanelProps['onOpenLink']
  onSelect?: (node: HTMLButtonElement) => void
  selectionPending?: boolean
  related?: HomepageItem[]
}) {
  const mark = cardMark(item)
  const [previewOpen, setPreviewOpen] = useState(false)
  const previewId = useId()
  const headline = useRef<HTMLButtonElement>(null)
  const { ref, visible } = useNearViewport(Boolean(item.logo_key || item.image_key))
  const photo = useCachedImage(visible ? item.image_key : null, loadImage)
  const logo = useCachedImage(visible ? item.logo_key : null, loadImage)
  const canExpand = Boolean(item.catalogue || related.length)
  const linkLabel = mark === 'show' ? 'Check date and tickets' : 'Open website'
  return <article className="editorial-card" data-card={kind} data-mark={mark} data-preview-open={previewOpen}
    onKeyDown={event => {
      if (event.key !== 'Escape' || !previewOpen) return
      event.stopPropagation()
      setPreviewOpen(false)
      headline.current?.focus()
    }}
    onDoubleClick={event => {
      if ((event.target as Element).closest('button,a,summary,input')) return
      openPublisher(item, onOpenLink)
    }}>
    <div ref={ref} className="editorial-card-media" aria-hidden="true">
      <span className="editorial-placeholder">
        {logo ? <img src={logo} alt="" decoding="async" />
          : <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.1">{marks[mark]}</svg>}
      </span>
      {photo && <img className="editorial-card-photo" src={photo} alt="" decoding="async" />}
    </div>
    <div className="editorial-card-copy">
      {onSelect && <button type="button" className="story-listen" disabled={selectionPending}
        onClick={event => onSelect(event.currentTarget)}>
        {item.catalogue?.kind === 'station' ? 'Inspect live station' : item.catalogue ? 'Browse episodes'
          : item.id.startsWith('local-summary:') ? 'Open ' + item.title.toLowerCase()
          : item.id.startsWith('local:') ? 'Play or queue' : 'Find playable versions'}
      </button>}
      {item.id === 'destination:grammys' && listening &&
        <button type="button" className="story-listen" onClick={() => listening.chart(2, onOpenLink)}>
          {listening.titles[2]}
        </button>}
      {canFindMedia && listening &&
        <button type="button" className="story-listen" aria-label={'Find media for ' + item.title}
          onClick={() => listening.article(item, window.mariana.backend.homepageMedia, onOpenLink)}>Find media</button>}
      <h3><button type="button" className="editorial-headline" ref={headline} aria-controls={previewId}
        aria-expanded={previewOpen} onClick={() => setPreviewOpen(open => !open)}>{item.title}</button></h3>
    </div>
    <div className="editorial-card-preview" id={previewId}>
      <div className="editorial-card-byline">
        <span className="editorial-mark" aria-hidden="true">
          {logo ? <img src={logo} alt="" decoding="async" />
            : <svg viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.35">{marks[mark]}</svg>}
        </span>
        <span>{item.source}</span>
        {item.published_at && <time dateTime={item.published_at}>{item.published_at.slice(0, 10)}</time>}
      </div>
      {item.summary && <p>{item.summary}</p>}
      {canExpand && <details className="editorial-expand" open={item.id === 'destination:pitchfork' || undefined}>
        <summary>{mark === 'source' ? 'Explore publisher' : mark === 'show' ? 'Show details' : 'Story details'}</summary>
        {item.catalogue && <p>{item.catalogue.kind} · {item.catalogue.language} · {item.catalogue.region}</p>}
        {related.length > 0 && <ul aria-label="From this publisher">
          {related.map(row => <li key={row.id}>
            <button type="button" onClick={() => openPublisher(row, onOpenLink)}>{row.title}</button>
          </li>)}
        </ul>}
      </details>}
      {item.link && <button type="button" onClick={() => openPublisher(item, onOpenLink)}>{linkLabel}</button>}
    </div>
  </article>
}

function EditorialTicker({ story, reducedMotion, onOpenLink }: {
  story: ReturnType<typeof tickerStory>
  reducedMotion: boolean
  onOpenLink: HomepagePanelProps['onOpenLink']
}) {
  const [paused, setPaused] = useState(false)
  const moving = !paused && !reducedMotion
  return <aside className="editorial-ticker" aria-label="Featured update" data-moving={moving}>
    <span className="ticker-label">{story.label}</span>
    <div className="ticker-viewport">
      <div className="ticker-track">
        <span>{story.text}</span>
        {moving && <span aria-hidden="true">{story.text}</span>}
      </div>
    </div>
    {story.link && <button type="button" onClick={() => story.link && onOpenLink(story.link)}>Open</button>}
    {!reducedMotion && <button type="button" onClick={() => setPaused(value => !value)}>
      {paused ? 'Resume' : 'Pause'}
    </button>}
  </aside>
}

function FlowPicture({ preview, cover, reducedMotion, missingCover }: {
  missingCover?: ReactNode
  preview: HomepageVideoPreview | null, cover: string | null, reducedMotion: boolean
}) {
  const [playing, setPlaying] = useState(false)
  const [failedHandle, setFailedHandle] = useState<string | null>(null)
  const failed = Boolean(preview && failedHandle === preview.handle)
  const visible = playing && !failed ? preview : null
  const start = (video: HTMLVideoElement, clip: HomepageVideoPreview) => {
    video.currentTime = clip.start
    void video.play().catch(() => setFailedHandle(clip.handle))
  }

  return <div className="flow-picture sleeve-art">
    <div className="sleeve-print" aria-hidden="true">
      <span className="vinyl-disc" /><span className="vinyl-jacket" />
    </div>
    {!cover && !visible && missingCover}
    {cover && !visible && <button type="button" className="art-opener" aria-label="Open artwork"
      onClick={() => window.dispatchEvent(new Event('mariana:open-art'))}>
      <img className="flow-cover" src={cover} alt="Current track artwork" />
    </button>}
    {visible && <video key={visible.handle} aria-label="Current local video preview" muted playsInline preload="metadata"
      src={`mariana-video://current/${visible.handle}.mp4`}
      onLoadedMetadata={(event) => start(event.currentTarget, visible)}
      onTimeUpdate={(event) => {
        const video = event.currentTarget
        if (!video.seeking && video.currentTime >= visible.end) {
          if (reducedMotion) setPlaying(false)
          else video.currentTime = visible.start
        }
      }}
      onEnded={(event) => reducedMotion ? setPlaying(false) : start(event.currentTarget, visible)}
      onError={() => setFailedHandle(visible.handle)} />}
    {preview && <div className="flow-picture-actions">
      {failed && <span role="status">Preview unavailable</span>}
      <button type="button" onClick={() => {
        setPlaying(!visible)
        setFailedHandle(null)
      }}>{visible ? 'Stop preview' : 'Preview video'}</button>
    </div>}
  </div>
}

function statusLabel(homepage: HomepageProjection | null): string {
  if (!homepage) return 'Waiting for Mariana'
  if (!homepage.online_enabled) return 'Local and cached · online discovery off'
  const labels: Record<HomepageProjection['state'], string> = {
    offline: 'Offline',
    loading: 'Refreshing in the background',
    ready: 'Up to date',
    stale: 'Showing cached discoveries',
    partial: 'Some sources are unavailable',
    error: 'Online discovery unavailable',
  }
  return labels[homepage.state]
}

export function HomepagePanel({
  homepage,
  error = null,
  refreshing = false,
  onClose,
  onRefresh,
  onOpenSettings,
  onEnableDiscovery,
  onOpenLink,
  loadImage,
  settings,
  active = true,
  selectionApi,
  backendReady = false,
  playback = null,
  video = null,
  artwork = null,
  loadArtwork,
  onTransport,
  onOpenMedia,
  onOpenLibrary,
  reducedMotion = false,
}: HomepagePanelProps) {
  useEffect(() => () => listening?.close(), [])
  const [selectedItem, setSelectedItem] = useState<HomepageItem | null>(null)
  const [query, setQuery] = useState('')
  const [layout, setLayout] = useState<EditorialLayout>(initialEditorialLayout)
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
  function changeLayout(value: EditorialLayout) {
    setLayout(value)
    try { localStorage.setItem('mariana.home.editorial-layout', value) } catch { /* Optional storage. */ }
  }
  let searchError: string | null = null
  let matches: (item: HomepageItem) => boolean = () => true
  try { matches = homepageSearch(query) } catch (error) { searchError = (error as Error).message }
  const preview = active && backendReady ? homepageVideoPreview(playback, video) : null
  const cover = useCachedImage(
    artwork?.available && artwork.media_id === playback?.media_id ? artwork.cache_key : null,
    loadArtwork,
  )
  const sections = homepage?.sections.map((section) => ({ ...section, items: section.items.filter((item) =>
    matches(item) && !(preview && section.key === 'local' && item.source === 'Mariana current')) }))
    .filter((section) => !query || section.items.length)
    .sort((a, b) => {
      const index = (key: string) => sectionOrder.includes(key) ? sectionOrder.indexOf(key) : sectionOrder.length
      return index(a.key) - index(b.key)
    })
  const picker = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (selectedItem) picker.current?.scrollIntoView({ block: 'center' })
  }, [selectedItem])
  const selectionOrigin = useRef<HTMLButtonElement | null>(null)
  const boundItem = homepage?.sections.filter((section) => (section.key === 'local' || section.key === 'releases' || section.key.startsWith('catalogue-'))).flatMap((section) => section.items)
    .find((item) => item.id === selectedItem?.id && item.link === selectedItem.link
      && item.title === selectedItem.title && item.published_at === selectedItem.published_at)
  const selectionVisible = Boolean(boundItem && backendReady && selectionApi
    && (homepage?.online_enabled || boundItem.id.startsWith('local:') || boundItem.id === 'local-summary:favorites'))

  useEffect(() => {
    const origin = selectionOrigin.current
    if (selectionVisible || !active || !origin?.isConnected || origin.disabled) return
    origin.focus()
    if (document.activeElement !== origin) origin.closest('.editorial-card')?.querySelector<HTMLButtonElement>('.editorial-headline')?.focus()
    selectionOrigin.current = null
  }, [selectionVisible, active])

  const allSections = homepage?.sections || []
  const lead = query ? [] : featuredStories(allSections)
  const ticker = tickerStory(allSections, playback?.title, statusLabel(homepage))
  const news = allSections.find(section => section.key === 'pitchfork-news')?.items || []
  const desks = allSections.find(section => section.key === 'publisher-editions')?.items || []
  const online = Boolean(homepage?.online_enabled && backendReady)
  const leadKeys = new Set(lead.map(item => item.link || item.id))
  const relatedFor = (item: HomepageItem) => item.id === 'destination:pitchfork'
    ? news.filter(row => publisherName(row.source) === 'Pitchfork' && row.link).slice(0, 3)
    : item.id === 'destination:sxsw' ? desks.filter(row => row.id === 'destination:sxsw-schedule') : []

  return (
    <section className="homepage-panel editorial-home" data-layout={layout} aria-label="Mariana Flow" inert={!active}>
      <div className="editorial-scroll">
        <div className="editorial-sheet">
          <header className="editorial-masthead">
            <div className="editorial-masthead-art" style={{ backgroundImage: `url("${coverPhoto}")` }} aria-hidden="true" />
            <div className="editorial-masthead-copy">
              <div className="edition-line">
                <span>Music &amp; culture</span>
                <time>{new Date().toLocaleDateString(undefined, { day: 'numeric', month: 'long', year: 'numeric' })}</time>
              </div>
              <h1 aria-label="Mariana Home">Mariana<span>.</span></h1>
              <div className="edition-footer">
                <p>{statusLabel(homepage)}</p>
                {listening && <nav aria-label="Listen on Apple Music" className="edition-sets">
                  {listening.titles.map((title, i) =>
                    <button key={title} type="button" onClick={() => listening.chart(i, onOpenLink)}>{title}</button>)}
                </nav>}
              </div>
            </div>
          </header>
          <nav className="editorial-nav" aria-label="Home navigation">
            {news.some(item => !leadKeys.has(item.link || item.id)) && <a href="#home-culture">News</a>}
            {allSections.some(s => s.key === 'releases' && s.items.some(row => !leadKeys.has(row.link || row.id))) &&
              <a href="#home-releases">Releases</a>}
            {allSections.some(section => section.key === 'following-news' && section.items.some(item => !leadKeys.has(item.link || item.id))) && <a href="#home-following-news">Following</a>}
            {allSections.some(section => section.key === 'on-tour') && <a href="#home-on-tour">On tour</a>}
            {desks.some(item => item.id !== 'destination:sxsw-schedule' && !leadKeys.has(item.link || item.id)) &&
              <a href="#home-publisher-editions">Publishers</a>}
            <button type="button" onClick={() => onOpenMedia('queue')} disabled={!backendReady}>Queue &amp; collections</button>
            <button type="button" onClick={onClose}>Commands</button>
          </nav>
          <div className="editorial-toolbar">
            <label>Search Home <input type="search" value={query} onChange={event => setQuery(event.target.value)} /></label>
            <label>Layout <select value={layout} onChange={event => changeLayout(event.target.value as EditorialLayout)}>
              <option value="editorial">Editorial</option><option value="posters">Posters</option><option value="quiet">Quiet</option>
            </select></label>
            <div className="homepage-actions">
              <button type="button" aria-expanded={Boolean(settings)} onClick={onOpenSettings}>Settings</button>
              {homepage && !homepage.online_enabled && <button type="button" onClick={onEnableDiscovery}>Enable online discovery</button>}
              <button type="button" onClick={onRefresh} disabled={!homepage?.online_enabled || refreshing || homepage.state === 'loading'}>
                {refreshing || homepage?.state === 'loading' ? 'Refreshing…' : 'Refresh'}
              </button>
            </div>
          </div>
          {settings}
          {homepage?.safe_message && homepage.online_enabled && <p role="status">{homepage.safe_message}</p>}
          {error && <p role="alert">{error}</p>}
          {searchError && <p role="alert">{searchError}</p>}
          {lead.length > 0 && <section className="editorial-lead" aria-label="Front page">
            {lead.map((item, index) => <EditorialCard key={item.id} item={item} canFindMedia={online && /^(follow:)?editorial:/.test(item.id)} kind={index === 0 ? 'lead' : 'brief'}
              loadImage={loadImage} onOpenLink={onOpenLink} related={relatedFor(item)}
              selectionPending={Boolean(boundItem)}
              onSelect={online && selectionApi && item.id.startsWith('release:')
                ? node => { selectionOrigin.current = node; setSelectedItem(item) } : undefined} />)}
          </section>}
          {playback?.media_id && !query && <section className="flow-hero editorial-player" aria-label="Now playing">
            <div className="flow-hero-copy">
              <p className="flow-eyebrow">Now playing</p>
              <h2>{playback?.title || 'Current track'}</h2>
              {playback?.artist && <p>{playback.artist}</p>}
              <div className="flow-transport" role="group" aria-label="Playback">
                <button type="button" disabled={!backendReady || !playback?.media_id} aria-label="Previous track" title="Previous track" onClick={() => onTransport('previous')}><PlayerIcon name="previous" /></button>
                <button type="button" className="flow-primary" disabled={!backendReady || !playback?.media_id}
                  aria-label={playback?.state === 'paused' ? 'Play' : 'Pause'} onClick={() => onTransport('toggle')}>
                  <PlayerIcon name={playback?.state === 'paused' ? 'play' : 'pause'} /></button>
                <button type="button" disabled={!backendReady || !playback?.media_id} aria-label="Next track" title="Next track" onClick={() => onTransport('next')}><PlayerIcon name="next" /></button>
              </div>
            </div>
            <FlowPicture key={preview?.handle || 'artwork'} preview={preview} cover={cover} reducedMotion={reducedMotion}
              missingCover={backendReady && playback?.media_id && artwork?.media_id === playback.media_id && !artwork.available
                ? <CurrentCover key={playback.media_id} mediaId={playback.media_id} artwork={artwork}
                    local={playback.source === 'local'} load={loadArtwork} blocked={Boolean(playback.policy?.blocked)} />
                : null} />
          </section>}
          {boundItem && selectionVisible && selectionApi && (
            <div ref={picker}>
              <ReleaseSelection key={boundItem.id} itemId={boundItem.id} api={selectionApi} station={boundItem.catalogue?.kind === 'station'} onClose={() => setSelectedItem(null)} />
            </div>
          )}
          {!homepage && <p role="status">Loading Home…</p>}
          {query && !sections?.length && !searchError && <p>No matching cards.</p>}
          {sections?.map(section => {
            const directory = section.key.endsWith('-links') || section.key.startsWith('catalogue-')
            let rows = section.items.filter(item => !leadKeys.has(item.link || item.id))
            if (!query && section.key === 'publisher-editions') rows = rows.filter(item => item.id !== 'destination:sxsw-schedule')
            if (!rows.length && section.items.length) return null
            if (!rows.length && !['following-news', 'on-tour', 'culture'].includes(section.key)) return null
            const open = expanded.has(section.key)
            const limit = open || query ? rows.length : directory ? 4 : section.key === 'local' ? 6 : 5
            return <section className="editorial-section" data-section={section.key} key={section.key} aria-labelledby={`home-${section.key}`}>
              <header><h2 id={`home-${section.key}`}>{section.title}</h2></header>
              {rows.length ? <div data-count={Math.min(rows.length, limit)} className={`editorial-cards${directory ? ' editorial-directory' : ''}`}>
                {rows.slice(0, limit).map((item, index) => {
                  const localSelection = item.id.startsWith('local:') || item.id === 'local-summary:favorites'
                  const canSelect = backendReady && selectionApi && (localSelection
                    || homepage?.online_enabled && (item.catalogue || section.key === 'releases' || item.id.startsWith('release:')))
                  const openCollection = item.id === 'local-summary:library' ? onOpenLibrary
                    : item.id === 'local-summary:queue' ? () => onOpenMedia('queue')
                      : item.id === 'local-summary:playlists' ? () => onOpenMedia('playlists') : undefined
                  const kind = directory || section.key === 'local' || section.key === 'on-tour' || layout === 'quiet'
                    ? 'compact' : index === 0 && section.key !== 'publisher-editions' ? 'hero' : 'story'
                  return <EditorialCard key={item.id} item={item} kind={kind} related={relatedFor(item)}
                    canFindMedia={online && (section.key === 'performance-links' || /^(follow:)?editorial:/.test(item.id))}
                    loadImage={loadImage} onOpenLink={onOpenLink} selectionPending={Boolean(boundItem)}
                    onSelect={openCollection || (canSelect ? node => { selectionOrigin.current = node; setSelectedItem(item) } : undefined)} />
                })}
              </div> : <p>{section.key === 'on-tour' ? 'No listed dates. Concert lookup requires a Ticketmaster Discovery key.'
                : section.key === 'following-news' ? 'No mentions in the current headlines.'
                : homepage?.online_enabled ? 'No further stories in this edition.' : 'Enable online discovery for headlines.'}</p>}
              {!query && rows.length > (directory ? 4 : section.key === 'local' ? 6 : 5) && <button type="button"
                className="editorial-more" aria-expanded={open} onClick={() => setExpanded(current => {
                  const next = new Set(current)
                  if (next.has(section.key)) next.delete(section.key)
                  else next.add(section.key)
                  return next
                })}>{open ? 'Show fewer' : `Show all ${rows.length}`}</button>}
            </section>
          })}
        </div>
      </div>
      <EditorialTicker story={ticker} reducedMotion={reducedMotion} onOpenLink={onOpenLink} />
    </section>
  )
}
