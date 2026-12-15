const { app, BrowserWindow, ipcMain } = require('electron')
const path = require('node:path')

let splash = null
let workspace = null
let painted = false
let loaded = false
let mounted = false
let presenting = false
let startupDeadline
let released = false
let finished = false
let failed = false

const installHandoffCover = `(() => {
  const cover = document.createElement('div')
  cover.id = 'mariana-handoff-cover'
  cover.className = 'mariana-launch'
  cover.setAttribute('aria-hidden', 'true')
  const disc = document.createElement('span')
  disc.className = 'launch-disc'
  const name = document.createElement('strong')
  name.textContent = 'mariana'
  const status = document.createElement('small')
  status.textContent = 'Opening player…'
  cover.append(disc, name, status)
  document.body.append(cover)
  return true
})()`
const dismissHandoffCover = `(() => {
  const cover = document.getElementById('mariana-handoff-cover')
  if (!cover) return
  if (matchMedia('(prefers-reduced-motion: reduce)').matches) return cover.remove()
  cover.animate([{opacity: 1}, {opacity: 0}], {duration: 180, fill: 'forwards'}).finished
    .then(() => cover.remove(), () => cover.remove())
})()`

function finishHandoff(previous, next) {
  if (failed || splash !== previous || workspace !== next || next.isDestroyed()) return
  if (!next.isVisible() && !next.isMinimized()) {
    error('The desktop window could not be shown.')
    return
  }
  const minimized = previous.isMinimized()
  if (minimized) next.minimize()
  clearTimeout(startupDeadline)
  finished = true
  splash = null
  previous.destroy()
  if (!minimized) next.focus()
  void next.webContents.executeJavaScript(dismissHandoffCover).catch(() => {
    if (!next.isDestroyed()) next.webContents.executeJavaScript(
      "document.getElementById('mariana-handoff-cover')?.remove()",
    ).catch(() => {})
  })
}

function reveal() {
  if (!splash || !workspace || !painted || !loaded || !mounted || !released
      || failed || presenting || workspace.isDestroyed()) return
  presenting = true
  const previous = splash
  const next = workspace
  if (previous.isMinimized()) {
    // Preserve an explicit minimize without bringing either window to the foreground.
    next.showInactive()
    next.minimize()
    finishHandoff(previous, next)
    return
  }

  // Windows can map the workspace several frames after BrowserWindow.show().
  // Keep our cover above it until the native show event and fresh renderer paints.
  const windows = process.platform === 'win32'
  if (windows) previous.setAlwaysOnTop(true)
  const contents = next.webContents
  const present = async () => {
    const throttled = contents.getBackgroundThrottling()
    try {
      contents.setBackgroundThrottling(false)
      await contents.executeJavaScript(
        'new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(() => resolve(true))))',
      )
      if (failed || splash !== previous || next.isDestroyed()) return
      const image = await contents.capturePage({ x: 0, y: 0, width: 1, height: 1 })
      if (image.isEmpty()) throw new Error('The desktop window could not present a frame.')
      // Let the Windows compositor commit the newly mapped window beneath the splash.
      if (windows) await new Promise(resolve => setTimeout(resolve, 120))
      finishHandoff(previous, next)
    } catch (reason) {
      if (splash === previous && !failed) error(reason)
    } finally {
      if (!contents.isDestroyed()) contents.setBackgroundThrottling(throttled)
    }
  }
  void contents.executeJavaScript(installHandoffCover).then(() => {
    if (failed || splash !== previous || next.isDestroyed()) return
    if (next.isVisible()) void present()
    else next.once('show', () => void present())
    if (previous.isMaximized()) next.maximize()
    if (process.platform === 'linux') next.show()
    else next.showInactive()
    if (!windows && process.platform !== 'linux') previous.moveTop()
  }).catch(reason => {
    if (splash === previous && !failed) error(reason)
  })
}

function release() {
  const managed = Boolean(splash)
  released = true
  reveal()
  return managed
}

function rendererMounted() {
  mounted = true
  reveal()
}

function update() {
  if (!splash || splash.isDestroyed() || splash.webContents.isLoadingMainFrame()) return
  splash.webContents.send('mariana:launch-state', {
    maximized: splash.isMaximized(), attached: Boolean(workspace), failed,
  })
}

function focus() {
  if (!splash || splash.isDestroyed()) return false
  if (splash.isMinimized()) splash.restore()
  splash.show()
  splash.focus()
  return true
}

function show() {
  if (finished || splash) return splash
  const win = new BrowserWindow({
    title: 'Mariana',
    icon: app.isPackaged ? path.join(process.resourcesPath, 'tray-icon.png') : path.resolve(__dirname, '../../res/mariana-wave.png'),
    width: 1060, height: 700, minWidth: 360, minHeight: 230,
    frame: false, resizable: true, minimizable: true, maximizable: true,
    skipTaskbar: true, backgroundColor: '#080b16',
    webPreferences: {
      sandbox: true, contextIsolation: true, nodeIntegration: false,
      preload: path.join(__dirname, 'controls.cjs'),
    },
  })
  splash = win
  win.setMenuBarVisibility(false)
  win.webContents.setWindowOpenHandler(() => ({ action: 'deny' }))
  win.webContents.on('will-navigate', event => event.preventDefault())

  function control(event, intent) {
    if (event.sender !== win.webContents || event.senderFrame !== win.webContents.mainFrame) return
    switch (intent) {
      case 'minimize': win.minimize(); break
      case 'maximize':
        if (win.isMaximized()) win.unmaximize()
        else win.maximize()
        break
      case 'workspace': release(); break
      case 'exit': if (failed) app.quit(); break
    }
  }

  ipcMain.on('mariana:launch-control', control)
  win.on('maximize', update)
  win.on('unmaximize', update)
  win.webContents.on('did-finish-load', update)
  win.once('closed', () => {
    ipcMain.removeListener('mariana:launch-control', control)
    if (splash === win) {
      clearTimeout(startupDeadline)
      splash = null
      app.quit()
    }
  })
  void win.loadFile(path.join(__dirname, 'view.html')).catch(reason => {
    console.error('[mariana:splash]', reason)
    release()
  })
  return win
}

function attach(win) {
  if (!splash) return
  workspace = win
  startupDeadline = setTimeout(() => error('The desktop renderer did not finish starting.'), 60_000)
  update()
  win.once('ready-to-show', () => { painted = true; reveal() })
  win.webContents.once('did-finish-load', () => { loaded = true; reveal() })
  win.webContents.on('did-fail-load', (_event, code, description, _url, mainFrame) => {
    if (mainFrame && code !== -3 && splash) error(description)
  })
}

function error(reason) {
  if (!splash) return false
  failed = true
  clearTimeout(startupDeadline)
  if (process.platform === 'win32') splash.setAlwaysOnTop(false)
  if (splash.isMinimized()) splash.restore()
  update()
  console.error('[mariana:launch]', reason)
  return true
}
module.exports = { show, attach, release, rendererMounted, focus, error }
