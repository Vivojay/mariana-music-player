# Mariana · Eight tasks for dev-7

## Integration review · 24 December 2026

| Workstream | Implemented and available for review | Remaining acceptance |
| --- | --- | --- |
| 1. Pulse and plug-ins | Existing Pulse banks, envelope editor and MIDI controls remain available. | Gross Beat reference comparisons and wider VST parity are deferred. |
| 2. Source and patches | PC1 uses the primary folder. The linked checkout was archived after verification. | Preserve independent local patches. Update another machine only when switching to it. |
| 3. Waveforms | Reuse WASM peak data, limit canvas work to changed pixels, recover from blocked pixel copies and yield between scans. | The benchmark records process CPU time, memory usage and frame submission time. Measure end-to-end display latency on target hardware. |
| 4. Mixxx | Validate recent bridge readiness, retire stale probes, cancel pending setup and guard against duplicate writes. Public Studio supports deck, mixer and routing controls after host setup. | Verify a physical controller, device routing and a live installer. |
| 5. Video | Route pictures and captions to the requesting controller. Retry interrupted status reads in audio and video sessions without replaying a control. | Verify actual provider media, captions and phone reconnection during playback. |
| 6. XP | Keep local scores and add opt-in contributor limits, rate windows, duplicate handling and withdrawal tests to the private service. | Provision an operator and endpoint, then validate consent and real multi-device totals before public use. |
| 7. Voice | Add confirmed spoken actions, isolated recognition state, model diagnostics, guided Firefox sign-in and external YouTube actions on Android. | Validate actual microphones, downloaded models and device browser handoff. |
| 8. Services | 39 versioned reads plus 7 companion paths with schemas and revocation tests. | Qualify live clients with actual hardware and providers. |

The [controller checks](TESTING.md) exercise two device grants on loopback. They use synthetic media so the host never shares a personal library. For a phone test, open a new approved session and use a separate Live Room invitation for audio.

See [public sessions](PUBLIC_WEB_SESSION.md) for approved controller actions, [discovery tools](DISCOVERY_TOOLS.md) for scripting, search and schedules, and [Live Rooms](LIVE_AND_DISCOVERY.md) for listen-only audio. The shared artist endpoint is optional. No software update grants access to a third party.

### Integration follow-up

