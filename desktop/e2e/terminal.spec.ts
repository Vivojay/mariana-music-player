import { _electron as electron, expect, test } from '@playwright/test'
import path from 'node:path'

test('hosts the real Mariana PTY in the riced terminal shell', async () => {
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, MARIANA_E2E: '1', MARIANA_E2E_USE_DIST: '1' },
  })
  try {
    const page = await application.firstWindow()
    page.on('console', (message) => console.log(`[renderer:${message.type()}] ${message.text()}`))
    page.on('requestfailed', (request) => {
      if (!request.url().startsWith('file:')) return
      // Identify missing bundled assets without logging URL parameters or local paths.
      const url = new URL(request.url())
      console.error('[renderer:missing]', path.basename(url.pathname), request.failure()?.errorText)
    })
    page.on('pageerror', (error) => console.error(`[renderer:error] ${error.message}`))
    await expect(page).toHaveTitle('Mariana')
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByRole('button', { name: 'Flow', exact: true })).toHaveAttribute('aria-pressed', 'true')
    await expect(page.locator('.terminal-surface')).toHaveCount(0)
    await page.getByRole('button', { name: 'Console', exact: true }).click()
    await expect(page.getByLabel('Mariana command terminal')).toBeVisible({ timeout: 30_000 })
    await expect.poll(
      () => page.evaluate(async () => (await window.mariana.backend.snapshot()).playback?.schema_version),
      { timeout: 10_000 },
    ).toBe(8)
    const backendSnapshot = await page.evaluate(() => window.mariana.backend.snapshot())
    expect(backendSnapshot.ready).toBe(true)
    expect(backendSnapshot.diagnostic).toBeNull()
    expect(backendSnapshot.playback).toMatchObject({
      state: 'idle',
      library_index: null,
      queue_position: null,
      queue_count: expect.any(Number),
    })
    expect(await page.evaluate(() => Object.keys(window.mariana.backend).sort())).toEqual([
      'accounts', 'applyTheme', 'artworkConfigure', 'artworkData', 'artworkDownload',
      'artworkShow', 'chapterLike', 'commandCatalog', 'crossfadeConfigure', 'discoveryBegin',
      'discoveryCancel', 'discoveryChoose', 'downloadCurrent', 'downloadStatus', 'equalizerConfigure',
      'equalizerStatus', 'findAction', 'findPage', 'focusRecoveryRetry', 'homepageConfigure',
      'homepageImageData', 'homepageMedia', 'homepageOpen', 'homepageRefresh', 'languageText',
      'libraryPage', 'librarySelect', 'listeningHistory', 'lyricsHide', 'lyricsOffset',
      'lyricsPick', 'lyricsRequest', 'lyricsSearch', 'lyricsStatus', 'mediaStudio',
      'next', 'onEvent', 'pause', 'play', 'playHistory',
      'playerStage', 'previous', 'pulse', 'replay', 'seek',
      'setRating', 'snapshot', 'startQueue', 'streamTimes', 'strudelDelete',
      'strudelOpen', 'strudelPreview', 'strudelSave', 'studio', 'toggleFavorite',
      'videoAudioOffset', 'videoCaptionAutomatic', 'videoCaptionConfigure', 'videoCaptionFile', 'videoCaptionLanguages',
      'videoCaptionSelect', 'videoConfigure', 'videoFilter', 'videoStatus', 'videoWindow',
    ])
    const commandSuggestions = page.getByRole('combobox', { name: 'Explore commands', exact: true })
    const suggestionStatus = page.locator('#command-suggestion-status')
    const suggestions = page.getByRole('listbox', { name: 'Available commands' })
    await page.mouse.move(0, 0)
    await commandSuggestions.focus()
    await expect(suggestionStatus).toContainText(/command suggestions/i)
    await expect(suggestions).toBeVisible()
    await commandSuggestions.fill('pla')
    await expect(commandSuggestions).not.toHaveAttribute('aria-busy')
    await expect(suggestionStatus).toContainText(/^\d+ command suggestions/)
    await expect(suggestions.getByRole('option', { selected: true }).locator('strong')).toHaveText('play')
    // Backend readiness precedes the interactive prompt reaching the renderer.
    // Wait for that final startup output before testing transcript stability.
    await expect(page.getByLabel('Terminal output')).toContainText(/ready\s*❱/, { timeout: 10_000 })
    await application.evaluate(({ ipcMain }) => {
      const observation = globalThis as typeof globalThis & { suggestionInputCount: number }
      observation.suggestionInputCount = 0
      ipcMain.on('terminal:write', () => { observation.suggestionInputCount += 1 })
    })
    const terminalBeforeAcceptance = await page.getByLabel('Terminal output').textContent()
    await commandSuggestions.press('ArrowDown')
    await expect(commandSuggestions).toHaveAttribute('aria-activedescendant', /command-suggestion-/)
    await expect(suggestions.getByRole('option', { selected: true }).locator('strong')).toHaveText('playlist')
    await commandSuggestions.press('Tab')
    await expect(commandSuggestions).toHaveValue('playlist')
    await expect(suggestions).toBeHidden()
    await expect(commandSuggestions).toBeFocused()
    expect(await page.getByLabel('Terminal output').textContent()).toBe(terminalBeforeAcceptance)
    await commandSuggestions.fill('pla')
    await suggestions.getByRole('option').getByText('play', { exact: true }).click()
    await expect(commandSuggestions).toHaveValue('play')
    await expect(suggestions).toBeHidden()
    expect(await page.getByLabel('Terminal output').textContent()).toBe(terminalBeforeAcceptance)
    await commandSuggestions.fill('pla')
    await expect(suggestions).toBeVisible()
    await commandSuggestions.press('Escape')
    await expect(suggestions).toBeHidden()
    expect(await application.evaluate(() => (
      globalThis as typeof globalThis & { suggestionInputCount: number }
    ).suggestionInputCount)).toBe(0)
    const commandCatalog = await page.evaluate(() => window.mariana.backend.commandCatalog())
    expect(commandCatalog.ok).toBe(true)
    if (commandCatalog.ok) {
      expect(commandCatalog.catalog.schema_version).toBe(1)
      expect(commandCatalog.catalog.entries.length).toBeGreaterThan(20)
      expect(commandCatalog.catalog.entries.find((entry) => entry.canonical === 'now')?.aliases).toEqual([])
      expect(JSON.stringify(commandCatalog)).not.toMatch(/https?:\/\/|[a-z]:[\\/]|\\\\/i)
    }
    const compatibilityCatalog = await page.evaluate(() => (
      window.mariana.backend.commandCatalog({ includeCompatibility: true })
    ))
    expect(compatibilityCatalog.ok).toBe(true)
    if (compatibilityCatalog.ok) {
      expect(compatibilityCatalog.catalog.entries.find((entry) => entry.canonical === 'now')?.aliases).toEqual(['.'])
      expect(compatibilityCatalog.catalog.entries.some((entry) => entry.canonical === '/rs')).toBe(false)
    }
    expect(await page.evaluate(() => window.mariana.backend.seek('missing-media', 10))).toEqual({
      ok: false,
      error: 'Current media changed; try again',
    })
    await expect(page.getByLabel('Playback status')).toContainText('Nothing playing')
    await expect(page.getByLabel('Desktop operational status')).toContainText('PTY')
    await expect(page.getByLabel('Terminal theme')).toHaveValue('aurora')
    await commandSuggestions.fill('sleep status')
    await commandSuggestions.press('Enter')
    await expect(commandSuggestions).toHaveValue('')
    await expect(page.getByLabel('Terminal output')).toContainText('Sleep timer is inactive', { timeout: 10_000 })
    expect(await application.evaluate(() => (
      globalThis as typeof globalThis & { suggestionInputCount: number }
    ).suggestionInputCount)).toBe(1)
    await page.getByText('◷ Sleep').click()
    await expect(page.getByLabel('Sleep timer')).toBeVisible()
    await page.screenshot({ path: path.join('temp', 'electron-smoke.png') })
    await page.evaluate(() => window.mariana.terminal.write('exit\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Do you want to exit?')
    await page.evaluate(() => window.mariana.terminal.write('y\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Exiting...')
    await expect.poll(() => application.windows().length, { timeout: 10_000 }).toBe(0)
  } finally {
    await application.close()
  }
})

