# Local feature completion ledger

This is a delivery plan for the uncommitted work on `feature/homepage-discovery`.
The starting revision is `ed2c250387b10068c24ed2544c87d95e73f1a694`.
Existing source, tests, and runtime files are preserved. No commit, publication,
release, external service deployment, or checkpoint change is authorized here.

## Evidence scale

- **0**: no implementation.
- **1**: documented design or accurately labelled external link only.
- **2**: implemented foundation, not connected end to end.
- **3**: connected feature with substantial remaining behavior or acceptance work.
- **4**: implemented and substantially tested; named native, provider, or packaged
  acceptance remains.
- **5**: the agreed feature and its applicable acceptance checks are complete.

These are readiness grades, not percentages, test coverage, or estimates of work.
Code present in the working tree is not a shipped feature. Earlier passing tests
do not certify changes made after those tests ran.

## Execution order and ownership

1. Check combined Python/desktop health and preserve the shared baseline.
2. Connect tagging to established commands, stable identities, and result tables.
3. Connect synchronized lyrics to authoritative playback position and a typed,
   accessible desktop view; preserve existing plain-lyrics behavior.
4. Implement strict local recipe recording/inspection/replay boundaries, then
   connect only operations the existing playback authority can actually restore.
5. Validate integrated changes, reconcile documentation, and record actual
   results. Do not claim real-device or credentialed-provider acceptance from
   mocks, synthetic input, or component tests.
6. Continue isolated follow-up slices only when their prerequisites are met.

Tagging, lyrics, and recipe modules are independent implementation batches.
Shared command routing, desktop contracts, and integration are edited centrally.

## Complete inventory and remaining gates

| Lane | Starting grade | Completion work / acceptance gate |
| --- | --- | --- |
| Startup Home, visibility and settings | 4 | Native first boot, restart, offline, narrow geometry and packaged acceptance. |
| Artwork extraction, cache and viewing | 4 | Real embedded/provider/viewer acceptance; unsupported artwork stays a placeholder. |
| Bandcamp culture and release images | 3 | Current provider/reuse acceptance; no unrestricted-image assumption. |
| Release edition/candidate selection | 4 | Live provider and exact-edition acceptance. |
| Ranked charts | 1 | Validate official endpoint, territory/date/rank/attribution and reuse terms before enabling an adapter. |
| Performance catalogues and wider culture | 1 | Verify official identities and permitted metadata access; external links remain clearly labelled. |
| Shared seeking, chapters and precision hover | 4 | Combined desktop regression and native zoom/geometry acceptance. |
| Video overlays and idle fading | 4 | Native pointer/focus/fullscreen acceptance. |
| Mini-player video and downloads | 3 | Real provider, tray, resizing, source-change and download-progress acceptance. |
| Video buffering, caching and synchronization | 3 | Combined cache regressions; native sustained playback, rate changes and cleanup. |
| Captions and audio/video offset | 4 | Local embedded/sidecar track selection, ordered language preferences and per-media visibility/timing persistence implemented; native extraction tested. Online subtitle services, OCR and packaged UI acceptance remain separate work. |
| Timestamped video-frame previews | 0 | Explicitly deferred; unrelated artwork must never masquerade as a frame. |
| Equalizer and presets | 4 | Revalidate combined state; physical audible/output-device and packaged acceptance. |
| Output-device recovery | 3 | Repeated physical Bluetooth/default-device changes. |
| Gain, loop, crossfade and reset controls | 4 | Combined playback and transition regression. |
| Resume offers | 3 | Native restart and same-media occurrence acceptance. |
| Structured diagnostics | 4 | Combined privacy and lifecycle regression. |
| Invocation-time song identification | 4 | Credentialed recognition and real programme capture; do not identify an entire mix from one window. |
| Stem monitoring | 3 | Real optional model, performance, output and source-transition acceptance. |
| Synchronized lyrics | 2 | Connect existing parser to playback, commands and desktop without a second playback clock. |
| Local interaction capture and hotspots | 4 | Combined overflow/persistence/privacy and visible native overlay acceptance. |
| Online metadata and current downloads | 4 | Real finite provider/download acceptance; preserve live/private-source refusals. |
| Detected formats, sizes, ratings and active rows | 4 | Shared listing regressions and documentation consistency. |
| Scoped search and contextual navigation | 4 | Combined collection and stale-selection regression. |
| Collection transfer | 4 | Atomicity, revision, blocked-media and persistence regression. |
| Playlist history, albums and nested queue editing | 4 | Combined revision/restart acceptance and real provider album downloads. |
| Tags and reusable tag groups | 2 | Connect storage to commands, durable targets and ordinary result tables. |
| Additional podcasts and LibriVox | 3 | Official-provider acceptance and resumed/book download flows. |
| Strudel project editor and rendered playback | 3 | Real pattern/runtime acceptance; bounded renders are not continuous live coding. |
| Focus companion | 2 | Requires a separately approved configured service; current cloud scaffold is not paired-LAN trust. |
| Occasions and regional greetings | 4 | Combined calendar, first-run latency and native banner acceptance. |
| Startup and Mini-player latency | 3 | Fresh cold/warm real-launch timings, not just component-test timings. |
| Theme menu, shortcuts and responsive shell | 4 | Combined regression and native keyboard/pointer/display acceptance. |
| Help and architecture documentation | 3 | Reconcile implementation, examples, typed controls and signal path. |
| Storage migrations and packaging | 3 | Preserve explicit old preferences; fresh/upgrade/package acceptance. |
| Paired-desktop trust and private sharing | 1 | Disabled-by-default listener, verified TLS pairing, per-device permissions and two-device acceptance. |
| Creator listings, chat and buffered capture | 1 | Trust first; explicit capture/archive consent, moderation, retention, real-device synchronization. |
| Session recipes | 1 | Strict format, recorder, inspector, supported replay, explicit unavailable-source and overlap behavior. |

