import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { HomepagePanel } from './HomepagePanel'
import { projectLocalVideo } from './localVideo'
import type { ArtworkDataResult, HomepageProjection, PlaybackStatus } from './shared'

const projection = (overrides: Partial<HomepageProjection> = {}): HomepageProjection => ({
  schema_version: 2,
  show_on_startup: true,
  online_enabled: false,
  state: 'offline',
  refreshed_at: null,
  safe_message: null,
  sections: [{
    key: 'local',
    title: 'Your music',
    items: [{
      id: 'local-summary:library',
      title: '12 indexed tracks',
      summary: 'Ready without a network connection.',
      source: 'Mariana library',
      published_at: null,
      link: null,
      image_key: null,
      image_mime: null,
    }],
  }],
  ...overrides,
})

function controls() {
  const unavailable: (cacheKey: string) => Promise<ArtworkDataResult> = async () => ({ ok: false, error: 'Unavailable' })
  return {
    onClose: vi.fn(), onRefresh: vi.fn(), onOpenSettings: vi.fn(), onEnableDiscovery: vi.fn(),
    onOpenLink: vi.fn(), onOpenMedia: vi.fn(), onTransport: vi.fn(),
    loadImage: vi.fn(unavailable), loadArtwork: vi.fn(unavailable),
  }
}

const playback: PlaybackStatus = {
  schema_version: 8, state: 'playing', display_state: 'Playing', source: 'local', media_id: 'local-one',
  title: 'Current movie', artist: null, position_seconds: 50, duration_seconds: 100, percent: 50,
  buffered_seconds: 0, finite: true, live: false, seekable: true, library_index: null, queue_position: null,
  queue_count: 0, favorite: { available: true, is_favorite: false, toggle_enabled: true, unavailable_reason: null },
  chapter: null, replaygain_db: 0, live_leveling: false, safe_error: null,
  policy: { blocked: false, playable: true, unavailable_reason: null },
  region: { active: false, start_seconds: null, end_seconds: null },
}

const hasNativeScroll = typeof Element.prototype.scrollIntoView === 'function'
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
  if (!hasNativeScroll) Reflect.deleteProperty(Element.prototype, 'scrollIntoView')
})

