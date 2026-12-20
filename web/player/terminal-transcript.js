/* Use xterm.js's terminal grid while preserving Mariana's input and approval model. */
(() => {
  'use strict';
  // Only styling escapes reach the emulator. The browser command stream is not a PTY.
  function terminalText(value) {
    return String(value ?? '').slice(-64000)
      .replace(/\x1b\[[0-?]*[ -/]*[@-~]|[\x00-\x08\x0b\x0c\x0e-\x1f\x7f-\x9f]/g,
        sequence => /^\x1b\[[0-9;]{0,80}m$/.test(sequence) ? sequence : '')
      .replace(/\r\n|\r|\n/g, '\r\n');
  }

  let activeTerminal, palette;
  function setPalette(tokens) {
    if (!tokens) return;
    const next = Object.fromEntries(Object.entries(tokens).filter(([key, value]) =>
      /^[A-Za-z]+$/.test(key) && typeof value === 'string' && /^#[a-f0-9]{6}([a-f0-9]{2})?$/i.test(value)));
    if (!next.foreground || !next.background || JSON.stringify(palette) === JSON.stringify(next)) return;
    palette = next;
    for (const [key, value] of Object.entries(next)) {
      document.documentElement.style.setProperty('--console-' + key, value);
    }
    if (activeTerminal) activeTerminal.options.theme = palette;
  }

  function mount(log, input) {
    const Terminal = globalThis.Terminal;
    if (typeof Terminal !== 'function' || !log) return null;
    const screen = document.createElement('div');
    screen.className = 'mariana-terminal-grid';
    screen.setAttribute('aria-label', log.getAttribute('aria-label') || 'Terminal output');
    log.before(screen);
    const fontFamily = '"Cascadia Code", "SFMono-Regular", "DejaVu Sans Mono", Consolas, monospace';
    const terminal = new Terminal({
      disableStdin:true, screenReaderMode:true, cursorBlink:false,
      fontFamily, fontSize:14, lineHeight:1.16, scrollback:1200,
      theme:{
        background:'#11111b', foreground:'#cdd6f4', cursor:'#f5e0dc', selectionBackground:'#41475b',
        black:'#45475a', red:'#f38ba8', green:'#a6e3a1', yellow:'#f9e2af', blue:'#89b4fa',
        magenta:'#cba6f7', cyan:'#94e2d5', white:'#cdd6f4', brightBlack:'#585b70',
        brightRed:'#f38ba8', brightGreen:'#a6e3a1', brightYellow:'#f9e2af', brightBlue:'#89b4fa',
        brightMagenta:'#cba6f7', brightCyan:'#94e2d5', brightWhite:'#ffffff',
      },
    });
    try { terminal.open(screen); } catch { screen.remove(); terminal.dispose(); return null; }
    activeTerminal = terminal;
    if (palette) terminal.options.theme = palette;
    log.classList.add('terminal-mirrored');
    const context = document.createElement('canvas').getContext('2d');
    if (context) context.font = '14px ' + fontFamily;
    function fit() {
      if (!screen.clientWidth || !screen.clientHeight) return;
      const cell = context?.measureText('M').width || 9;
      const columns = Math.max(12, Math.floor((screen.clientWidth - 18) / cell));
      const lines = Math.max(3, Math.floor(screen.clientHeight / 17));
      if (terminal.cols !== columns || terminal.rows !== lines) terminal.resize(columns, lines);
    }
    if (globalThis.ResizeObserver) new ResizeObserver(fit).observe(screen);
    else globalThis.addEventListener('resize', fit);
    fit();
    if (log.textContent) terminal.write(terminalText(log.textContent) + '\r\n');
    screen.addEventListener('dblclick', () => {
      if (!terminal.hasSelection()) input?.focus();
    });
    return {
      write(line) { terminal.write(terminalText(line) + '\x1b[0m\r\n'); },
      clear() { terminal.reset(); fit(); },
      fit,
    };
  }
  globalThis.MarianaTerminalTranscript = Object.freeze({mount, terminalText, setPalette});
})();
