import { act, cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { ReleaseSelection, type ReleaseSelectionApi } from './ReleaseSelection'
import { projectDiscoverySelection, projectHomepage } from './discoveryProjection'
import { homepageSearch } from './homepageSearch'
import type { BackendEvent, HomepageItem, HomepageProjection } from './shared'

afterEach(cleanup)

const item: HomepageItem = {
  id: 'catalogue:kulturfragen', title: 'Kulturfragen', source: 'Deutschlandfunk',
  summary: 'Cultural conversations', published_at: null,
  link: 'https://www.deutschlandfunk.de/kulturfragen-100.html', image_key: null, image_mime: null,
  catalogue: { kind: 'programme', language: 'de', region: 'DE', category: 'World & Languages',
    health: 'feed-enclosures-verified', validated_at: '2026-09-11' },
}
const projection: HomepageProjection = {
  schema_version: 2, show_on_startup: true, online_enabled: false, state: 'offline',
  refreshed_at: null, safe_message: null,
  sections: [{ key: 'catalogue-3', title: 'World & Languages', items: [item] }],
}

it('validates catalogue metadata and rejects arbitrary links, fields and private projections', () => {
  expect(projectHomepage(projection)).toEqual(projection)
  for (const changes of [
    { link: 'https://www.deutschlandfunk.de/unverified-path' },
    { catalogue: { ...item.catalogue, endpoint: 'http://localhost/private' } },
    { catalogue: { ...item.catalogue, health: 'https://private.example/?token=secret' } },
  ]) expect(projectHomepage({ ...projection, sections: [{ ...projection.sections[0], items: [{ ...item, ...changes }] }] })).toBeNull()
})

it('searches indexed fields, never inventing programme release dates', () => {
  expect(homepageSearch('language:de provider:Deutschlandfunk')(item)).toBe(true)
  expect(homepageSearch('category:"World & Languages"')(item)).toBe(true)
  expect(homepageSearch('language:en')(item)).toBe(false)
  expect(homepageSearch('after:2020-01-01')(item)).toBe(false)
  expect(homepageSearch('before:2027-01-01')({ ...item, published_at: '2026-09-11' })).toBe(true)
  expect(() => homepageSearch('secret:foo')).toThrow()
  expect(() => homepageSearch('title:"unfinished')).toThrow()
})

it('pages published episodes through typed requests and rejects stale page events', async () => {
  let listener: ((event: BackendEvent) => void) | null = null
  const begin = vi.fn(async () => ({ ok: true }))
  const choose = vi.fn(async () => ({ ok: true }))
  const cancel = vi.fn(async () => ({ ok: true }))
  const api: ReleaseSelectionApi = {
    discoveryBegin: begin, discoveryChoose: choose, discoveryCancel: cancel,
    onEvent: (callback) => { listener = callback; return () => { listener = null } },
  }
  render(<ReleaseSelection itemId={item.id} api={api} onClose={() => {}} />)
  const emit = (request: string, title: string, page: number) => act(() => listener?.({
    event: 'discovery', timestamp: 1, payload: {
      schema_version: 1, request_id: request, revision: page + 1, item_id: item.id,
      state: 'choices', title: 'Published media', artist: null, message: 'Publisher order', tracks: [],
      page, has_more: page === 0,
      candidates: [{ id: 'b'.repeat(32), title, artist: 'Publisher', duration: 45,
        source: 'podcast', match: 'published-media', playable: true, explicit: true, published_at: '2026-09-11' }],
    },
  }))
  const first = (begin.mock.calls as unknown as string[][])[0][1]
  emit(first, 'First page episode', 0)
  expect(screen.getByText(/2026-09-11 · Explicit/)).toBeVisible()
  expect(choose).not.toHaveBeenCalled()
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Next page' })) })
  const second = (begin.mock.calls as unknown as string[][])[1][1]
  expect(second).not.toEqual(first)
  expect(begin).toHaveBeenLastCalledWith(item.id, second, 1)
  emit(first, 'Stale episode', 0)
  expect(screen.queryByText('Stale episode')).not.toBeInTheDocument()
  emit(second, 'Second page episode', 1)
  await act(async () => { fireEvent.click(screen.getByRole('button', { name: 'Queue' })) })
  expect(choose).toHaveBeenCalledExactlyOnceWith(second, 2, 'b'.repeat(32), 'queue')
  expect(cancel).toHaveBeenCalledWith(first)
})

it('rejects malicious paging and never treats an arbitrary URL as a catalogue selection', () => {
  expect(projectDiscoverySelection({ schema_version: 1, request_id: 'a'.repeat(32), revision: 1,
    item_id: 'https://private.example', page: 999, state: 'choices', title: 'Unsafe', artist: null,
    tracks: [], candidates: [], message: null })).toBeNull()
})