[The first dev-7 CI run](https://github.com/Vivojay/mariana-music-player/actions/runs/50660094884) on `07773b0` passed the Python coverage gates on Windows and Linux before failing the native terminal tests. macOS reported 94.47% combined Python coverage and two failed video tests. The [follow-up checks](TESTING.md) cover expanded catalog validation, command submission, terminal geometry, caption selection after a seek and silent MP4 output under a temporary directory alias. The local follow-up passed 229 Node tests and 606 focused Python tests with two platform skips. The Flow stylesheet asset check caught two missing font files before the fix. Both real FFmpeg tests passed on Linux with direct and symlinked temporary directories. The next CI run tested the video and terminal changes.

[The follow-up CI run](https://github.com/Vivojay/mariana-music-player/actions/runs/50663380257) on `c09f462` passed both Python coverage gates on Ubuntu and macOS. The previously failing macOS video stage passed. Both runners reached the native Electron tests. Ubuntu passed three of four tests, including console geometry. The remaining assertion counted two terminal writes after Enter. The stage also failed on macOS. See the [terminal test procedure](TESTING.md) for the next run.

A Linux PTY reproduction used the Mariana prompt, prompt-toolkit 3.0.53 and xterm.js at three terminal sizes. In each case the prompt accepted one command and xterm sent a cursor-position report. The revised test checks the exact command and treats other input as unexpected unless it is a complete cursor-position report. Renderer submission has a separate regression test. Native acceptance and the final dependency audit remain open.

### Checks for the preceding Studio changes

Local checks passed for 228 Node tests, five grammar checks and all 32 example responses against their schemas. The focused Python harness ran 608 distinct cases with 606 passes. The two skips need a graphical desktop and a real macOS Mixxx disk image. Some tests substitute audio devices and metadata readers. The portable web build produced 92 assets. TypeScript parsing is a syntax check. Full type checking, fresh release coverage and live platform tests remain separate.

## 1. Pulse soundbank, effects and Flow

**New in this review** · Connect a MIDI input in Flow, choose a channel and 36-note range, then trigger one lane or both. Hold returns to the previous pad. [Performance controls](STUDIO_FX_NEXT.md) includes the test procedure. Five layouts, stock plug-in coverage and audio reference comparisons are still open.

**Available in this review** · Electron has a Pulse envelope editor, bank selector, undo, search, randomize and hybridize. Both the host and the approved paired Flow interface show the two 4 × 9 pad grids together. Load both lanes or change just Time or Volume. The new Pad library assigns one preset to a specific pad. Wavetables lets you select a family and pitch. Auditioning a table changes host playback. Save custom work before replacing pads.

- The CLI, host Flow and paired Flow now edit individual curve points and stepped patterns with preview and undo. Try `fx pulse steps volume 4 100 0 75 0`, inspect with `fx pulse curve volume 4`, then use `fx pulse undo-bank`.
- Try `fx pulse banks`, `fx pulse bank 4 time`, `fx pulse undo-bank` and `fx pulse presets volume`. Switching a bank and enabling the effect are separate actions.
- The 15 banks have 36 Time and 36 Volume positions each. The assignable library has 216 entries per lane. Layouts reuse pads and include neutral slots. The first four use the supplied screenshot layouts. Five more interpret the remaining menu entries. Six are Mariana designs.
- The live effects rack uses the same 54 controls and 89 recipes as the CLI. It supports layering, bypass, reordering and saved racks. The 64 wavetables are a separate instrument library. The three-band compressor runs in both processing engines. Flow shows pad previews, transfer curves and meter snapshots. Trigger different Time and Volume pads together and edit parameters precisely.

**Standalone Pulse** · The portable Console and Flow now run Mariana Pulse through an AudioWorklet on local playback. A shared editor handles all 15 layouts, both pad grids, assignment, timing, curves, undo and rack recall. Use tap tempo and the current and queued pad indicators. See [the offline comparison](PLUGIN_ACCEPTANCE.md) for repeatable 48 kHz renders.

**Open** · Match the five remaining layouts to references. Compare timing, smoothing, gain and transients on identical input at several tempos for every populated pad. A screenshot cannot establish the sound. Exercise the new host installation and render forms on real plugins. Finish automation, MIDI mapping, hold and scratch controls, variable-rate synchronization and device latency reporting. Paired Flow still uses the native host.

[Pulse and Studio FX](STUDIO_FX_NEXT.md) covers bank-wide search, single-pad copy, synchronized triggers, lane changes, stereo processing and host-only renders. Offline tests exercise 3,240 isolated pad renders and 1,620 paired selections. Each of the 15 banks contains 72 addresses. Reuse and neutral slots are intentional.

### Stock plugin scope

Use the [Image-Line edition table](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/app_editions.htm) and [Gross Beat manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/plugins/Gross%20Beat.htm) as references. The counts below reflect listed rows in the edition table consulted for this review. They are scope estimates. Mariana has no verified one-to-one coverage count yet.

| Function | Listed rows | Next comparison before claiming coverage |
| --- | ---: | --- |
| Audio editing | 3 | Compare recording, pitch editing and time correction on the same clips. |
| Effects | 73 | Map each processor to a native implementation or supported plugin host. Compare impulse response, level, latency, automation and saved state. |
| Instruments | 39 | Check synthesis, sample loading, note handling and preset recall in both interfaces. |
| Video and visualization | 6 | Check rendering, sync and export on representative files. |

See [processor acceptance criteria](PLUGIN_ACCEPTANCE.md) for the inventory and fixture plan. Each comparison needs the tested version, implementation, CLI and Flow actions, reproducible fixture, measurements and remaining gaps. Recipes and pad positions cannot substitute for these tests.

## 2. Two-PC cleanup

Follow the [development guide](DEV_7_INTEGRATION.md). Preserve the active checkout and every recovery snapshot. Archive only reviewed patches with matching bytes and eligible worktrees that pass fresh ancestry and cleanliness checks. Machine inventories stay outside the source tree.

## 3. Waveform performance

On `4361c9d` the final block of a long deck scan uses SIMD, including a zero-padded last bucket. See [measurements and fallback checks](WAVE_NEXT.md). Historical Windows results below predate this change.

Each scan now reuses a single channel where needed. SIMD and scalar PCM results matched. In a five-pair local comparison the median warmed automatic time was 1.273 ms, down from 1.475 ms for the same PCM fixture on the parent. Repeat on Windows.

The DJ engine yields to the event loop between chunks using the browser scheduler, a message channel or a timer fallback. The signed PCM output and cancellation interval remain unchanged. Compare actual Windows results with the new Linux trials before drawing conclusions for Windows.

[Waveform measurements](WAVE_NEXT.md) cover batched processing of a full viewport, scalar and SIMD parity, fallback, cached columns and reproduction steps. Eligible batches need at least eight full columns with an average of 16 samples per column. Single range reads switch at 32 samples. The DJ engine also batches long signed float32 buffers through SIMD when available. Electron repaints only changed columns during stationary playback. Five Linux Node runs gave a warm stereo median of 7.448 ms versus 11.016 ms on the scalar JavaScript path. Profile pan, redraw and dropouts on Windows before wider use.

## 4. Mixxx setup and controller

The Mixxx panel offers manual status reads or 2, 5 and 10 second refreshes. Lost reads retry up to three times. An interrupted setup command is never resubmitted by the refresh timer.

**Controller telemetry** · Host and approved paired sessions now validate numeric mixer levels before applying range checks. The routing display remains available when an effect has no valid mix level. Verify both endpoints, missing values and a live bridge on Windows.

**Available** · Use `dj mixxx setup` for the companion or `dj mixxx external` for background standalone discovery at the host terminal. Check `dj mixxx jobs` and answer pending questions with `dj mixxx continue`. Windows users can request `dj mixxx midi setup background`. Long setup work runs in the background after approval. Studio skips the deck probe during setup. Host and approved paired Flow can display deck state and send transport, volume and crossfader commands where the bridge supports them.

Host and paired Flow show setup stages, elapsed time, master output, headphone mix, clipping, recording, FX routing, hot cues, gain, pitch, EQ and switches when the bridge supplies them. Paired state and status use the same redacted view. Slow live replies run on a worker. The standalone MIDI bridge offers short-lived A/B feedback after a host read. Setup cancellation takes effect at safe points between steps. A package manager can finish its current action. Retry preserves existing mappings and checks configuration changes.

**Open** · Validate installation, cancellation, restart, routing and the real MIDI and audio devices on Windows. See [Mixxx setup](MIXXX_NEXT.md). The explicit foreground path is interactive. The MIDI worker and alternate installer source prompts can wait for `dj mixxx continue` or `dj mixxx cancel` on the host. Deck reads wait up to 40 ms for a shared probe. Validate slow bridge actions separately. The controller displays Mariana controls rather than a video feed of the Mixxx window.

## 5. Route video by command origin

Use Framing in this tab to zoom and adjust focus. The crop stays on the browser picture and resets with the presentation. Captions, host playback and the native video window are independent.

**Available on the host and approved paired tab** · Pair through `web session flow` with library access and trusted output approval. A paired `video open` or **Show current video here** requests short silent MP4 segments for the current playback. The host retains audio. A terminal `video open` targets the native window. This review carries the browser origin through asynchronous playback preparation and guards against stale or revoked picture requests.

For supported finite URL, YouTube and podcast recordings, explicit browser video uses the host resolver and the same silent window format. Choose a numbered embedded, sidecar or provider caption track, adjust subtitle and picture timing separately, and select filters on the paired tab. Track labels omit file names and URLs. Commands continue to target the originating picture. Audio-only lookups retire an unused automatic presentation. See [transport tests](../tests/test_studio_services.py) for the offline proxy fixture and actual FFmpeg encode.

[Paired video checks](PAIRED_NEXT.md) cover Console, Flow, full screen, drift correction, timing refresh and permission revocation.

**Open** · Exercise browser timing after seeks, real native windows, live provider lookups and caption changes. Live streams, multiple simultaneous controllers and browser audio remain outside this transport. Keep remote source URLs and local paths private.

## 6. Listener and artist XP

Select Lifetime, Last 24 hours, Last 7 days or Last 30 days in Listening XP. Try `streams xp 7d` or `streams artists 30d`. The play start determines inclusion. Period totals are local and leave opt-in exports unchanged.

**Local** · `streams xp` and `streams artists` use decoded listening time. The provisional rule awards 1 XP per full minute, or 60 per full hour. Each distinct credited artist receives the full track time once. Name-only credits stay local. The Studio panel shows local leaders and progress to the next point. On an explicitly configured private host, `streams leaders` shows up to 20 artists ranked by shared listening seconds.

**Optional service** · `streams export-xp` writes a local snapshot. On a separately configured host, `streams share-xp confirm` submits identified artist totals once. `streams global ARTIST-UUID` reads the total for one MusicBrainz artist. `streams withdraw-xp confirm` removes that contributor's shared totals and keeps local XP. A future explicit share can resubmit the history. A token identifies a contributor. Keep one token per profile and keep tokens private. The service keeps the highest cumulative seconds for each contributor and artist to avoid counting repeated uploads twice.

[Artist corrections and mirrored histories](XP_NEXT.md) covers revision checks, server-side ownership, credential rotation and the optional minimum audience for shared rankings. Flow can filter and sort the local artist list.

**Independent devices** · The optional v3 service tracks decoded frames per play and contributor. Replayed copies use the longest duration. Separate plays accumulate. Preview the local batch with `streams preview-plays`, submit deliberately with `streams share-plays confirm` and inspect `streams shared-xp`. Only server-approved profiles can use this mode. The service rejects mixing aggregate credits with plays. Flow shows the identified share, warns about incomplete counters and allows host-only local preview.

**Open** · No shared service has been deployed. Before opening it to users, validate account and device identity, duplicate protection across devices, credit corrections, abuse limits, retention and consent. The prototype trusts submitted totals. Keep it out of monetary rewards.

## 7. Voice assistant and sign-in

The new voice actions cover 15 banks, undo, 36 linked pairs and two weekly XP reads. They use the existing host preview and confirmation. Sign-in remains visible and user controlled.

[Voice setup](VOICE_NEXT.md) covers the action catalog, the host phrase picker, `speech listen vosk`, `speech listen whisper` and `speech listen canary`. A short recording stops after seven seconds. Check the preview before confirming.

**Host only** · Voice & sign-in offers bounded recording, review, confirmation and cancellation. Try `speech actions chapter`, `speech preview next chapter` or `speech models`. Search and rehearse in Flow without touching the microphone. Add `--temporary` to a listen command to preserve the previous take. Pending local inference can be cancelled. A configured Vosk model supports `speech start`, `speech stop` and `speech suggest`. An optional cached Canary-Qwen model in a separate NeMo environment supports `speech record`, `speech stop` and `speech canary`. Review before `speech confirm`. A preview expires after 30 seconds or a playback change. Paired browsers cannot operate the host microphone.

**Sign-in** · Use visible sign-in with an explicitly selected browser. For example, `youtube auth signin firefox` or `youtube auth signin edge`. An explicitly selected profile can be reused. On Android and supported HTTPS players, `accounts handoff youtube` prepares a recording link for an explicit tap. It transfers no credentials. Keep recordings and credentials local.

**Test status** · The offline and threaded Canary cases passed on Windows with simulated recognition. Actual model and microphone acceptance remains open.

**Open** · Measure recognition, cancellation and latency with actual models and microphones. Check the external Android sign-in handoff on a device.

## 8. Service APIs

The paired server exposes 46 read-only POST routes. Use the paired bearer, same origin, a trusted session and approved output and library access. Access is checked again after a read. Send an empty JSON object except for the video ticket exchange. Mutations still go through the command permission checks.

| Route | Response |
| --- | --- |
| `/api/studio-fx` | Layer values, ranges, choices and recipe groups |
| `/api/studio-pulse` | Bank matches, pad names, selected slots and knobs |
| `/api/studio-presets` | Assignable preset IDs by lane and group |
| `/api/studio-tables` | Wavetable families, names and frame dimensions |
| `/api/studio-decks` | Available deck state and setup status |
| `/api/studio-xp` | Lifetime and recent local listener and artist scores |
| `/api/video-window` | Current playback timing and ticket, then the silent window for that ticket |
| `/api/studio/v1/mixxx-controls` | Deck actions, switches and ranges |
| `/api/studio/v1/speech-engines` | Supported voice engines, listen and confirmation durations |
| `/api/studio/v1/equalizer-bands` | Band centers, Q, transition and preset capacity |
| `/api/studio/v1/replaygain` | Modes, loudness target and default headroom |
| `/api/studio/v1/pulse-time-curves` | Factory Time envelopes by bank and pad |
| `/api/studio/v1/pulse-volume-curves` | Factory Volume envelopes by bank and pad |
| `/api/studio/v1/queue` | Count, cursor, strategy and repeat mode |
| `/api/studio/v1/mixer` | Volume and mute state |
| `/api/studio/v1/advisories` | Declared labels, minimum age and provenance |
| `/api/studio/v1/transport` | Safe playback timing, source, state and control availability |
| `/api/studio/v1/chapters` | Up to 500 chapter ranges without names or paths |
| `/api/studio/v1/schema` | Request format, response fields, nested JSON Schemas and errors |
| `/api/studio/v1/services` | Version, paths, method, write policy and request limit |
| `/api/studio/v1/filters` | Video filter IDs, kinds, labels and threshold range |
| `/api/studio/v1/voice` | Host-only flag and allowed phrases. No recordings or transcripts |
| `/api/studio/v1/similarity` | Modes, result bound, sample rate and excerpt analysis parameters |
| `/api/studio/v1/broadcast` | Broadcast state, codec, bitrate, reconnects and dropped blocks |
| `/api/studio/v1/sleep` | Active state, action, remaining time, fade and current gain |
| `/api/studio/v1/crossfade` | Enablement, equal-power curve and configured seconds |
| `/api/studio/v1/meters` | Per-layer input and output peaks and available three-band reduction in dB |
| `/api/studio/v1/catalogue` | Bundled IDs, titles, publishers, kinds, languages, categories and native support. Excludes source addresses and credentials. |
| `/api/studio/v1/pulse-families` | Factory lane, group name and slot count. Excludes local edits and envelope data. |
| `/api/studio/v1/pulse-pads` | All 15 factory banks with 36 Time and 36 Volume labels each, in pad order |
| `/api/studio/v1/effect-controls` | Built-in control IDs, ranges, units, numeric defaults and discrete choices |
| `/api/studio/v1/effect-settings` | Factory recipes with group, name and parameter overrides |
| `/api/studio/v1/podcast-aliases` | Built-in podcast names only. No custom feed names, URLs or cache data |
| `/api/studio/v1/mixxx-job` | Background job state, approved phase label, elapsed seconds and cancellation flag |
| `/api/studio/v1/pulse-banks` | Numbered bank names, lane IDs and pads per lane |
| `/api/studio/v1/effect-recipes` | Built-in recipe IDs grouped by effect family |
| `/api/studio/v1/wavetables` | Instrument names by family plus frame count, size and partials |
| `/api/studio/v1/scales` | Pitch classes and semitone intervals from the tuning engine |
| `/api/studio/v1/clip-formats` | Supported clip export formats |
| `/api/studio/v1/discovery-options` | Release types and catalogue page size |
| `/api/studio/v1/listening-summary` | Listening totals without artist identities |
| `/api/studio/v1/listening-periods` | Listening totals across 1, 7 and 30 days |
| `/api/studio/v1/caption-summary` | Controller picture and caption availability |
| `/api/studio/v1/mixxx-levels` | Level and clipping readings |
| `/api/studio/v1/mixxx-routing` | Crossfader, headphone mix and deck switches |
| `/api/studio/v1/samples` | Accepted PCM formats, sample categories and pack limits |

Open **Studio → Service inspector** on a paired controller to read an approved snapshot and inspect its JSON. The 39 v1 routes accept `{}` and return JSON with `version: 1`. Their shared fixed window allows 12 authenticated reads per second per session. Wait one second on 429. Send only an empty object on 400. Check pairing and grants on 403, refresh on 409 and reconnect on 410. Transport validation may reject other paths, origins, tokens, sizes or content types before a service runs. A policy change during a read invalidates its result. The limit does not throttle ongoing video reads.

The separate [artist service](XP_NEXT.md) supports v1 totals, contribution and deletion plus v2 revision checks, replacement and aggregate rankings, and v3 play sync and profile reads. It requires its own credentials. Paired browser credentials do not grant artist publishing access.

Host operators can use `web services`, `web services deny mixer` or `web services allow all`. See [service access and revocation](PAIRED_NEXT.md). **Open** · Run device tests and review new adapters before expanding beyond local pairing. Keep provider credentials and arbitrary SDK calls outside the paired API.

## Release checks

Use [Testing](TESTING.md) for a fresh release measurement. Reused Windows results cover the earlier baseline. Confirm actual audio, MIDI, voice, video and Android behavior separately. Keep release qualification and publication independent.
