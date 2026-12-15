import {useEffect, useRef, useState} from 'react'
import {PlayerIcon, type PlayerGlyph} from './PlayerIcon'
import type {FindIntent, FindRow, PlaybackStatus} from './shared'

export const isInlineFind = (line:string) => /^\s*(?:[./]?(?:r|l)?f(?:ind)?|\.(?:r|l)?f(?:ind)?\d+)\s/i.test(line)
export const isNumberCommand = (line:string) => /^\s*\.\d+\s*$/.test(line)

type FindProps = {line:string; playback:PlaybackStatus | null}
export function InlineFind(props:FindProps) {
  const [revision, setRevision] = useState(0)
  return <FindResults key={revision} {...props} refresh={() => setRevision(value => value + 1)} />
}
function FindResults({line, playback, refresh}:FindProps & {refresh:() => void}) {
  const [rows,setRows] = useState<FindRow[]>([])
  const [total,setTotal] = useState(0)
  const [loading,setLoading] = useState(true)
  const [notice,setNotice] = useState('')
  const [pending,setPending] = useState('')
  const alive = useRef(false)
  const request = useRef(false)
  const action = useRef(false)
  const next = useRef(0)
  const limit = useRef(Infinity)
  const backend = window.mariana.backend

  async function load() {
    if (request.current || next.current >= limit.current) return
    request.current = true
    setLoading(true)
    const offset = next.current
    try {
      const result = await backend.findPage(line,offset)
      if (!alive.current) return
      if (!result.ok || !result.rows || result.total === undefined) throw Error(result.error || 'Search unavailable.')
      const added = result.rows
      limit.current = result.total
      next.current = added.length ? offset + added.length : result.total
      setRows(previous => {
        const seen = new Set(previous.map(row => row.key))
        return [...previous,...added.filter(row => !seen.has(row.key))]
      })
      setTotal(result.total)
      setNotice('')
    } catch (error) {
      if (alive.current) setNotice(error instanceof Error ? error.message : 'Search unavailable.')
    } finally {
      request.current = false
      if (alive.current) setLoading(false)
    }
  }
  useEffect(() => {
    alive.current = true
    if (!/\s\S/.test(line.trimStart())) {
      setNotice('Type a title, artist or album')
      setLoading(false)
      return () => {alive.current = false}
    }
    const timer = window.setTimeout(() => void load(),100)
    return () => {alive.current = false; window.clearTimeout(timer)}
    // Each distinct command mounts a fresh component.
  }, [line])

  async function choose(row:FindRow, intent:FindIntent | 'pause' | 'resume') {
    if (action.current) return
    action.current = true
    setPending(row.key)
    setNotice('')
    try {
      const result = (intent === 'pause' || intent === 'resume') && row.mediaId
        ? await backend[intent === 'resume' ? 'play' : 'pause'](row.mediaId)
        : await backend.findAction(line,row.number,row.key,intent as FindIntent)
      if (!result.ok) throw Error(result.error || 'Recording action failed.')
      if (alive.current && ['unlike','unblock'].includes(intent) && /--in\s+(?:favou?rites|favs|blocked|blacklist)\b/i.test(line)) {
        document.querySelector<HTMLInputElement>('.command-autocomplete input')?.focus()
        refresh()
        return
      }
      if (alive.current) setRows(previous => previous.map(item =>
        item.mediaId !== row.mediaId ? item : {...item,
          liked:intent === 'like' || (intent !== 'unlike' && item.liked),
          blocked:intent === 'block' || (intent !== 'unblock' && item.blocked)}))
    } catch (error) {
      if (alive.current) setNotice(error instanceof Error ? error.message : 'Recording action failed.')
    } finally {
      action.current = false
      if (alive.current) setPending('')
    }
  }
  return <div className="command-suggestion-popover live-find" id="command-find-results" role="dialog" tabIndex={-1} aria-label="Recording search">
    <p role="status" className="command-suggestion-count">
      {notice || (loading && !rows.length ? 'Searching…' : total ? total + (total === 1 ? ' recording' : ' recordings') : 'No matching recordings')}
    </p>
    <ul tabIndex={-1} aria-label="Matching recordings" onScroll={event => {
      const list = event.currentTarget
      if (list.scrollHeight - list.scrollTop - list.clientHeight < 90) void load()
    }}>
      {rows.map(row => {
        const current = !!row.mediaId && playback?.media_id === row.mediaId
        const playing = current && (playback?.state === 'playing' || playback?.state === 'crossfading')
        const resume = current && playback?.state === 'paused'
        const button = (glyph:PlayerGlyph,label:string,intent:FindIntent|'pause'|'resume',disabled:boolean,pressed?:boolean) =>
          <button type="button" className="find-action" title={label} aria-label={label + ' · ' + row.title}
            disabled={!row.mediaId || disabled} aria-disabled={!!pending || !row.mediaId || disabled} aria-pressed={pressed}
            onClick={() => void choose(row,intent)}>
            <PlayerIcon name={glyph} filled={glyph === 'heart' && pressed} />
          </button>
        return <li key={row.key}>
          <div className="find-track"><strong dir="auto">{row.title}</strong>
            <small dir="auto">#{row.number} · {row.detail}</small></div>
          <div className="find-actions">
            {button(playing ? 'pause':'play',playing ? 'Pause':resume ? 'Resume':'Play',playing ? 'pause':resume ? 'resume':'play',row.blocked && !playing)}
            {button('heart',row.liked ? 'Unlike':'Like',row.liked ? 'unlike':'like',!row.canLike,row.liked)}
            {button('block',row.blocked ? 'Unblock':'Block playback',row.blocked ? 'unblock':'block',false,row.blocked)}
          </div>
        </li>
      })}
    </ul>
    {(next.current < total || (notice && !rows.length && /\s\S/.test(line.trimStart()))) && <button className="find-more" disabled={loading}
      onClick={() => void load()}>{loading ? 'Loading…' : notice && !rows.length ? 'Retry search' : 'Show more'}</button>}
  </div>
}
