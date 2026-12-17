import { useEffect, useRef } from 'react'
import type { PlaybackStatus, ArtworkStatus } from './shared'
import { useChapters } from './chapterChoices'
import { effectiveSeekTarget } from './playbackSeek'
import '../web/player/art-stage.js'

type Action = 'toggle' | 'previous' | 'next'
type Stage = { update(value: object): void; open(): void; destroy(): void }
type Viewer = { create(options: {
  load(key: string): Promise<string | undefined>
  fetchCover(mediaId: string): Promise<{ ok: boolean; error?: string }>
  transport(action: Action): void
  seek(position: number, width: number): void
}): Stage }

export function useArtworkStage(status: PlaybackStatus | null, art: ArtworkStatus | null,
  transport: (action: Action) => void, seek: (seconds: number) => void, ready: boolean, canSeek: boolean, defaultSnap: boolean) {
  const { snap } = useChapters(status, defaultSnap)
  const jump = (position: number, width: number) => {
    const target = status ? effectiveSeekTarget(status, position, width, snap) : null
    if (target !== null) seek(target)
  }
  const callbacks = useRef({ transport, jump })
  const stage = useRef<Stage | null>(null)
  const pending = useRef<string | null>(null)
  useEffect(() => { callbacks.current = { transport, jump } })
  useEffect(() => {
    const api = window.mariana.backend
    const { MarianaArt } = window as unknown as { MarianaArt: Viewer }
    const view = MarianaArt.create({
      transport: action => callbacks.current.transport(action),
      seek: (seconds, width) => callbacks.current.jump(seconds, width),
      load: async key => {
        const result = await api.artworkData(key)
        return result.ok ? result.dataUrl : undefined
      },
      fetchCover: id => api.artworkShow(id, true),
    })
    stage.current = view
    const show = () => view.open()
    window.addEventListener('mariana:open-art', show)
    return () => {
      window.removeEventListener('mariana:open-art', show)
      view.destroy()
      stage.current = null
    }
  }, [])
  useEffect(() => {
    if (art?.show_requested && art.media_id) pending.current = art.media_id
    else if (!art) pending.current = null
  }, [art])
  useEffect(() => {
    const current = art && art.media_id === status?.media_id ? art : null
    stage.current?.update({ ...status, locked: !ready, seekable: canSeek,
      key: current?.available ? current.cache_key : null, loading: current?.state === 'loading',
      reason: current?.unavailable_reason || 'No cover available. Try fetching provider artwork for this recording.',
    })
    if (pending.current && status?.media_id === pending.current) {
      pending.current = null
      stage.current?.open()
    }
  }, [art, status, ready, canSeek])
}
