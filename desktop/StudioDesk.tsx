import { useEffect, useRef, useState } from 'react'
import { createPortal } from 'react-dom'
import '../web/player/studio-desk.js'
import '../web/player/studio-desk.css'

type Mount = (host: HTMLElement, read: (page: string) => Promise<unknown>,
  send: (command: string) => void, paired: boolean) => () => void

export function StudioDesk({ready, send}: {ready: boolean; send: (command: string) => void}) {
  const [open, setOpen] = useState(false)
  const host = useRef<HTMLDivElement>(null)
  const modal = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    if (!open || !ready || !host.current || !modal.current) return
    const dialog = modal.current
    const mount = (globalThis as unknown as { MarianaStudioDesk: Mount }).MarianaStudioDesk
    const cleanup = mount(host.current, async page => {
      const response = await window.mariana.backend.studio?.(page)
      if (!response?.ok || !response.studio) throw Error('Studio unavailable')
      return response.studio
    }, send, false)
    dialog.showModal()
    return () => { cleanup(); dialog.close() }
  }, [open, ready, send])
  return <>
    <button type="button" disabled={!ready} onClick={()=>setOpen(true)}>Studio</button>
    {open && ready && createPortal(<dialog className="msd-dialog" ref={modal} aria-label="Studio"
      onCancel={()=>setOpen(false)}>
      <button type="button" onClick={()=>setOpen(false)}>Close</button>
      <div ref={host} />
    </dialog>, document.body)}
  </>
}