test('preserves PTY controls, history, resize, themes, and session restart', async () => {
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, MARIANA_E2E: '1', MARIANA_E2E_USE_DIST: '1' },
  })
  try {
    const page = await application.firstWindow()
    await page.getByRole('button', { name: 'Console', exact: true }).click()
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })
    await expect(page.getByLabel('Terminal theme')).toBeVisible()
    for (const theme of ['windows', 'kitty', 'gruvbox', 'aurora']) {
      await page.getByLabel('Terminal theme').selectOption(theme)
      await expect(page.locator('main')).toHaveClass(new RegExp(`theme-${theme}`))
    }
    await page.setViewportSize({ width: 1180, height: 760 })
    await page.evaluate(() => window.mariana.terminal.write('sleep status\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Sleep timer is inactive', { timeout: 10_000 })
    // Resizing reaches xterm through ResizeObserver; backend output readiness
    // does not imply that the renderer has applied the new terminal geometry.
    await expect(async () => {
      const terminalGeometry = await page.locator('.terminal-surface').evaluate((surface) => {
        const frame = surface.closest('.terminal-frame')
        const screen = surface.querySelector('.xterm-screen')
        const header = frame?.querySelector('.terminal-lights')
        const badge = header?.querySelector('i')
        const title = header?.querySelector('span')
        if (!frame || !screen || !header || !badge || !title) throw new Error('Missing terminal frame, screen, badge or title')
        const frameRect = frame.getBoundingClientRect()
        const surfaceRect = surface.getBoundingClientRect()
        const screenRect = screen.getBoundingClientRect()
        const headerRect = header.getBoundingClientRect()
        const children = [badge, title].map((element) => element.getBoundingClientRect())
        const style = getComputedStyle(surface)
        return {
          topInset: surfaceRect.top - frameRect.top,
          bottomInset: frameRect.bottom - surfaceRect.bottom,
          paddingBottom: style.paddingBottom,
          screenBottom: screenRect.bottom,
          surfaceBottom: surfaceRect.bottom,
          headerTop: headerRect.top,
          headerBottom: headerRect.bottom,
          surfaceTop: surfaceRect.top,
          frameTop: frameRect.top,
          title: title.textContent,
          badge: badge.textContent,
          insideHeader: children.every((rect) => rect.width > 0 && rect.height > 0
            && rect.top >= headerRect.top && rect.bottom <= headerRect.bottom
            && rect.left >= headerRect.left && rect.right <= headerRect.right),
          separate: children[0].right <= children[1].left,
        }
      })
      expect(terminalGeometry.topInset).toBeGreaterThanOrEqual(29)
      expect(terminalGeometry.bottomInset).toBeGreaterThanOrEqual(8)
      expect(terminalGeometry.paddingBottom).toBe('0px')
      expect(terminalGeometry.screenBottom).toBeLessThanOrEqual(terminalGeometry.surfaceBottom + 1)
      expect(terminalGeometry.headerTop).toBeGreaterThanOrEqual(terminalGeometry.frameTop)
      expect(terminalGeometry.headerBottom).toBeLessThanOrEqual(terminalGeometry.surfaceTop)
      expect(terminalGeometry.title).toBe('Mariana Console')
      expect(terminalGeometry.badge).toBe('›_')
      expect(terminalGeometry.insideHeader).toBe(true)
      expect(terminalGeometry.separate).toBe(true)
    }).toPass({ timeout: 5_000 })
    await page.evaluate(() => window.mariana.terminal.write('weblinks\r'))
    const terminalInput = page.locator('.xterm-helper-textarea')
    await terminalInput.focus()
    await terminalInput.pressSequentially('clear')
    await terminalInput.press('Enter')
    await expect(page.getByLabel('Terminal output')).not.toContainText('Weblinks feature', { timeout: 10_000 })
    await page.evaluate(() => window.mariana.terminal.write('sleep status\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Sleep timer is inactive', { timeout: 10_000 })
    await page.locator('.xterm-helper-textarea').press('ArrowUp')
    await page.locator('.xterm-helper-textarea').press('Enter')
    await expect(page.getByLabel('Terminal output')).toContainText('Sleep timer is inactive')
    await page.keyboard.press('Control+Shift+P')
    await expect(page.getByLabel('Sleep timer')).toBeVisible()
    await page.getByTitle('Restart Mariana session').click()
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })
    await page.getByLabel('New terminal view').click()
    await expect(page.getByRole('tab', { name: 'View 2' })).toHaveAttribute('aria-selected', 'true')
    await page.evaluate(() => window.mariana.terminal.write('exit y\r'))
    await expect(page.getByRole('tab', { name: 'View 2' })).toHaveCount(0, { timeout: 10_000 })
    await expect(page.getByRole('tab', { name: 'View 1' })).toHaveAttribute('aria-selected', 'true')
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })
    await page.screenshot({ path: path.join('test-results', 'terminal-themes-and-restart.png'), fullPage: true })
  } finally {
    await application.close()
  }
})

