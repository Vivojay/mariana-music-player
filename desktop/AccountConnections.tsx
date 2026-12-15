import { useEffect, useState } from 'react'
import type { AccountReply, AccountRow } from './connectionProjection'

export function AccountConnections({ close }: {close: () => void}) {
  const [rows,setRows] = useState<AccountRow[]>([])
  const [id,setId] = useState('spotify')
  const [clientId,setClientId] = useState('')
  const [handle,setHandle] = useState('')
  const [info,setInfo] = useState('')
  const [listener, setListener] = useState('')
  const [profileInfo, setProfileInfo] = useState('')
  const [busy,setBusy] = useState(false)
  const row = rows.find(item=>item.id === id)
  function accept(result?: AccountReply) {
    if (result?.rows) setRows(result.rows)
    setInfo(result?.message || result?.error || '')
  }
  useEffect(()=>{
    let active = true
    window.mariana.backend.accounts?.(['list']).then(result=>{if (active) accept(result)}).catch(()=>{if (active) setInfo('Could not load connections.')})
    return ()=>{active = false}
  },[])
  useEffect(() => {
    if (!row?.pending || busy || id === 'lastfm') return
    let active = true
    let timer: ReturnType<typeof setTimeout>
    const poll = async () => {
      try {
        const reply = await window.mariana.backend.accounts?.(['list'])
        if (!active) return
        if (!reply?.rows) { setInfo(reply?.error || 'Check sign-in again.'); return }
        const current = reply.rows.find(item => item.id === id)
        if (!current?.pending) { accept(reply); return }
        timer = setTimeout(poll, 2200)
      } catch { if (active) setInfo('Check sign-in again.') }
    }
    timer = setTimeout(poll, 1800)
    return () => { active = false; clearTimeout(timer) }
  }, [id, row?.pending, busy])
  async function run(op: string, ...args: string[]) {
    setBusy(true)
    try { accept(await window.mariana.backend.accounts?.(op==='list'?['list']:[op,id,...args])) }
    catch { setInfo('The account service is unavailable.') }
    finally { setBusy(false) }
  }
  async function profile(op: 'list' | 'create' | 'use') {
    setBusy(true)
    try {
      const args = op === 'list' ? ['profile', op] : ['profile', op, listener.trim()]
      const reply = await window.mariana.backend.accounts?.(args)
      setProfileInfo(reply?.message || reply?.error || 'The profile service is unavailable.')
    } catch { setProfileInfo('Could not reach the player backend.') }
    finally { setBusy(false) }
  }
  return <aside className="timer-popover account-popover" aria-label="Connections">
    <div className="popover-heading"><strong>Connections</strong><button onClick={close} aria-label="Close connections">×</button></div>
    <details onToggle={event => { if (event.currentTarget.open) void profile('list') }}>
      <summary>Listener profiles</summary>
      <pre aria-live="polite">{profileInfo}</pre>
      <label>Listener name <input maxLength={40} value={listener} onChange={event => setListener(event.target.value)}/></label>
      <div className="account-buttons">
        <button disabled={busy || !listener.trim()} onClick={() => void profile('create')}>Create</button>
        <button disabled={busy || !listener.trim()} onClick={() => void profile('use')}>Use on next launch</button>
        <button disabled={busy} onClick={() => void profile('list')}>List profiles</button>
      </div>
    </details>
    <label>Music and social accounts <select disabled={busy} value={id} onChange={event=>{setId(event.target.value);setHandle('');setInfo('')}}>
      {rows.map(item=><option key={item.id} value={item.id}>{item.name}</option>)}</select></label>
    {row && <><p>{row.verified ? 'Signed in as ' + row.verified : row.pending ? 'Waiting for your browser' : row.available ? 'Browser sign-in available' : ['spotify','youtube','lastfm','musicbrainz','tiktok','soundcloud'].includes(id)
        ? 'Browser sign-in needs an app registration on this computer.' : 'This desktop connector supports public profiles only.'}</p>
      <div className="account-buttons">
        {!row.pending && !row.verified && row.available && <button disabled={busy} onClick={()=>void run('connect')}>Sign in with {row.name}</button>}
        {row.pending && <><button disabled={busy} onClick={()=>void run(id==='lastfm'?'finish':'list')}>{id==='lastfm'?'Finish sign-in':'Check sign-in'}</button><button disabled={busy} onClick={()=>void run('cancel')}>Cancel</button></>}
        {row.verified && <><button disabled={busy} onClick={()=>void run('verify')}>Verify</button><button disabled={busy} onClick={()=>void run('disconnect')}>Disconnect</button></>}
        {(row.verified && ['youtube','spotify','lastfm','soundcloud'].includes(id) || row.linked && id==='listenbrainz') && <button disabled={busy} onClick={()=>void run('activity')}>{id==='lastfm'||id==='listenbrainz'?'Recent listens':'My playlists'}</button>}
      </div>
      {!row.verified && !row.pending && !row.available && id === 'spotify' &&
        <details className="spotify-registration">
          <summary>Set up Spotify sign-in</summary>
          <p>For the app owner only. Register this redirect URI in the Spotify dashboard.</p>
          <code>http://127.0.0.1:8789/accounts/callback</code>
          <button type="button" onClick={() => void window.mariana.openExternal('https://developer.spotify.com/dashboard')
            .catch(() => setInfo('Could not open the Spotify dashboard.'))}>Open Spotify dashboard</button>
          <label>Application Client ID
            <input autoComplete="off" maxLength={100} value={clientId} onChange={e => setClientId(e.target.value)} />
          </label>
          <p>Use only the public Client ID. Keep the client secret private.</p>
          <button disabled={busy || !clientId.trim()} onClick={() => void run('configure', clientId.trim())}>Save and sign in</button>
        </details>}
      {!row.available && !row.verified && ['youtube','lastfm','tiktok','musicbrainz','soundcloud'].includes(id)
        && <p>App owner setup in the local console <code>accounts setup {id}</code></p>}
      {row.notice && !row.pending && !row.verified && <p role="status">{row.notice}</p>}
      <button disabled={busy} onClick={()=>void run('open')}>{row.linked?'Open saved profile':'Open '+row.name}</button>
      <details key={id}><summary>Optional public profile link</summary>
        <label>{row.hint}<input maxLength={80} value={handle} onChange={event=>setHandle(event.target.value)}/></label>
        <div className="account-buttons">
          <button disabled={busy || !handle.trim()} onClick={()=>void run('link',handle)}>Save profile link</button>
          {row.linked && <button disabled={busy} onClick={()=>void run('unlink')}>Remove link</button>}
        </div>
      </details></>}
    <p role="status">{info}</p>
  </aside>
}