## Non-substitutable acceptance

No paid provider access or mandatory cloud service is introduced. No existing
security boundary is weakened to make an integration appear complete. Physical
audio/video devices, a second paired desktop, provider credentials, image/feed
reuse permission, and packaged acceptance require their own evidence. A missing
prerequisite is recorded as a limitation, not replaced with a mock success.

## Current validation

Read the dated entries below in order. Starting grades in the inventory describe
the initial audit, not current completion percentages. In particular, tags and
synchronized lyrics are now connected end to end, and session/paired-desktop
foundations are implemented; their remaining acceptance must still be explicit.

## Core ownership and recovery batch — 2026-09-12

The following changes supersede the older unfinished ownership/recovery entries.
They are local working-tree changes, not a published release:

- Stem separation now uses a verified owned input copy and byte-bound version-three
  manifests. Native filesystem leases protect results, monitoring, retiring
  decoders and exports across processes. Reservations and bounded traversal guard
  pruning, cleanup and separator output discovery. Legacy unowned caches remain
  untouched; real optional-model execution and audible quality are not certified.
- Version-three session recipes capture and restore supported two-source
  equal-power mixes through the existing controller. Frozen gains survive
  promotion/checkpoints. Preparation, commit, cancellation and retirement are
  identity/generation-bound. Actual decoded PCM tests cover split-block handoff,
  unequal input availability, pause/resume and strict incomplete-capture behavior.
  This does not add arbitrary mixing, generic online-provider replay or sample-exact
  timing guarantees. See [the implemented boundaries](SESSION_RECIPES.md).
- Output selection no longer confuses similarly named devices. Per-operation
  ownership prevents delayed device queries, retries, Stop and decoder failures
  from replacing newer playback, including a newer session of the same media.
  The user reported smooth speaker/Bluetooth transitions while playing, paused
  and stopped. This is a first physical check, not exhaustive driver acceptance;
  the last delayed-failure guard was added after their possible launch.