test('hides window close to tray by default and honors the quit preference', async () => {
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, MARIANA_E2E: '1', MARIANA_E2E_USE_DIST: '1' },
  })
  try {
    const page = await application.firstWindow()
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })

    await application.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.close())
    await expect.poll(
      () => application.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.isVisible()),
    ).toBe(false)
    expect((await page.evaluate(() => window.mariana.backend.snapshot())).ready).toBe(true)

    await application.evaluate(({ BrowserWindow }) => {
      const window = BrowserWindow.getAllWindows()[0]
      window?.show()
      window?.focus()
    })
    await page.getByRole('button', { name: 'Console', exact: true }).click()
    await expect(page.getByLabel('Mariana command terminal')).toBeVisible()
    await page.evaluate(() => window.mariana.terminal.write('sleep status\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Sleep timer is inactive', { timeout: 10_000 })

    await page.evaluate(() => window.mariana.terminal.write('desktop close quit\r'))
    await expect(page.getByLabel('Terminal output')).toContainText('Desktop close button set to quit.')
    await application.evaluate(({ BrowserWindow }) => BrowserWindow.getAllWindows()[0]?.close())
    await expect.poll(() => application.windows().length, { timeout: 10_000 }).toBe(0)
  } finally {
    await application.close()
  }
})

