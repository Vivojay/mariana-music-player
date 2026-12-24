# Testing Mariana

## Two-device controller checks

From a prepared source checkout, activate the project Python environment and run `node tools/check_controller.mjs --http`. This starts a loopback server on a temporary port. A simulated host approves two clients with separate grants, supplies lyric versions for a synthetic recording, then downgrades and revokes one client. The other must stay connected. The fixture never starts a relay or takes over a running player.

To exercise the actual Flow and Console pages, run `node tools/check_controller.mjs` with the project Playwright dependency and an installed Chromium browser. It uses fresh 390 and 1280 pixel browser contexts, blocks off-host page requests and interrupts one status read. Set `MARIANA_TEST_BROWSER` for a nonstandard browser path or `MARIANA_TEST_PYTHON` for a specific interpreter. The simulated phone viewport cannot establish performance on a physical device or on a public network.

Run `node --experimental-strip-types tools/benchmark_wave.mjs` with other CPU-intensive work paused. Compare equal checksums first, then review frame submission times, process CPU time, starting and ending resident memory, and peak resident memory. The canvas records drawing operations. Its measurements exclude actual GPU presentation.

## Command completion and paired picture regression checks

Run `npm test`, `npm run build`, `npm run rebuild:native` and `npm run test:e2e:dev` in a prepared checkout. On headless Linux run the last step under `xvfb-run -a`. Use the real command catalog for the Electron test. Check that Tab and click edit the field, Escape dismisses the list, and Enter sends `sleep status` exactly once.

The Electron test records the number of exact command payloads and unexpected writes. The prompt can ask xterm for its cursor position. A complete standalone cursor-position report such as `\x1b[3;1R` travels over the same channel as a command. The test excludes only that reply format. An extra carriage return, another command, a partial report or a report with text appended must still fail. The renderer test independently checks the single write before xterm processes any output.

Run `node --test tests/web_paired_flow.test.mjs` to check relative stylesheet assets in the shared Flow home view. The resized console must show its badge and title above the xterm screen without clipping or overlap.

With FFmpeg and FFprobe on PATH, run `python -m pytest -q tests/test_paired_picture_controls.py tests/test_studio_services.py tests/test_video_window_cache.py`. Exercise the two real video tests with a temporary directory reached through a symlink as well. The fixture resolves its own new directory, just as the app resolves its data directory. The cache must reject a linked root or linked ancestor supplied directly to it.

## Release procedure

The dev-7 [feature ledger](EIGHT_TASKS.md) separates the earlier Windows coverage run from the incremental controller tests. Run `node --test tests/*.test.mjs` for browser logic, waveform parity and reconnection behavior. See `tests/test_studio_services.py` for grant boundaries and `tests/test_voice_actions.py` for exact phrases and one-use confirmation.

For release coverage use a clean run on the exact candidate. Keep incremental measurements separate.

Install the locked development environment first:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
npm ci
```

## Deterministic gate

```powershell
python tools/check_version.py
python tools/verify_text_integrity.py
python tools/verify_docs.py
python -m compileall -q main.py mariana beta lyrics_provider recommendation_engine tools
python -m ruff check .
pyright
python -m pytest -q --cov --cov-branch --cov-report=json:coverage.json --cov-fail-under=90
python tools/coverage_gate.py coverage.json --minimum 95 --repository-minimum 90
python -m pip check
python -m pip_audit -r requirements.txt
npm audit --audit-level=high
npm run lint
npm test
npm run build
npm run rebuild:native
npm run test:e2e:dev
```

Targeted UX and media-management checks can be run with:

```powershell
python -m pytest -q tests/test_media_details.py tests/test_tool_setup.py tests/test_lyrics_ui.py
python -m pytest -q tests/test_command_catalog.py tests/test_cli_command_matrix.py `
  tests/test_hierarchical_queue_and_playlists.py tests/test_hierarchy_album_download_edges.py `
  tests/test_output_targets.py
python -m pytest -q tests/test_playback_status.py tests/test_desktop_control.py
npm test -- --run desktop/App.test.tsx desktop/MiniPlayerApp.test.tsx `
  desktop/MiniPlayerNowPlaying.test.tsx desktop/playbackProjection.test.ts `
  desktop/PlaybackStatusBar.test.tsx desktop/playbackSeek.test.ts `
  desktop/commandCatalog.test.ts desktop/TerminalSurface.test.tsx
```

These cover safe metadata-derived renames, stable library identity, tool-bundle
validation/progress, the non-recursive lyrics-window path, multiple terminal
views, directional output search, CLI/UI theme synchronization, sanitized
command-catalog projection, stale autocomplete rejection, ARIA active-option
state, deterministic keyboard navigation, non-executing selection, bound
playlist deletion/clearing, atomic lyrics-sidecar no-clobber behavior, and
privacy-safe destructive risk labels.

