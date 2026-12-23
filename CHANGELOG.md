# Changelog

## Unreleased platform work

- Find now defaults to ascending index. Added sort flags, repeated query suggestions, a non-interactive CLI and Python client, and opt-in daily, weekly, trending and Home refreshes.
- Live Rooms now follow the FX rack and offer read-only track details with host-controlled visibility. The existing Flow and Console session supports public invitations with per-device approval.

- Strengthened the Electron command test to detect duplicate submissions and unexpected input while allowing xterm cursor-position replies.

- Restored desktop command suggestions for the expanded 257-entry catalog. Flow uses installed fonts and system fallbacks so it can open offline without requesting two missing files. Added regression checks for the 512-entry limit, Tab completion, Enter submission, console layout and paired video fixtures on macOS.

- Added bank navigation, alternating waveform reuse, Mixxx setup guards, browser reconnection on network recovery, per-artist averages, confirmed voice rack replacement and two paired reference endpoints.

- Added Pulse bank previews, pinned curves, MIDI input and effect comparisons to Flow.
- Shared waveform calculations across views and added background Mixxx prompt recovery.
- Bounded paired video retries and added recent listener and artist plays, collaboration totals, local voice previews and read-only audio reference services.
- Reconciled playback, configuration, installer and download behavior with the regression checks in [the Studio tracker](docs/EIGHT_TASKS.md).

Native and portable media forwarding, named listener workspaces, paired CLI completion and source/error display, recording advisories, artist wall articles, DJ beat-grid controls, catalog edition validation and unified release metadata. The Windows-tested crossfade and Strudel handoff fixes are included. [Features, evidence and outstanding releases](docs/MEDIA_PLATFORM_PLAN.md)

## Unreleased

- Added the terminal command workspace, layered tone procedures, sound-design rack and wavetable exports, listener profiles and guided setup, seek-aware video caching and portable release kits. [Features and verification](docs/STUDIO_WORKBENCH.md)

- Hardened opt-in Discord Rich Presence with automatic recovery after Discord
  Desktop starts or restarts, bounded non-blocking shutdown, dormant permanent
  configuration failures, sanitized status text, and single-republish refresh.
- Added Mariana's public Discord Application ID to release-controlled
  configuration and release preflight validation; no Discord secret, token,
  OAuth credential, or account credential is used or stored.

## 0.7.0-dev.6 - Release candidate

- Added canonical safe playback-status projection across CLI and Electron,
  improved `now`/`progress` output, and added a read-only desktop status bar
  with finite, live, unknown-duration, queue, and failure states.
- Added online search-to-queue commands and standardized command-scoped
  `y`/`yes`/`--yes` confirmation bypasses without changing playback authority.
- Added conservative indexed-library local-copy matching, the
  `media local-match` command, and a one-time terminal-only availability hint;
  matching never substitutes playback or exposes paths to remote surfaces.
- Modernized categorized command help and kept tracked scratchpad and legacy
  line-ending handling consistent with repository hygiene rules.
- Added CodeQL, dependency review, actionlint, zizmor, OpenSSF Scorecard, and
  Dependabot workflow hardening with minimal permissions and public-repository
  sustainable tooling.
- Stabilized the lossy MP3 broadcast frequency assertion using a
  codec-appropriate cross-platform tolerance while retaining strict decodability
  and expected-program checks.

## 0.7.0-dev.5 - Release candidate

- Added opt-in Discord Rich Presence with `off`, `app`, `track`, and `session`
  privacy modes, sanitized playback projections, throttled local RPC updates,
  and best-effort shutdown clearing isolated from playback.
- Added human-friendly seek units, percentages, start/end aliases, four-field
  day clocks, labeled durations, relative clamping, and safe end margins;
  tightened fade command validation while preserving every legacy form.
- Centralized extractor-page detection on yt-dlp's installed dedicated
  extractor registry, hardened extractor-backed playback and downloads, and
  restored the `dl-ml` compatibility alias.
- Preserved sanitized title, source, and URI metadata for favorite and blocked
  media so preference listings remain useful after restart or legacy repair.
- Closed exited Electron terminal views cleanly while preserving intentional
  restart behavior, and retained selected-text Ctrl+C semantics.
- Corrected auto-next navigation to follow the authoritative active queue.
- Added permanent architecture/project-state documentation and the Mariana
  product roadmap without incorporating the author's private scratchpad.
- Restored the independent 90% repository branch-coverage gate with meaningful
  seek parser contract tests; critical modules remain independently gated at
  95% branch coverage.

- Recovered empty, malformed, or partially written user statistics before
  startup, retained invalid files for diagnosis, and made future YAML saves
  atomic with bounded handling for transient Windows file locks.
