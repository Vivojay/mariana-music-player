import type { ElectronApplication } from '@playwright/test'

/** Observe one app's command input without retaining the user's terminal data. */
export function observeTerminalInput(application: ElectronApplication, expectedLine: string) {
  return application.evaluateHandle(({ ipcMain }, line) => {
    const counts = { submitted: 0, unexpected: 0 }
    ipcMain.on('terminal:write', (_event: unknown, data: unknown) => {
      // prompt_toolkit asks for the cursor position when the next prompt opens.
      // xterm replies on the same IPC channel. Only a complete ESC[row;colR is a reply.
      if (typeof data === 'string' && data.startsWith('\u001b[')
          && /^[1-9]\d{0,4};[1-9]\d{0,4}R$/u.test(data.slice(2))) return
      if (data === line + '\r') counts.submitted += 1
      else counts.unexpected += 1
    })
    return counts
  }, expectedLine)
}