test('creates one Mini-player window and hides it instead of closing it', async () => {
  const application = await electron.launch({
    args: ['.'],
    env: { ...process.env, MARIANA_E2E: '1', MARIANA_E2E_USE_DIST: '1' },
  })
  try {
    const page = await application.firstWindow()
    await expect(page.locator('.backend-dot.ready')).toBeVisible({ timeout: 30_000 })

    await page.getByRole('button', { name: 'Open Mini-player' }).click()
    await expect.poll(() => application.windows().length).toBe(2)
    const miniPlayer = application.windows().find((window) => window.url().includes('surface=mini'))
    if (!miniPlayer) throw new Error('Mini-player window was not created')
    await expect(miniPlayer).toHaveTitle('Mariana Mini-player')
    await miniPlayer.getByRole('button', { name: 'Keyboard shortcuts' }).click()
    const guide = miniPlayer.getByRole('dialog', { name: 'Keyboard shortcuts' })
    await expect(guide).toBeVisible()
    await miniPlayer.keyboard.press('Escape')
    await expect(guide).toHaveCount(0)
    await expect(miniPlayer.getByText('Mariana Mini-player', { exact: true })).toBeVisible()
    await expect(miniPlayer.getByRole('region', { name: 'Now playing' })).toBeVisible()
    await expect(miniPlayer.getByRole('img', { name: 'Album artwork unavailable' })).toBeVisible()
    await expect(miniPlayer.getByRole('region', { name: 'Playback status' })).toBeVisible()
    await expect(miniPlayer.getByRole('button', { name: 'Play', exact: true })).toBeDisabled()
    await expect(miniPlayer.getByRole('button', { name: 'Previous' })).toBeDisabled()
    await expect(miniPlayer.getByRole('button', { name: 'Next' })).toBeDisabled()
    expect(await miniPlayer.evaluate(() => Object.keys(window.marianaMini).sort())).toEqual([
      'artworkData', 'downloadCurrent', 'downloadStatus', 'hide', 'next',
      'onSnapshot', 'pause', 'platform', 'play', 'previous',
      'seek', 'showMain', 'snapshot', 'videoAudioOffset', 'videoCaptionAutomatic',
      'videoCaptionConfigure', 'videoCaptionFile', 'videoCaptionLanguages', 'videoCaptionSelect', 'videoConfigure',
      'videoFilter', 'videoStatus', 'waveform',
    ])
    expect(await miniPlayer.evaluate(() => typeof window.mariana)).toBe('undefined')
    expect(await miniPlayer.evaluate(() => window.marianaMini.next('missing-media'))).toEqual({
      ok: false,
      error: 'Current media changed; try again',
    })
    expect(await miniPlayer.evaluate(() => window.marianaMini.seek('missing-media', 10))).toEqual({
      ok: false,
      error: 'Current media changed; try again',
    })

    await application.evaluate(({ BrowserWindow }) => {
      BrowserWindow.getAllWindows().find((window) => window.getTitle() === 'Mariana Mini-player')?.close()
    })
    await expect.poll(() => application.evaluate(({ BrowserWindow }) => (
      BrowserWindow.getAllWindows().find((window) => window.getTitle() === 'Mariana Mini-player')?.isVisible()
    ))).toBe(false)

    await page.getByRole('button', { name: 'Open Mini-player' }).click()
    await expect.poll(() => application.windows().length).toBe(2)
    await expect.poll(() => application.evaluate(({ BrowserWindow }) => (
      BrowserWindow.getAllWindows().find((window) => window.getTitle() === 'Mariana Mini-player')?.isVisible()
    ))).toBe(true)

    await miniPlayer.getByRole('button', { name: 'Hide Mini-player' }).click()
    await expect.poll(() => application.evaluate(({ BrowserWindow }) => (
      BrowserWindow.getAllWindows().find((window) => window.getTitle() === 'Mariana Mini-player')?.isVisible()
    ))).toBe(false)
  } finally {
    await application.close()
  }
})
