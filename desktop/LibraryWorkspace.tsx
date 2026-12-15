import { useEffect, useRef, useState } from 'react'
import '../web/player/library-view.js'
import '../web/player/library-view.css'
import type { LibraryPage, LibraryRow } from './shared'

type LibraryController = { search(query?: string, immediate?: boolean): void; destroy(): void }
type LibraryAction = { label: string; run(button: HTMLButtonElement): void }

export const libraryView = (globalThis as unknown as { MarianaLibraryView: {
  findQuery(line: string): string | null
  commandShortcut(event: KeyboardEvent): boolean
  mount(options: {
    input: HTMLInputElement
    list: HTMLUListElement
    status: HTMLParagraphElement
    more: HTMLButtonElement
    load(query: string, offset: number): Promise<LibraryPage>
    actions(row: LibraryRow): LibraryAction[]
  }): LibraryController
} }).MarianaLibraryView

export function LibraryWorkspace({ ready, search }: {
  ready: boolean
  search: { query: string; revision: number; focus: boolean }
}) {
  const connected = typeof window.mariana.backend.libraryPage === 'function'
    && typeof window.mariana.backend.librarySelect === 'function'
  const historyHost = useRef<HTMLDivElement>(null)
  useEffect(() => {
    if (!ready || !historyHost.current) return
    const api = window.mariana.backend
    const ui = (globalThis as unknown as { MarianaListeningHistory: {
      mount(host: HTMLElement, load: typeof api.listeningHistory, play: (key:string) => Promise<void>,
        archive:boolean): {destroy():void}
    } }).MarianaListeningHistory
    const view = ui.mount(historyHost.current, api.listeningHistory, async key => {
      const result = await api.playHistory(key)
      if (!result.ok) throw Error(result.error || 'Could not play this recording.')
    }, true)
    return () => view.destroy()
  }, [ready])
  const input = useRef<HTMLInputElement>(null)
  const list = useRef<HTMLUListElement>(null)
  const status = useRef<HTMLParagraphElement>(null)
  const more = useRef<HTMLButtonElement>(null)
  const controller = useRef<LibraryController | null>(null)
  const [actionStatus, setActionStatus] = useState('')

  useEffect(() => {
    if (!connected || !ready || !input.current || !list.current || !status.current || !more.current) return
    let active = true
    const view = libraryView.mount({
      input: input.current, list: list.current, status: status.current, more: more.current,
      async load(query, offset) {
        const result = await window.mariana.backend.libraryPage(query, offset)
        if (!result.ok || !result.library) throw Error(result.error || 'The library is unavailable.')
        return result.library
      },
      actions: row => (['play', 'queue'] as const).map(intent => ({
        label: intent === 'play' ? 'Play' : 'Queue',
        run: async button => {
          button.disabled = true
          try {
            const result = await window.mariana.backend.librarySelect(row.number, row.key, intent)
            if (active) setActionStatus(result.ok
              ? (intent === 'play' ? 'Playing ' : 'Queued ') + row.title
              : result.error || 'Could not open this recording.')
          } catch {
            if (active) setActionStatus('Could not open this recording.')
          } finally {
            button.disabled = false
          }
        },
      })),
    })
    controller.current = view
    return () => {
      active = false
      view.destroy()
      controller.current = null
    }
  }, [ready, connected])

  useEffect(() => {
    if (!ready) return
    controller.current?.search(search.query, search.focus)
    if (search.focus) input.current?.focus()
  }, [ready, search])

  return <section className="desktop-library library-view" aria-labelledby="desktop-library-title">
    <h2 id="desktop-library-title">Local library</h2>
    <div ref={historyHost} />
    <form className="library-search" onSubmit={event => {
      event.preventDefault()
      controller.current?.search(input.current?.value, true)
    }}>
      <label className="library-query">Search title, artist, or album
        <input ref={input} type="search" maxLength={160} defaultValue={search.query} disabled={!ready || !connected} />
      </label>
      <button type="submit" disabled={!ready || !connected}>Search</button>
    </form>
    <p ref={status} role="status">{!connected
      ? 'The desktop bridge is out of date. Quit Mariana from the tray and restart the updated app.'
      : !ready ? 'Waiting for the local library…' : ''}</p>
    <ul ref={list} className="library-results" aria-label="Matching recordings" tabIndex={0} />
    <button ref={more} type="button" hidden>Show more</button>
    {actionStatus && <p role="status">{actionStatus}</p>}
  </section>
}