The Mini-player tests cover single-window snapshot consumption, close-to-hide,
least-privilege controls, safe unavailable states, Play/Pause/Previous/Next
intent selection, projected identity changes, finite progress, chapter/current
segment markers, preferred-region bounds, and suppression for live or
unknown-duration media. They also prove its progress surface has no seek
control. Main-window seek tests cover pointer geometry, finite target
validation, current-media binding, preferred-region clamping, stale response
handling, and authoritative projection reconciliation without terminal writes.

The playback projection slice additionally locks Python's complete serialized
schema-8 field sets and exercises finite, unknown-duration, live, and idle
source shapes against Electron's runtime allowlist. Desktop tests prove unknown
fields are dropped, private or malformed allowlisted values fail closed,
duplicate/older events cannot replace current state, and both the main window
and Mini-player retain only the last accepted projection without issuing a
control or PTY write.

Development Electron E2E verifies the real catalog boundary and non-executing
autocomplete selection, typed seek rejection without active media, one
Mini-player instance, its least-privilege preload, disabled controls without
eligible media, and close-to-hide behavior. Real-media pointer seeking and
packaged Mini-player lifecycle remain separate native/package acceptance gates.

On Windows, rebuilding `node-pty` requires the Visual Studio C++ build tools.
The development and packaged PTY tests may use a verified prebuilt binary, but
a native release build must still pass `npm run rebuild:native` on its CI
runner before signing.

Repository branch coverage must be at least 90%. Each module listed by
`tools/coverage_gate.py` must independently reach 95%; an aggregate package
percentage cannot hide a weak module.

## Mutation, live, and packaged gates

Mutmut runs on Linux because it does not support native Windows. The scheduled
reliability workflow exports `mutmut-cicd-stats.json`; the conservative killed
mutants divided by all non-skipped mutants must be at least 80%.

Public live probes run only with `MARIANA_LIVE_TESTS=1`. Credentialed AcoustID,
private-radio, remote-Icecast, and authenticated YouTube tests require explicit
test credentials and must never print them. Packaged Electron tests require
`MARIANA_PACKAGED_EXE` pointing at an unpacked signed candidate.

Fresh-data first-run package tests additionally accept
`MARIANA_TEST_FFMPEG_BIN` so an isolated data directory can use a verified
external FFmpeg/FFprobe/FFplay directory before managed release tools are
published. The real-process pytest and short soak scenarios use the same
variable when FFmpeg is not already on `PATH`:

```powershell
$env:MARIANA_PACKAGED_EXE = "$PWD\release\win-unpacked\Mariana.exe"
$env:MARIANA_TEST_FFMPEG_BIN = "C:\path\to\ffmpeg\bin"
npm run test:e2e:packaged
```

The live packaged YouTube-download case is opt-in. Use a media URL that the
test account is authorized to access, and explicitly name a browser profile
only when credentialed verification is intended:

```powershell
$env:MARIANA_LIVE_DOWNLOAD_URL = "https://www.youtube.com/watch?v=..."
$env:MARIANA_LIVE_BROWSER_PROFILE = "edge:Default"
npm run test:e2e:packaged
```

Omit `MARIANA_LIVE_BROWSER_PROFILE` for the credential-free probe. A YouTube
bot/login challenge is an external authentication requirement and must fail
with actionable terminal guidance rather than be reported as a successful
download. Set `MARIANA_LIVE_EXPECT_AUTH_CHALLENGE=1` only when deliberately
verifying that negative path; the test then requires the precise authentication
guidance and still rejects certificate or generic failures.

The packaged suite proves setup completes once, the same data directory does
not show the wizard on relaunch, interrupted setup resumes, and corrupt state
offers repair.

The media-tool setup suite additionally proves discovery-before-download,
default auto-selection, exact-executable/directory normalization, version
validation, trusted-host allowlisting, SHA-256 rejection, archive traversal
rejection, atomic activation, and non-interactive no-prompt behavior. A native
Windows acceptance run should execute:

```powershell
python -m mariana.tool_setup
python main.py
# In Mariana:
tools status
replaygain verify
replaygain scan changed
replaygain status
```

For a non-destructive rsgain check, hash and record the modification time of a
test media file, run a scan-only (`-s s`) analysis, and prove both values are
unchanged. Do not use tag-writing mode in Mariana acceptance tests.

## Native and endurance acceptance

Record operating system, architecture, audio device, tool versions, result,
and defect/external-outage classification for speaker output, device changes,
sleep/resume, rapid controls, network loss, library changes, radio failover,
lyrics, download, recommendations, ReplayGain, and Icecast broadcasting.

The release soak is:

```powershell
python -m tools.soak_test --seconds 28800 --broadcast --library-files 10000 `
  --ffmpeg-bin "C:\path\to\ffmpeg\bin"
```

It passes only with no orphan processes or running leases, intact SQLite state,
bounded queues/buffers, less than 64 MiB unexplained growth, and no accumulating
broadcast latency. Short CI soaks do not satisfy this gate.
