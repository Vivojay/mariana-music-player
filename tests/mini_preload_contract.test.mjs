// Exercise the real Mini-player preload with a recording IPC adapter and no Electron process.
import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import {stripTypeScriptTypes} from 'node:module'
import {test} from 'node:test'
import {runInNewContext} from 'node:vm'

test('the Mini-player exposes only its current narrow API and forwards media-bound calls', async () => {
  const ts = readFileSync(new URL('../desktop/miniPreload.cts', import.meta.url), 'utf8')
  const js = stripTypeScriptTypes(ts)
  const electron = /^import \{ contextBridge, ipcRenderer \} from 'electron'$/m
  assert.match(js, electron)
  const exposed = [], calls = [], listeners = new Map()
  const ipcRenderer = {
    async invoke(...args) { calls.push(args) },
    on(channel, callback) { listeners.set(channel, callback) },
    removeListener(channel, callback) {
      assert.equal(listeners.get(channel), callback)
      listeners.delete(channel)
    },
  }
  runInNewContext(js.replace(electron, ''), {
    ipcRenderer,
    contextBridge:{exposeInMainWorld:(...args) => exposed.push(args)},
    process:{platform:'win32'},
  })
  assert.equal(exposed.length, 1)
  const [[name, api]] = exposed
  assert.equal(name, 'marianaMini')
  assert.deepEqual(Object.keys(api).sort(), [
    'artworkData', 'waveform', 'videoStatus', 'videoConfigure', 'videoFilter', 'videoCaptionFile',
    'videoCaptionSelect', 'videoCaptionLanguages', 'videoCaptionAutomatic',
    'videoCaptionConfigure', 'videoAudioOffset', 'downloadCurrent', 'downloadStatus',
    'snapshot', 'onSnapshot', 'play', 'pause', 'previous', 'next', 'seek', 'showMain', 'hide', 'platform',
  ].sort())
  assert.equal(api.platform, 'win32')
  await api.artworkData('current-key')
  await api.seek('item', 42.125)
  await api.videoStatus()
  await api.videoCaptionConfigure('item', 'shift', 250)
  await api.videoAudioOffset('item', -50, true)
  await api.downloadCurrent('item', 'mp4')
  await api.downloadStatus()
  assert.deepEqual(calls, [
    ['mini:artwork-data','current-key'], ['mini:seek','item',42.125], ['mini:video-status'],
    ['mini:video-caption-configure','item','shift',250],
    ['mini:video-audio-offset','item',-50,true],
    ['mini:download-current','item','mp4'], ['mini:download-status'],
  ])
  const snapshots = []
  const close = api.onSnapshot((...args) => snapshots.push(args))
  const value = {revision:7}
  listeners.get('mini:snapshot-updated')({sender:'host'}, value)
  assert.deepEqual(snapshots, [[value]])
  close()
  assert.equal(listeners.size, 0)
})

test('the Mini artwork handler only returns the current cache entry to its own main frame', () => {
  const source = readFileSync(new URL('../desktop/main.ts', import.meta.url), 'utf8')
  const reader = source.slice(source.indexOf('function readCurrentArtwork('), source.indexOf('function readHomepageImage('))
  const handler = source.slice(source.indexOf("  ipcMain.handle('mini:artwork-data'"), source.indexOf("  ipcMain.handle('mini:snapshot'"))
  const sender = {mainFrame:{}}, event = {sender, senderFrame:sender.mainFrame}
  const key = 'a'.repeat(64) + '.png'
  let request
  const reads = []
  const context = {
    backendReady:true,
    playbackStatus:{media_id:'current'},
    artworkStatus:{media_id:'current', available:true, cache_key:key, mime_type:'image/png'},
    ipcMain:{handle:(_channel, callback) => { request = callback }},
    miniPlayerWindow:{webContents:sender, isDestroyed:() => false},
    validArtworkCacheKey:value => value === key,
    readCachedImage:(...args) => { reads.push(args); return {ok:true} },
  }
  runInNewContext(stripTypeScriptTypes(reader + '\n' + handler), context)
  assert.equal(request(event, key).ok, true)
  assert.equal(request(event, 'other').ok, false)
  assert.equal(request({...event, sender:{}}, key).ok, false)
  assert.equal(request({...event, senderFrame:{}}, key).ok, false)
  context.playbackStatus.media_id = 'next'
  assert.equal(request(event, key).ok, false)
  context.playbackStatus.media_id = 'current'
  context.backendReady = false
  assert.equal(request(event, key).ok, false)
  assert.deepEqual(reads.map(row => row.slice(0, 4)), [['artwork',key,'image/png',8388608]])
})

test('the desktop preload preserves optional lyrics settings and media-bound controls', async () => {
  const ts = readFileSync(new URL('../desktop/preload.cts', import.meta.url), 'utf8')
  const js = stripTypeScriptTypes(ts).replace(/^import .*from 'electron'$/m, '')
  let api
  const calls = []
  runInNewContext(js, {
    contextBridge:{exposeInMainWorld:(name, value) => { assert.equal(name,'mariana'); api = value.backend }},
    process:{platform:'linux'},
    ipcRenderer:{invoke:async (...args) => { calls.push(args) }},
  })
  await api.lyricsRequest('song', true, {mode:'timed'})
  await api.setRating('song', 3)
  await api.videoCaptionSelect('song', 2, 'cc-en')
  assert.deepEqual(calls, [
    ['backend:lyrics-request', 'song', true, {mode:'timed'}],
    ['backend:rating-set', 'song', 3],
    ['backend:video-caption-select', 'song', 2, 'cc-en'],
  ])
})