- Installed-tool verification uses at most three workers with unchanged validation
  and deadlines. Five paired measurements reduced this stage's median from
  1815.81 ms to 839.28 ms (53.8%). Isolated Mini first/reopen timings were 65–111 ms.
  Variable backend startup samples are not presented as an end-to-end improvement.
  See [measurement scope](STARTUP_VALIDATION.md).
- Corrupt Focus state opens a playback-locked shell with a persistent recovery
  notice. Missing audio tools do not block recovery startup. Strict saved-state
  validation, a sticky presence guard and explicit active-backup recheck prevent
  silent unlock. Runtime save failure schedules output stop outside the state
  lock; safe stop remains available. No backup-free authenticated reset is supplied.
  See [recovery procedure and limits](FOCUS_MODE.md#saved-state-recovery).

Final integrated verification for this batch:

- **4,158 Python tests passed, 8 skipped in 369.85 seconds.** The skipped cases
  require opt-in live services, an available native fingerprint tool, or a
  supported symlink environment. They are not counted as successful acceptance.
- Statement-plus-branch coverage is **93.56%** against the unchanged 90% gate.
  Repository branches are **10,352 / 11,492 = 90.08%** against the separate 90%
  requirement. All **24 critical modules** meet their unchanged 95% branch gate;
  playback covers **554 / 578 = 95.85%**.
- Hashes and modification times of **292 source/configuration/test files** were
  unchanged across that full run. An earlier diagnostic run overlapped edits and
  is not used as certification. No threshold, scope, or exclusion was relaxed.
- **379 desktop tests across 42 files passed** in the final rerun. Python
  compilation, Ruff, configured Pyright, both desktop TypeScript checks and
  desktop lint passed. Configured Pyright covers its established module scope;
  this does not claim the legacy command composition root is fully type-clean.
- Repository, text-integrity, documentation-link and diff checks passed. The
  protected document was excluded before any text or documentation inspection.
- The native recovery test passed with restart, 760×520 / 1280×820 / 1920×1080
  geometry and renderer zoom 100% / 125% / 150%, plus an isolated production
  renderer build. This is not physical DPI or packaged acceptance.

Additional regression work protects stale queue occurrences, missing or
unverified library entries, safe command refusals, settings rollback, current
artwork ownership, bounded caption/video caches, source fingerprint validation,
stem leases and strict two-source recipe admission. These are behavioral tests,
not a mutation-score campaign.

The local automated gates are green; optional real-model stem execution,
audible recipe continuity, repeated physical output changes and packaged
acceptance remain explicit follow-up checks. This batch does not complete all
deferred discovery/community milestones. All changes remain uncommitted on the
existing branch, with prior work preserved.

## Integrated follow-up — 2026-09-12

The wider development plan is **not complete**. No commit, push, PR, merge,
release or checkpoint change has occurred. All intended work remains on the
existing branch for local review.

Additional connected behavior and corrections:

- Provider-supplied SRT/WebVTT alternatives now appear in the existing caption
  selector. Opening video does not fetch them; selecting a track explicitly
  retrieves it through the bounded public-network boundary. Private transport
  references remain session-local. Uploaded and provider-generated tracks are
  distinguished. Cancellation or deadline expiry during connection setup is
  checked again before sending an HTTP request. System DNS itself is not a
  hard-cancellable operation. The focused follow-up passed 152 tests.
- Caption-worker startup failure now discards only the pending work, preserves
  existing captions and their visibility/timing, and permits an explicit retry.
  Automatic video preparation remains independent of caption startup. Shutdown
  never joins an unstarted worker. The focused caption/container suite passed
  98 tests using the installed FFmpeg/FFprobe runtime.
- Actual disjoint browser video-buffer intervals are displayed in the main and
  Mini-player timelines. One native FFmpeg/Electron acceptance scenario passed
  in 45.4 seconds, covering actual intervals, signed audio/video offsets,
  windowed/fullscreen geometry at 760×520, 1280×820 and 1920×1080 and renderer
  zoom 100%, 125% and 150%. Physical monitor scaling is separate evidence.
- Stem jobs now have generation-bound cancellation, admission and publication,
  bounded shutdown, and safe retry after worker submission failure. Export
  stages complete files before no-clobber activation. Active result-cache leases
  and byte-level binding of the source file are still unfinished; request-metadata
  copies must not be mistaken for immutable audio-file snapshots.
- Read-only rating inspection no longer persists media references. Legacy online
  favourite commands now enforce durable identity on additions. Existing invalid
  favourites can be removed by stable ID without retaining refreshed transient
  URLs. Existing unindexed-local CLI behavior remains compatible; desktop and
  rating setters retain their prior indexed-local policy. The combined focused
  preference/navigation run passed 158 tests.
- Playlist imports enforce 8 MiB input, 5,000 entries and 64 KiB per line, accept
  UTF-8 with optional BOM, and reject malformed input before database mutation.
  Provider classification checks the original URL authority, so lookalike and
  encoded-authority URLs cannot acquire a YouTube identity. Existing generic
  URL references remain verbatim local data, not safe sharing manifests. The
  import/playlist/output regression run passed 147 tests.
- Playback request ownership now covers late resolution, decoder startup,
  output opening, resource retirement and metadata publication. Stale work
  cannot overwrite a newer paused track or reopen output after the request was
  stopped. Failed decoder startup retires its acquired resources. The complete
  deterministic state-machine file passed 83 tests. Active-media observers now
  recheck ownership individually, so a callback cannot make later observers
  restore old media or clear a replacement. Promotion records its automatic play
  event before notifying observers, preserving committed event order. All three
  publication regressions failed before the fix; the final state-machine/event
  run passed 88 tests. The preceding broader output/decoder/supervisor run passed
  107 tests.
- Paired trust/transport rejection coverage now includes corrupted or deleted
  trust, tampered client state, stale approvals, bounded framing and receive
  deadlines. Real loopback TLS tests reject malformed requests without consuming
  invitations or blocking later valid pairing. The combined suite passed 188
  tests, including 44 new boundary cases; this is not two-desktop acceptance.
- Additional CLI consent, persistence and routing regressions exercise stem
  preparation/export/clear, focus setup/unlock, and saved Strudel projects.
  The combined local control run passed 126 tests without contacting a provider
  or changing a physical audio device.
- LibriVox detail responses now have to match the requested project before caching;
  malformed optional collections and URLs cannot abort the whole result set. The
  service/CLI suite passed 87 tests, including 71 new boundary cases.
- Recipe-worker startup failure now returns a safe error before recording/replay
  authority changes. No unstarted worker is retained or joined, and an explicit
  retry remains possible. The recipe suite passed 168 tests, including 43 new
  validation, budget, cancellation and lifecycle cases. Atomic overlap remains
  unavailable; this does not change the recipe format.
- Typed presentation-control regressions cover exact caption/A/V-offset routing,
  malformed/stale requests, sanitized errors, and replay ownership without audio
  or terminal mutations. The focused combined run passed 132 tests with one
  environment skip for FFmpeg not being on that command's PATH; native caption
  extraction has separate passing evidence above.
- Focus verification now rejects redirects through a dedicated local request
  handler, caps response bodies at 64 KiB, and rechecks pairing/code/approval
  deadlines after network replies. It does not change provider HTTPS or provision
  a cloud service. The focused suite passed 82 tests, including 53 new cases.
  [Corrupt saved-state recovery](FOCUS_MODE.md#saved-state-recovery)
  was unresolved at this earlier checkpoint. The later recovery implementation
  and its explicit limitations supersede that historical status.

The final combined Python snapshot including these safety fixes passed
**3,560 tests**, with **eight skips**, in 353.26 seconds. Combined coverage passed
its 90% gate at **91.91%**. Every configured critical-module branch gate passed,
including playback at **95.4%** and playlists at **95.3%**, but repository branch
coverage was **87.3%** against a 90% minimum. Therefore this is **not a fully green
gate result**. The eight skips were five opt-in live probes, two native-fpcalc
checks because that tool is absent, and one unavailable Windows symlink check.
Earlier snapshots had 3,034 passes / 85.3% repository branch coverage, 3,252 /
86.4%, and 3,309 / 86.6%. No threshold, mutation scope, or exclusion was changed.
The mutation campaign and Scheduled reliability workflow were not run.

The refreshed desktop unit suite passed **375 tests across 41 files** in
26.95 seconds with the result cache disabled. Both no-output TypeScript
configurations and full desktop lint passed. Python compilation, Ruff, configured
Pyright, repository hygiene, protected-file-filtered text/documentation checks
(484 text files), and diff checks passed. These are not packaged, physical-audio
or two-device acceptance claims. The normal application window and pre-existing
runtime files were preserved. Nothing was staged, committed or published.

The following boundaries are updated by the subsequent core-lifecycle batch:

| Boundary | Current status |
| --- | --- |
| Focus saved-state recovery | Implemented as a playback-locked shell with explicit active-backup recheck, strict input validation and persistent recovery notice. Missing-tool startup and native relaunch/geometry verified. No authenticated reset without an active backup is provided. See [recovery limits](FOCUS_MODE.md#saved-state-recovery). |
| Atomic session crossfade restoration | Version-three capture/restoration is connected to the authoritative controller. Real decoded PCM tests cover all-or-neither consumption, block-boundary handoff and frozen gains. Native audible timing remains acceptance. See [session recipes](SESSION_RECIPES.md). |
| Stem source/cache ownership | Verified owned source bytes, version-three cache manifests, native cross-process leases and monitor/export lifetime pins implemented. Real optional model and audible acceptance remain. See [stem ownership](STEM_MONITORING.md). |
| Private recipient sharing and owned-file transfer | Paired read-only trust is connected; sharing manifests, recipient permissions, safe transfers and two-device acceptance are not implemented. |
| Creator listings, session chat and capture | Not implemented. Requires the paired permission boundary plus actual camera/microphone, buffering and lifecycle acceptance. |
| Archives and external forwarding | Not implemented. Separate recording consent, quotas and destination authorization remain mandatory. |
| Wider discovery and charts | Existing supported cards/actions remain; additional integrations require verified endpoint and reuse/attribution policy. No fabricated charts or unrestricted-image assumptions. |
| Native and packaged acceptance | Physical Bluetooth switching, audible EQ/stem quality, real optional models/providers, a second desktop and packaged behavior remain unverified. |

## Combined execution checkpoint — 2026-09-12

No commit, push, PR, merge, release, or checkpoint change has occurred. The branch
remains `feature/homepage-discovery` at
`ed2c250387b10068c24ed2544c87d95e73f1a694`; all prior shared edits are preserved.

Completed implementation and focused verification during this pass:

- Hidden Mini-player snapshot delivery and reopen lifecycle; offline calendar
  warmup. Isolated prompt-entry comparisons improved by about 656 ms, but total
  isolated native backend readiness still measured roughly six seconds. A
  populated user profile is not certified by those measurements.
- Ownership-bound video-window cache recovery and cleanup, including Windows
  replacement/junction safeguards. Bounded cancellable subtitle inspection and
  real MP4/Matroska/sidecar extraction regressions.
- Safe download diagnostic forwarding and persisted job errors. Corrected the
  Maintenance Phase feed mapping and bound cached programme data to its feed.
- Fresh public YouTube identity/duration verification for session replay. The
  verified transport is passed directly to the existing playback authority;
  late automatic recovery cannot replace a recipe-owned source.
- Opt-in, read-only paired-desktop trust, protected credentials, bounded pinned
  TLS transport, background command coordinator, `room` commands and help.
- Current-source desktop build isolation and real native tests. Corrected Home
  search catalog wording that the existing private-reference validator rejected;
  the validator itself remains unchanged.
- Bounded hidden Strudel render-worker deadlines, retirement and retry, with
  stale request/sender rejection and saved-project preservation. The subsequent
  full desktop unit run passed 363 tests across 40 files; three targeted native
  recovery/startup/project checks passed. Musical third-party render acceptance
  remains separate from deterministic WAV transport acceptance.
- Stem export staging, identity-bound replacement approval and atomic default
  no-clobber activation; 50 focused export/service/monitor regressions passed.
  Active result-cache leasing is a distinct unfinished safety boundary.
- Ad-hoc identification now checks prerequisites before sample capture and
  reuses explicit tool-install consent. Playback identity and the fresh position
  are checked again after the prompt. Focused identification checks passed 70
  tests with one native-fingerprint skip; final CLI checks passed 25 tests.
- Version-two session recipes preserve nested groups and duplicate occurrences,
  policies, seeds and effective order. Strict old-format validation precedes
  in-memory migration. The integrated focused run passed 143 tests; a subsequent
  real-FFmpeg flat/nested replay and CLI run passed 23 tests, including a paused
  checkpoint and queue-database reload. Hardware audio was not used.
- Separate browser-measured video-buffer intervals now feed the main video and
  Mini-player timeline; the footer retains decoded-audio buffering. Focused
  buffer/timeline/Mini regressions passed 78 tests. Both TypeScript configurations
  and desktop lint passed after integration; native interval acceptance is pending.

The full desktop run passed **353 tests across 39 files**. Both TypeScript
configurations and desktop lint passed. The final combined acceptance run passed
**17 scenarios**: 14 real Electron/backend scenarios and three production-built
browser fixtures. These include real persisted hotspot polygons in the footer,
video and Mini-player, enlarged video seek hit regions, and ten-second stationary
pointer fadeout. Geometry covers three window sizes and three renderer zooms.
See [the detailed evidence](VERIFICATION_MATRIX.md) and
[startup measurements](STARTUP_VALIDATION.md).

The first combined Python coverage snapshot in this pass was **not green**:
2,854 passed, eight failed, eight skipped. One help assertion lacked the new
paired-desktop topic. Seven paired-TLS failures exposed a real interaction with
the application's process-wide system-trust initialization that the isolated
transport tests had not exercised. The dedicated pinned-transport boundary now
uses an isolated standard-library TLS context without disabling certificate
checks or changing ordinary provider HTTPS trust. Application-initialized TLS,
coordinator, CLI and trust checks subsequently passed 146 tests. A fresh full
coverage run is still required; this does not change the earlier red snapshot.

That snapshot measured 89.61% combined coverage and 84.2% repository branch
coverage. The unchanged release gates also found playback at 87.6% and playlists
at 94.3% branch coverage, below their individual 95% thresholds. These numbers
are an outstanding test/acceptance gate, not permission to lower thresholds or
exclude code. A later focused pass does not retroactively make this full run
green. Reports were generated only in an isolated temporary directory.

Additional audited implementation gaps remain: active stem-cache ownership,
selectable provider captions, atomic two-source overlap restoration,
recipient-specific playlist/file transfer, creator listings/chat/capture and
authorized archives/forwarding. Those are not claimed complete by the trust or
playback foundations. External chart reuse/cache policy, physical Bluetooth and
two-device tests, optional model/provider access, and packaged acceptance remain
separate prerequisites. No fake charts, title-based substitutions, automatic
network permissions, or unapproved services are introduced to bypass them.

## Desktop interaction reliability follow-up — 2026-09-11

Completed locally without committing or publishing:

- Corrected Home's outdated focus regression: Close now precedes Search Home;
  ordinary browser Tab movement is not reproduced by synthetic keydown alone.
- Shared modal focus boundaries include details summaries, respect disabled,
  inert, hidden and collapsed controls, and give the foreground modal exclusive
  containment/outside-dismissal ownership. Inactive Home is inert.
- The shortcut guide restores a usable opener or falls back to Keys after its
  close commits. Recognized shortcuts under a modal cannot toggle a focused
  checkbox, activate another control, change playback, or reach terminal input.
- Shortcut handlers use the latest committed actions. Composition and repeated
  keys do not dismiss the guide. Both deferred terminal focus paths respect
  overlay handoff and cancellation, including disposal before initial sizing.

Executed verification on the combined working tree:

- Desktop unit/component suite: **335 passed across 38 files**.
- Browser acceptance: **3 passed** (keyboard handoff, caption editing, caption
  geometry/fullscreen). Keyboard navigation covers 760×520, 1280×820 and
  1920×1080, each at renderer zoom 100%, 125% and 150%.
- Renderer and Electron TypeScript checks passed with no emitted files; desktop
  lint passed. An isolated full production renderer build passed. Existing
  Strudel eval and large-chunk warnings remain; they were not suppressed.
- Repository hygiene, text integrity, documentation links and diff checks passed.
  The protected document was excluded without reading it. Temporary fixture,
  test-result and build outputs were removed; existing runtime files were kept.

The browser checks use real renderer components and an in-memory control boundary,
not the native backend or physical audio/video hardware. Packaged acceptance,
physical display scaling and real-device playback remain outstanding. This
renderer-only slice did not rerun Python: the earlier combined baseline still
had the unrelated invalid-podcast-feed error-message assertion failure in
`tests/test_podcasts_and_downloads.py`. This report does not certify that baseline
as green or mark the wider uncommitted feature inventory complete.

Branch and HEAD remain `feature/homepage-discovery` at
`ed2c250387b10068c24ed2544c87d95e73f1a694`. The shared working tree is intentionally
dirty, with no staged changes or new commits. See
[keyboard interaction behavior](DESKTOP_SHORTCUTS_AND_MINI_VIDEO.md#focus-and-keyboard-interaction).

## Independent preferences and command completion — 2026-09-13

This is a local implementation/acceptance update, not a release declaration.
Shared Git delivery continues separately; these edits must stay with their
coherent dependency and test changes when the next batches are prepared.

- Favourite hearts, zero-to-five ratings, and blocked-media policy are independent.
  Favourite/rated listings and navigation use their respective membership;
  heart changes preserve stars and rating changes preserve hearts. Migration
  preserves stored values instead of guessing what older conflated values meant.
  CLI tables and the desktop display both controls with distinct semantics.
- Quoted explicitly rooted Windows paths preserve backslashes, including a
  trailing directory separator, without removing free-text quote escapes.
- Both command surfaces accept Tab. The explorer only fills its field; it never
  writes to the PTY or executes. The visible terminal uses a lazily loaded line
  editor: Tab completes catalogue names/subcommands and Enter submits through
  the unchanged command loop. Confirmation and hidden prompts are unchanged.
  No filename, URL, provider, or argument-value completion is introduced.
- The terminal dependency is `prompt-toolkit==3.0.53`, with locked transitive
  `wcwidth==0.8.3`. No JavaScript package change belongs to this completion slice.
- Validation: **859 Python tests** across 22 relevant modules; **399 desktop
  tests** across 42 files; Ruff, Pyright, renderer/Electron no-emit typechecks,
  desktop lint, dependency consistency, repository/text/docs and diff checks.
  Python used an invocation-only temporary-fixture allocator adjustment for the
  restricted Windows environment; application filesystem behavior was unchanged.
- Native Electron acceptance passed with a real isolated backend: Tab in both
  surfaces, no explorer PTY writes, and Enter-only terminal execution. A separate
  render-only media fixture verified heart/star geometry at narrow sizes and
  renderer zoom. The isolated production build and test outputs were removed.

Readiness: **4/5** for this bounded slice. Coordinated commits/PR checks, packaged
acceptance and physical display scaling remain separate. These results do not
certify the full Python suite, unrelated feature lanes, or the repository-wide
mutation gate. The main task's concurrent branch changes were left untouched.


[Studio Workbench implementation and release status](STUDIO_WORKBENCH.md)