- Removed audited dead snapshots, expired URL/credential samples, stale
  source-tree runtime state, duplicate release outputs, and unused font weights;
  added a safe workspace cleaner plus CI enforcement against generated,
  private, oversized, or retired tracked artifacts.

## 0.7.0-dev.4

- Added persistent eight-level queue groups, atomic album/playlist nodes,
  deterministic sequential/shuffle/priority/artist-fair/smart/custom ordering,
  cursor-safe mutations, and structural undo/redo.
- Added versioned playlist CRUD, nested snapshot composition, M3U/M3U8 import
  and export, and explicit YouTube-playlist snapshot imports.
- Added release-specific local/MusicBrainz album discovery, multidisc selectors,
  conservative local matching, verified canonical YouTube fallback, album
  playback/queueing, and playlist snapshots.
- Replaced loose audio downloads with persistent current-track and explicit
  `--album` jobs supporting progress, pause, resume, cancel, safe naming, and
  restart recovery.
- Added an explicit 90% repository branch gate alongside independent 95%
  critical-module branch gates; the queue/album/download closure suite verifies
  migration, rollback, tree invariants, ambiguity, cancellation, and CLI errors.
- Added track-seeded station sessions with progressive ten-track-ahead discovery,
  safe cancellation, persisted paused restoration, and YouTube chapter awareness
  in both the terminal prompt and desktop status UI.
- Updated packaged download acceptance to validate the persistent job prompt,
  status lifecycle, and same-PTY guarantee used by the transactional downloader.
- Kept the terminal theme and title controls visible on macOS by reserving space
  for native traffic lights instead of Windows caption buttons.

## 0.7.0-dev.3

- Added synchronized startup progress bars, a richer two-line playback prompt,
  compact `help` aliases, persisted autoplay, CLI-controlled terminal themes,
  media inspection/identification commands, and safe metadata-derived renames.
- Added multiple searchable terminal views backed by one authoritative PTY;
  closing, opening, or clearing a view never starts a second player process.
- Made shutdown concurrent and bounded, and removed packaged subprocess paths
  that could relaunch the complete application instead of the intended helper.
- Expanded first-run provisioning to checksum-verified FFmpeg, FFprobe, FFplay,
  Chromaprint, rsgain, and Deno downloads with byte and percentage progress.
- Fixed packaged `download-yv` and `download-ya` commands so confirmed
  downloads run as tracked background jobs in the current Mariana session
  instead of relaunching the packaged backend as a second REPL.
- YouTube downloads now pass Mariana's configured FFmpeg directory to yt-dlp
  and report completion or configuration failures in the originating session.
- YouTube download commands validate URL structure locally instead of making a
  redundant extraction request before confirmation.
- Added automatic operating-system default-output following. Windows uses Core
  Audio endpoint identity, prefers WASAPI, and safely reopens the bounded PCM
  stream after Bluetooth/default-speaker changes without restarting playback.
- Added `autonext` as the explicit alias for persisted sequential playback;
  disabling it now discards prefetch and stops both queue and library playback
  exactly at the current item's end.
- Fresh persistent queues now mirror the full indexed library in order, retain
  custom edits across scans, and can be deliberately restored with
  `queue reset`. Direct local playback now retains the queue's stable identity,
  and natural completion keeps an exact end-position snapshot when auto-next
  is disabled.

## 0.7.0-dev.2

- Replaced legacy playback integrations with a supervised FFmpeg PCM platform.
- Added persistent queueing, incremental library profiling, open fingerprint
  identification, lyrics resolution, radio health, and recommendations.
- Added the React/Electron PTY shell, sleep timers, managed tools, and safe OTA
  coordination.
- Added non-destructive ReplayGain 2 support and secure Icecast broadcasting.
- Added independent critical-module branch gates, static typing, mutation
  testing, text/document integrity checks, expanded fault injection, and native
  release verification.
- Semantically integrated the June 2022 testing snapshot: restored its safe
  aliases, advanced searches, history, managed-download root, preferences,
  local lyric editing, and contextual related recommendations while explicitly
  retiring RPAN, expired hard-coded shortcuts, and obsolete runtime code.
- Replaced first-run configuration flags with atomic resumable setup state and
  a stale-aware process lock. Added safe repair/restart/optional-sample recovery.
- Added persistent favorite/neutral/blocked preferences and confirmation-based,
  trash-only removal for indexed local media with crash reconciliation.

This is a development version. The deterministic 90% repository and 95%
critical-module coverage gates now pass. Stable `0.7.0` remains blocked on the
documented mutation, native, credentialed, signing/OTA, and eight-hour soak
gates.
