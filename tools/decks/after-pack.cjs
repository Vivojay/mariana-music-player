const { execFileSync } = require('node:child_process')
const path = require('node:path')

module.exports = async function includeDecks(context) {
  if (context.electronPlatformName !== 'win32') return
  if (context.arch !== 1) throw Error('A matching Windows companion is required for this architecture.')
  const root = context.packager.projectDir
  const dest = path.join(context.appOutDir, 'resources', 'mariana-decks')
  execFileSync(process.platform === 'win32' ? 'python' : 'python3',
    [path.join(root, 'tools/decks/stage.py'), '--copy-to', dest], { cwd: root, stdio: 'inherit' })
  if (process.env.WIN_CSC_LINK) {
    const executable = path.join(dest, 'mixxx.exe')
    if (!await context.packager.signIf(executable)) {
      throw Error('The custom Decks executable could not be signed for this release.')
    }
    if (process.platform === 'win32') {
      execFileSync('powershell.exe', ['-NoProfile', '-NonInteractive', '-Command',
        "if ((Get-AuthenticodeSignature -LiteralPath $env:MARIANA_VERIFY_DECKS).Status -ne 'Valid') { exit 1 }"],
      { env: { ...process.env, MARIANA_VERIFY_DECKS: executable }, stdio: 'inherit' })
    }
  }
}
