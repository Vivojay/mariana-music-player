# Mariana Studio preview

This page describes the original preview at `186475f`. The old installer steps apply only to that preview. See the [eight-task review](EIGHT_TASKS.md) for the combined Studio and Phase 2 changes, remaining work and release checks.

This preview is a separate child of `5507ed9bc5533ad2c5d4b0ccb64362ec794c513f` from `integrate/dev-7-20261218`. Continue to use [the two-PC integration plan](DEV_7_INTEGRATION.md). The central target is `origin/dev-7`. The preview installer has no publish, merge or reset command. The integration commit passed the previous 92 focused Windows tests, Ruff and Pyright. All three jobs in [Actions run 50269570213](https://github.com/Vivojay/mariana-music-player/actions/runs/50269570213) failed at the full Python test and coverage step. Inspect each new summary before attributing this to a specific test or threshold. Keep the existing CI gates.

## First run and recovery

Save `Mariana-Studio-Preview.pyz` in Downloads or the personal PC's D drive download folder. The Python archive contains the reviewed source diff, this guide and an incremental Git bundle. Use Python 3.12 with `-I`. The archive writes Unix milliseconds and plays a rising or falling tone when the console permits. Run the same command again to reuse a verified preview. No active virtual environment, current directory or checked-out branch is assumed. You still need Git, a recognized Mariana origin, and Python.

| Switch | Effect |
| --- | --- |
| `--audit` | Inspect local refs, linked worktrees, repairs and candidate patches. Save a private report under the user's Mariana-Reviews folder. No cleanup. |
| `--preview` | Import the one-child bundle into a detached sibling worktree. If the exact parent is missing, fetch just that SHA from the official GitHub URL. Leave existing worktrees and branches in place. |
| `--launch` | Prepare or reuse the preview, install its own npm dependencies if needed, run the desktop type check and start Electron with the original checkout's Python and separate Studio user data. Close any older player first. Requires working Node/npm and the Mariana virtual environment. |
| `--quarantine` | Run the audit and move only confirmed external downloads to Mariana-Patch-Archive next to the originals. A copy is hashed before the original is removed. Each archive folder has a restore.json receipt. To restore, copy the archived file to the recorded original path if vacant. |
| `--repo`, `--downloads` | Supply absolute overrides if the usual checkouts or download folders differ. Additional download folders may be specified repeatedly. |

The audit looks at the supplied checkout and Mariana-prefixed downloads in the known folders. It checks local Git history against the integration parent, falling back to local HEAD for a report-only audit if necessary. It does not contact a remote for fresh branch status. An ancestor result confirms history inclusion, not that each change survived every merge. Check uncommitted edits, stashes and work in separate clones on each PC before promotion. A personal and a family machine can have different histories.

The tool recognizes exact copies of the CI, Repair v2, Lint v3 and Tests archives by SHA-256 and checks that their corresponding commits are present. For .patch and .diff files it uses an isolated Git index and requires reverse checking plus replay to the same tree while forward-only application fails. Uncertain files, large files, backups, bundles, files inside Git checkouts and files with multiple links stay in place. A missing artifact proves nothing. Keep restore receipts local. The JSON report may include private filenames.

## Eight work items

### 1. Pulse, effects and plugin coverage

In Electron open **Pulse** for the envelope editor or **Studio** for the live rack. Previous and next bank controls, selection by lane or pair, paired pad grids, preset search, a per-slot editor and undo support switching without enabling audio. Randomize replaces every pad on the selected lanes. Hybridize keeps odd positions and replaces even positions. Save custom racks before experimentation. Console examples include `fx pulse banks`, `fx pulse bank 4 time`, `fx pulse undo-bank`, `fx pulse volume 29` and `fx pulse on`.

| Bank numbers | Layout source | Work remaining |
| --- | --- | --- |
| 1–4 | Default, Flanging, Juggling Science and Momentary from the supplied pad screenshots. Flanging has eight named time slots plus neutral spare pads. | Compare each nonempty pad against reference audio. The names and ordering do not establish the curves or mix settings. For Flanging try a 50% time mix and select pad 1 to blend dry audio with a short moving delay. |
| 5–9 | Patterns, Pitch shifter, Repeater, Stutter and Turntablist have Mariana interpretations under the visible menu names. | Verify both pad grids against the corresponding reference and replace differences. |
| 10–15 | Six Mariana banks, 36 time and 36 volume slots each. The assignable library expands from 132 to 216 choices per lane. | Check timing at multiple BPM values on hardware. Existing custom pads load on startup. Save a rack before replacing its pads. |

Each of the 15 layouts has 36 addresses per lane. Slots are reused across layouts. [Image-Line's manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/plugins/Gross%20Beat.htm) describes the original effect. These are original Mariana envelopes. No Image-Line plugin binaries or preset data ship here.

The original Studio preview read 32 controls and 70 recipes. The [current effects rack](STUDIO_FX_NEXT.md) reads 54 controls and 89 recipes. Standalone Pulse supports both pad grids and saves the rack in the browser profile. It supports layer selection, ranges, selectable tuning values, add, replace, bypass, reorder, remove, save and load. The host also exposes plugin listing and microphone monitor controls. The current desktop exposes installation and offline render forms. Remaining work includes hardware validation, live parameter and latency reporting for external DSP, a versioned FL Studio instrument and effect inventory, independent DSP or licensed host integration for missing processors, automation, MIDI mapping, audio comparison tests and standalone portable Flow parity. The standalone browser player has its own engine.

### 2. Patch and checkout review

Run the audit on **each** PC. Compare reports with the expansion, fix, rescue and other captures in the integration plan. Only archive the verified items when ready. Leave old installers, unknown archives, pending diffs, unpushed history and backups intact. This preview cannot verify a PC until its report is available.

### 3. Waveform performance

The [current waveform tests](WAVE_NEXT.md) cover viewport batches, signed stereo deck analysis, cached redraws and partial painting.

The Electron waveform uses a single bounded WebAssembly page for contiguous byte-peak ranges of 32 or more samples. Narrow ranges and unsupported platforms use JavaScript. It reuses column results when only the playhead changes. The renderer permits WebAssembly compilation while retaining the restriction on general JavaScript string evaluation. Keep exact parity tests and profile redraw latency, battery use and audio underruns on both PCs before broadening use. There is no assumption of a hardware-independent gain.

### 4. Mixxx

Use `dj mixxx setup` to start or attach to Mariana Decks, `dj mixxx jobs` for progress and `dj mixxx external` for external Mixxx. The host still approves installation choices. The slow install or setup then runs on a worker. When a source change or MIDI step needs a decision, use `dj mixxx continue` at the host terminal. The optional `dj mixxx external foreground` recovery path remains interactive. See [Mixxx setup and controls](MIXXX_NEXT.md). The native terminal starts standalone discovery in the background. Late deck control replies finish on a worker. Studio shows deck state, active hotcue jumps, master and headphone controls, FX mix and routing on host and paired Flow where supported. Use Refresh after a long setup or while a control has focus. Native Decks support depends on the installed platform and bridge. Validate on real hardware. The UI does not stream a third-party window or expose local deck paths.

### 5. Origin-aware pictures

Open `web session flow`, pair with library access and grant session plus output sharing on a trusted host using `web approve share`. Run `video open` in the paired console or use **Show current video here**. The paired session receives only generated silent MP4 windows tied to that playback occurrence. Audio stays on the host. Pause, seek and playback speed follow the host clock. `video close` closes the corresponding presentation. A direct terminal request uses the existing native window. Revocation clears the browser view. A slow browser can lag by a polling interval or a window load. Supported finite provider recordings use the same window transport. Expand [Captions, picture and timing](PAIRED_NEXT.md) to choose a local or provider caption, adjust synchronization or filter the browser image. Live streams, browser-side audio and cross-browser timing checks remain open.

### 6. Listening XP

`streams xp` and `streams artists` read actual decoded listening time, including history already present in this profile. One complete minute earns one XP. Each credited artist earns the full duration once per track, even if listed twice. Local name-only matches stay local. Studio shows the top 50 artists for this profile. Unidentified tracks still count toward the listener.

`streams export-xp` writes an opt-in local snapshot with a random stable profile key, MusicBrainz artist IDs and whole seconds. It excludes track titles and paths. The keys and listening totals may still be sensitive. Import trusted snapshots with tools/artist_totals.py using an absolute --database path and snapshot filenames. Reimporting the same or an older snapshot cannot increase the same contributor's credit twice.

For an optional shared instance, serve tools.artist_service:application via WSGI behind a trusted HTTPS proxy with request size, time and rate limits. Set MARIANA_XP_DATABASE to a private SQLite path and MARIANA_XP_KEYS to comma-separated SHA-256 hex digests of separately issued high-entropy contributor tokens. Each contributor needs their own token, with 32–128 ASCII letters and digits. Use one profile per token. Set MARIANA_XP_ORIGIN to the HTTPS origin and MARIANA_XP_TOKEN on that contributor's host. The standalone host command `streams share-xp confirm` sends one snapshot. Browser sessions cannot trigger that upload. There is no background upload. The service uses the authenticated contributor identity, rejects a client-supplied profile and keeps the highest cumulative count per contributor and artist. The authenticated GET /v1/artists/{artist-uuid} returns aggregated seconds and XP. Do not combine offline snapshots and API credits from the same contributor in the same database.

For devices with independent histories, see [optional play sync](XP_NEXT.md#sharing-independent-device-histories). The server must enable `MARIANA_XP_PLAY_OWNERS` for the contributor. Use `streams preview-plays` locally, `streams share-plays confirm` for an explicit upload and `streams shared-xp` for combined hours and XP. Play sync sends opaque play identifiers, durations and artist IDs. Keep aggregate and play histories separate. `streams withdraw-xp confirm` removes all shared records for the owner in either mode.

Public use still requires deployment, account provisioning, device validation, retention and deletion policies, abuse controls, corrected metadata, artist disputes and audience threshold review. Client-reported time is unsuitable for payouts or competitive ranking. No public totals service has been deployed by this update.

### 7. Voice and YouTube

Host **Voice & sign-in** supports a seven-second request with Vosk, Whisper or Canary. Use `speech models` to check configuration and `speech actions chapter` to filter the 180 approved phrases. Try `speech preview go to chapter seven` without a microphone, or `speech listen vosk --temporary` for a short take without a saved recording. Review, then confirm or cancel the proposed command within 30 seconds. A playback change invalidates it. See [Voice setup and external YouTube Music playback](VOICE_NEXT.md) for consent, local recording choices, timing and Android handoff.

YouTube uses the existing visible browser sign-in and explicitly configured browser fallback. This preview has no background cookie copying or headless sign-in. Android needs a separately reviewed system-browser authorization flow and release-device testing. No browser sign-in or voice capture is granted by opening Studio.

### 8. Paired APIs

For all 28 Studio and picture routes including the 21 v1 adapters, use [the current contract](EIGHT_TASKS.md#8-service-apis) and [the paired inspector](PAIRED_NEXT.md). The original preview exposed the following subset.

| POST endpoint | Request body and response |
| --- | --- |
| /api/studio-fx | Empty JSON object. Returns rack layers, choices, units, ranges and preset groups. |
| /api/studio-pulse | Empty JSON object. Returns bank names, pad labels, enablement and knobs. |
| /api/studio-decks | Empty JSON object. Returns bounded numeric and state fields plus setup status. |
| /api/studio-xp | Empty JSON object. Returns this profile's listening summary and artist leaders. |
| /api/video-window | Empty JSON object for timing, caption choices, picture options and the current ticket. Return only that ticket in the ticket field for current silent MP4 bytes. |

These loopback routes require the existing paired bearer, same origin, library sharing and trusted output. The server rechecks approval after producing the result. Changes still use the normal reviewed command flow. Unknown SDK calls, secrets, microphone recordings, file paths and provider playback URLs are outside these APIs. Expand using specific adapters and documented field and permission tests.
