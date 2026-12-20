const { app, protocol } = require('electron')
const { spawn, fork } = require('node:child_process')
const path = require('node:path')
const { pathToFileURL } = require('node:url')
const root = path.resolve(__dirname, '../..')
const launch = require('../../desktop/launch/controller.cjs')
const metadata = require(path.join(root, 'package.json'))
const node = process.env.npm_node_execpath || 'node'

// The dev script is a file entry. Match the identity Electron sets for "electron .".
app.setAppPath(root)
app.name = metadata.build?.productName || metadata.name
if (process.platform === 'win32') app.setAppUserModelId(metadata.build.appId)
app.setVersion(metadata.version)
if (process.platform === 'linux') app.setDesktopName(metadata.desktopName || app.name.toLowerCase() + '.desktop')
if (process.env.MARIANA_STUDIO_PROFILE && path.isAbsolute(process.env.MARIANA_STUDIO_PROFILE)) {
  app.setPath('userData', process.env.MARIANA_STUDIO_PROFILE)
}
if (process.env.MARIANA_E2E === '1') {
  app.setPath('userData', process.env.MARIANA_E2E_DATA_DIR || path.join(app.getPath('temp'), 'mariana-e2e-' + process.pid))
}
protocol.registerSchemesAsPrivileged([
  { scheme: 'mariana-video', privileges: { standard: true, secure: true, stream: true } },
])

let splash, build, vite, failure, quitting = false
let deadline
function stopWorkers() {
  quitting = true
  clearTimeout(deadline)
  if (build && build.exitCode === null && !build.killed) build.kill()
  if (vite?.connected) vite.disconnect()
}
function fail(error) {
  if (quitting || failure) return
  failure = error?.message || String(error)
  console.error('[mariana:dev]', failure)
  stopWorkers()
  if (!launch.error(failure)) app.quit()
}
function compileBridge() {
  return new Promise((resolve, reject) => {
    build = spawn(node, ['tools/transpile-electron.mjs'], {cwd:root, stdio:'inherit', windowsHide:true})
    build.once('error', reject)
    build.once('exit', (code, signal) => code === 0 ? resolve() : reject(Error('Desktop build stopped (' + (signal || code) + ').')))
  })
}
function serveRenderer() {
  return new Promise((resolve, reject) => {
    vite = fork(path.join(__dirname, 'vite.mjs'), [], {
      cwd:root, execPath:node, execArgv:[], stdio:['ignore','inherit','inherit','ipc'], windowsHide:true,
    })
    vite.once('error', reject)
    vite.on('message', message => { if (message === 'listening') resolve() })
    vite.once('exit', (code, signal) => {
      const error = Error('Vite stopped (' + (signal || code) + '). See the terminal for details.')
      reject(error)
      if (!quitting) fail(error)
    })
  })
}
function focusSplash() {
  if (splash && !splash.isDestroyed()) {
    if (splash.isMinimized()) splash.restore()
    splash.show()
    splash.focus()
  }
}
async function start() {
  const initial = splash = launch.show()
  if (process.env.MARIANA_STARTUP_TIMING === '1') {
    initial.once('ready-to-show', () => console.log('[mariana:dev] splash painted at ' + Math.round(process.uptime()*1000) + ' ms of Electron uptime'))
  }
  // Launch expensive work outside the UI process, after issuing the first window load.
  await Promise.all([compileBridge(), serveRenderer()])
  if (quitting) return
  process.env.MARIANA_DEV_LAUNCHER_PID = String(process.pid)
  initial.once('closed', () => {
    clearTimeout(deadline)
    splash = null
    app.removeListener('second-instance', focusSplash)
  })
  deadline = setTimeout(() => fail(Error('The desktop workspace did not finish loading.')), 60000)
  await import(pathToFileURL(path.join(root, 'dist-electron/main.js')).href)
}
if (process.env.MARIANA_E2E !== '1' && !app.requestSingleInstanceLock()) {
  app.quit()
} else {
  app.on('second-instance', focusSplash)
  app.on('before-quit', stopWorkers)
  process.once('exit', stopWorkers)
  for (const signal of ['SIGINT','SIGTERM']) process.once(signal, () => {stopWorkers(); app.quit()})
  app.whenReady().then(start).catch(fail)
}