describe('HomepagePanel', () => {
  it('keeps Flow open on pointer presses and returns to Commands explicitly', () => {
    const props = controls()
    render(<>
      <button type="button">Outside</button>
      <HomepagePanel {...props} homepage={projection()} />
    </>)
    const flow = screen.getByRole('region', { name: 'Mariana Flow' })
    fireEvent.pointerDown(flow, { pointerType: 'mouse', button: 0, isPrimary: true })
    fireEvent.pointerDown(screen.getByRole('button', { name: 'Outside' }), {
      pointerType: 'mouse', button: 0, isPrimary: true,
    })
    expect(props.onClose).not.toHaveBeenCalled()
    const navigation = within(flow).getByRole('navigation', { name: 'Home navigation' })
    fireEvent.click(within(navigation).getByRole('button', { name: 'Commands' }))
    expect(props.onClose).toHaveBeenCalledOnce()
  })

  it('labels official chart destinations and opens their site only after an explicit click', () => {
    const props = controls()
    const viewer = vi.fn(() => false)
    vi.stubGlobal('MarianaPublisherViewer', { open: viewer })
    const link = 'https://www.billboard.com/charts/'
    render(<HomepagePanel {...props} homepage={projection({
      sections: [{
        key: 'chart-links', title: 'Charts · official links', items: [{
          id: 'destination:billboard', title: 'Billboard charts', source: 'Billboard',
          summary: 'Rankings and chart dates are not imported into Mariana.',
          published_at: null, link, image_key: null, image_mime: null,
        }],
      }],
    })} />)
    const charts = within(screen.getByRole('region', { name: 'Charts · official links' }))
    const headline = charts.getByRole('button', { name: 'Billboard charts' })
    expect(headline).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(headline)
    expect(headline).toHaveAttribute('aria-expanded', 'true')
    expect(charts.getByText(/Rankings and chart dates are not imported/)).toBeInTheDocument()
    expect(props.onOpenLink).not.toHaveBeenCalled()
    expect(viewer).not.toHaveBeenCalled()
    expect(props.loadImage).not.toHaveBeenCalled()
    fireEvent.click(charts.getByRole('button', { name: 'Open website' }))
    expect(viewer).toHaveBeenCalledOnce()
    expect(props.onOpenLink).toHaveBeenCalledExactlyOnceWith(link)
    expect(charts.queryByRole('button', { name: /^play/i })).not.toBeInTheDocument()
  })

  it('allows keyboard focus to leave the active region and restores headline focus on Escape', () => {
    const props = controls()
    const view = render(<>
      <button type="button">Outside</button>
      <HomepagePanel {...props} homepage={projection()} />
    </>)
    const flow = screen.getByRole('region', { name: 'Mariana Flow' })
    expect(flow).not.toHaveAttribute('aria-modal')
    expect(flow).not.toHaveAttribute('inert')
    const headline = screen.getByRole('button', { name: '12 indexed tracks' })
    fireEvent.click(headline)
    fireEvent.keyDown(headline, { key: 'Escape' })
    expect(headline).toHaveAttribute('aria-expanded', 'false')
    expect(headline).toHaveFocus()
    const search = screen.getByRole('searchbox', { name: 'Search Home' })
    search.focus()
    const next = new KeyboardEvent('keydown', { key: 'Tab', bubbles: true, cancelable: true })
    fireEvent(search, next)
    expect(next.defaultPrevented).toBe(false)
    const outside = screen.getByRole('button', { name: 'Outside' })
    outside.focus()
    expect(outside).toHaveFocus()
    view.rerender(<HomepagePanel {...props} active={false} homepage={projection()} />)
    expect(view.container.querySelector('[aria-label="Mariana Flow"]')).toHaveAttribute('inert')
  })

  it('keeps local cards searchable offline and requires an explicit discovery opt-in', () => {
    const props = controls()
    render(<HomepagePanel {...props} homepage={projection()} />)
    expect(screen.getByRole('heading', { name: 'Your music' })).toBeInTheDocument()
    expect(screen.getByText('12 indexed tracks')).toBeInTheDocument()
    expect(screen.getByText(/online discovery off/i, { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refresh' })).toBeDisabled()
    expect(screen.queryByRole('button', { name: 'Open website' })).not.toBeInTheDocument()
    fireEvent.change(screen.getByRole('searchbox', { name: 'Search Home' }), { target: { value: 'missing' } })
    expect(screen.getByText('No matching cards.')).toBeInTheDocument()
    expect(props.onRefresh).not.toHaveBeenCalled()
    expect(props.onEnableDiscovery).not.toHaveBeenCalled()
    fireEvent.click(screen.getByRole('button', { name: 'Enable online discovery' }))
    expect(props.onEnableDiscovery).toHaveBeenCalledOnce()
    fireEvent.click(screen.getByRole('button', { name: 'Settings' }))
    expect(props.onOpenSettings).toHaveBeenCalledOnce()
  })

  it('renders attributed excerpts and delegates the source to the embedded publisher viewer', () => {
    const props = controls()
    const viewer = vi.fn(() => true)
    vi.stubGlobal('MarianaPublisherViewer', { open: viewer })
    const link = 'https://daily.bandcamp.com/features/story'
    const title = 'Independent scene report'
    const summary = 'A short feed-supplied excerpt.'
    render(<HomepagePanel {...props} homepage={projection({
      online_enabled: true,
      state: 'ready',
      sections: [{
        key: 'culture', title: 'Music, art, and culture', items: [{
          id: 'editorial:story', title, summary, source: 'Bandcamp Daily', published_at: '2026-09-07', link,
          image_key: null, image_mime: null,
        }],
      }],
    })} />)
    const front = within(screen.getByRole('region', { name: 'Front page' }))
    fireEvent.click(front.getByRole('button', { name: title }))
    expect(front.getByText('Bandcamp Daily')).toBeInTheDocument()
    expect(front.getByText(summary)).toBeInTheDocument()
    expect(viewer).not.toHaveBeenCalled()
    fireEvent.click(front.getByRole('button', { name: 'Open website' }))
    expect(viewer).toHaveBeenCalledExactlyOnceWith(link, title, summary, props.onOpenLink)
    expect(props.onOpenLink).not.toHaveBeenCalled()
  })

  it('loads only projected cache artwork and replaces stale images with a placeholder on failure', async () => {
    const props = controls()
    vi.stubGlobal('IntersectionObserver', undefined)
    const key = 'a'.repeat(64) + '.png'
    props.loadImage.mockResolvedValueOnce({ ok: true, dataUrl: 'data:image/png;base64,YQ==' })
    const story = (image_key: string) => projection({
      sections: [{
        key: 'culture', title: 'Music, art, and culture', items: [{
          id: 'editorial:visual-story', title: 'A visual story', summary: 'A safe excerpt.',
          source: 'Bandcamp Daily', published_at: null, link: null, image_key, image_mime: 'image/png',
        }],
      }],
    })
    const view = render(<HomepagePanel {...props} homepage={story(key)} />)
    const card = screen.getByRole('article')
    await waitFor(() => expect(card.querySelector('.editorial-card-photo')).toHaveAttribute(
      'src', 'data:image/png;base64,YQ==',
    ))
    expect(props.loadImage).toHaveBeenCalledExactlyOnceWith(key)
    const replacement = 'b'.repeat(64) + '.png'
    view.rerender(<HomepagePanel {...props} homepage={story(replacement)} />)
    await waitFor(() => expect(props.loadImage).toHaveBeenLastCalledWith(replacement))
    expect(card.querySelector('.editorial-card-photo')).toBeNull()
    expect(card.querySelector('.editorial-placeholder svg')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'A visual story' })).toBeInTheDocument()
  })

  it('loops four seconds on request and stops after one pass with reduced motion', () => {
    const handle = 'ab'.repeat(16)
    const input = {
      ...controls(), homepage: projection(), backendReady: true, playback,
      video: projectLocalVideo({ revision: 1, state: 'ready', media_id: 'local-one', handle,
        position_seconds: 50, window_start_seconds: 30, window_end_seconds: 52, playing: true }),
    }
    const view = render(<HomepagePanel {...input} />)
    expect(view.container.querySelector('video')).toBeNull()
    const transport = within(screen.getByRole('group', { name: 'Playback' }))
    fireEvent.click(transport.getByRole('button', { name: 'Pause' }))
    expect(input.onTransport).toHaveBeenCalledExactlyOnceWith('toggle')
    fireEvent.click(screen.getByRole('button', { name: 'Preview video' }))
    const element = screen.getByLabelText<HTMLVideoElement>('Current local video preview')
    expect(element.src).toBe('mariana-video://current/' + handle + '.mp4')
    expect(element.muted).toBe(true)
    const play = vi.fn(async () => {})
    element.play = play
    fireEvent.loadedMetadata(element)
    expect(element.currentTime).toBe(18)
    expect(play).toHaveBeenCalledOnce()
    element.currentTime = 22
    fireEvent.timeUpdate(element)
    expect(element.currentTime).toBe(18)
    fireEvent.click(screen.getByRole('button', { name: 'Stop preview' }))
    expect(view.container.querySelector('video')).toBeNull()
    view.rerender(<HomepagePanel {...input} reducedMotion />)
    fireEvent.click(screen.getByRole('button', { name: 'Preview video' }))
    const single = screen.getByLabelText<HTMLVideoElement>('Current local video preview')
    single.play = play
    fireEvent.loadedMetadata(single)
    single.currentTime = 22
    fireEvent.timeUpdate(single)
    expect(view.container.querySelector('video')).toBeNull()
    view.rerender(<HomepagePanel {...input} playback={{ ...playback, media_id: 'other' }} />)
    expect(screen.queryByRole('button', { name: 'Preview video' })).toBeNull()
  })

  it('keeps loading, stale, failure, and empty states understandable', () => {
    const props = controls()
    const panel = (state: HomepageProjection['state']) => (
      <HomepagePanel {...props} homepage={projection({ online_enabled: true, state, sections: [] })} />
    )
    const { rerender } = render(panel('loading'))
    expect(screen.getByText('Refreshing in the background', { selector: 'p' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Refreshing…' })).toBeDisabled()
    rerender(panel('stale'))
    expect(screen.getByText('Showing cached discoveries', { selector: 'p' })).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    expect(props.onRefresh).toHaveBeenCalledOnce()
    rerender(panel('error'))
    expect(screen.getByText('Online discovery unavailable', { selector: 'p' })).toBeInTheDocument()
  })

  it('focuses explicit release inspection, restores focus on close, and cancels changed cards', async () => {
    if (!hasNativeScroll) Element.prototype.scrollIntoView = vi.fn()
    const selectionApi = {
      discoveryBegin: vi.fn(async () => ({ ok: true } as const)),
      discoveryChoose: vi.fn(async () => ({ ok: true } as const)),
      discoveryCancel: vi.fn(async () => ({ ok: true } as const)),
      onEvent: vi.fn(() => () => {}),
    }
    const release = projection({ online_enabled: true, state: 'ready', sections: [{
      key: 'releases', title: 'New releases', items: [{
        id: 'release:one', title: 'Edition', summary: null, source: 'ListenBrainz',
        published_at: '2026-09-08', link: 'https://musicbrainz.org/release/12345678-1234-4234-8234-123456789012',
        image_key: null, image_mime: null,
      }],
    }] })
    const props = { ...controls(), selectionApi, backendReady: true }
    const view = render(<HomepagePanel homepage={release} {...props} />)
    const open = screen.getByRole('button', { name: 'Find playable versions' })
    await act(async () => fireEvent.click(open))
    expect(screen.getByRole('region', { name: 'Release playback choices' })).toHaveFocus()
    await act(async () => fireEvent.click(screen.getByRole('button', { name: 'Close selection' })))
    expect(open).toHaveFocus()
    expect(selectionApi.discoveryCancel).toHaveBeenCalledOnce()
    await act(async () => fireEvent.click(open))
    const refreshed = { ...release, sections: [{ ...release.sections[0], items: [
      { ...release.sections[0].items[0], title: 'Changed edition' },
    ] }] }
    view.rerender(<HomepagePanel homepage={refreshed} {...props} />)
    expect(screen.queryByRole('region', { name: 'Release playback choices' })).not.toBeInTheDocument()
    expect(selectionApi.discoveryCancel).toHaveBeenCalledTimes(2)
    expect(selectionApi.discoveryChoose).not.toHaveBeenCalled()
  })
})
