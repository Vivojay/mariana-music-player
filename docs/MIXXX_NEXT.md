# Mixxx setup and controls

Flow queues a single Connect or External Mixxx operation per displayed status. This covers the interval between submission and the next read. Both views show elapsed job time during host approval. If submission fails, use Read deck status on the host or Job status in the controller before another attempt. Only the host can approve installation.

The explicit companion setup and deferred Windows MIDI setup commands now return without waiting for a grace interval. Stop requests are visible on the host and paired deck views even before the worker publishes a phase. If a host terminal reader raises an unexpected exception, the pending question becomes available for a second attempt. A cancelled question stays closed. Cancellation is cooperative. An active system installer can finish its current step. Live installation, MIDI ports, bridge and output still need host acceptance. [Validation](TESTING.md).

After a host answers a setup question, the status and deck views stop reporting a pending decision before the worker resumes. A declined prompt marks the operation as stopping. The controller receives only public state and phase fields. Verify a live installer separately.

Select **Manual only** to pause refreshes. Use **Read deck status** on the host or **Job status** in paired Flow to read once without issuing a setup command. The host still has a separate **Job status** console action. Switching the page discards stale refresh callbacks.

In paired Flow, **Job status** reads the current deck projection. It sends no terminal command. The host retains its job command and approval controls.

## First automatic launch

On an eligible Windows source installation, the first request queues the missing companion without waiting for staging. Check `dj mixxx jobs` before retrying. Cancellation is available from enqueue and is observed at a safe checkpoint. A controller can inspect `/api/studio/v1/mixxx-job` without starting the bridge. The snapshot reports state, phase, elapsed seconds and stop requests. Questions, local paths, installer output and approvals stay on the host. Real installation, audio routing and simultaneous paired display still need a Windows trial.

## Recovery after a failed status read

If a host or paired status refresh fails, the panel removes deck actions from the old snapshot. Choose **Read deck status** for an immediate status request. A successful refresh restores current controls. The retry does not issue install, setup or playback commands. Background setup still needs host approval where indicated.

## Early cancellation in the unified review

External discovery and approved background installation return immediately after the worker is started. Cancellation is registered before the worker's first safe checkpoint. Use `dj mixxx jobs` to inspect progress and `dj mixxx cancel` to request cancellation. A running installer step may finish before the next checkpoint. Host approval stays on the host. The paired Studio panel receives bounded progress and deck state. Verify a real installation and the controller connection on Windows.

Task 4 · Studio review · December 2026

## Controller numeric controls

A native effect unit can omit its mix level. Use the shared host and paired controller projection to publish a level only for a built-in integer or float from zero through one. Boolean flags, numeric strings, null, out-of-range and nonfinite values do not qualify. Keep valid deck routes even when the level is missing. Suppress the unit if it then has neither routes nor a level. The same numeric check handles master and headphone gains, crossfader, headphone blend and main meter with their individual ranges.

Windows Pyright reported `reportOperatorIssue` and `reportOptionalOperand` on the previous inline range check. The new helper checks the exact type explicitly before comparison. Two new tests in `tests/test_mixxx_studio_progress.py` cover both endpoints, interior levels, invalid values, missing fields and valid routes. Run pinned Pyright and test actual hardware responses independently.


## On the host

| Command | Expected behavior |
| --- | --- |
| `dj mixxx setup` | Connect to the Mariana Decks companion or stage the compatible build in the background where supported. |
| `dj mixxx external background` | The native host looks for standalone Mixxx on a worker. The first source and folder review also waits for `dj mixxx continue`. This is the desktop **External Mixxx** action. |
| `dj mixxx external` | From the native prompt, start standalone discovery in the background. Review each pending source or folder question using `dj mixxx continue`. |
| `dj mixxx external foreground` | Use the native interactive recovery path when you want to wait for the installation. |
| `dj mixxx midi setup` | On Windows, approve the standalone MIDI wizard in the native terminal. It then checks dependencies, prepares the bridge and verifies feedback on a worker. |
| `dj mixxx midi setup background` | The Windows host starts the MIDI wizard without blocking on the first question. Use `dj mixxx continue` to review each decision. **Set up MIDI** uses this command in Windows desktop Flow. |
| `dj mixxx jobs` | Read the current step, elapsed seconds and available progress details. The paired Console receives only a status such as `waiting`. |
| `dj mixxx continue` | Display one pending question at the native host terminal. Review it and answer there. Repeat for further decisions. |
| `dj mixxx cancel` | Cancel a pending question or request a stop at the next safe point in a running installation or MIDI setup. Each question also expires after ten minutes. |

A worker never reads the terminal. A late answer cannot approve a later installation. The host can check for a pending cancellation with `dj mixxx jobs`. Cancellation during source verification or while waiting for the installer lock stops the next installation step. Already accepted changes stay in place. A package manager can finish its current step or display its own cancel dialog. Staging has a 15-minute timeout. Wait for the job to finish before retrying. Blocking foreground recovery via `dj mixxx external foreground` is still available by explicit request. The first confirmation and any operating system dialogs still need a person. A paired Console request for standalone installation retains its host prompt for initial consent. The host owns later decisions. Embedded callers without a native terminal keep their original guided setup flow.

The background command keeps the local decks available during discovery and installation. Replacing or removing either track while the job runs prevents automatic handoff. Check `dj status` and launch again with the intended tracks. Starting a recording also prevents handoff. During a deferred folder review, use an absolute path if a graphical folder chooser is unavailable.

The MIDI wizard checks both mapping files before creating either one, preserves existing custom mappings, and checks for a reopened Mixxx process or changed settings after the host reviews the prompts. If setup stops there, close Mixxx and rerun the wizard.

During companion handoff, `dj status` and help are available. Competing deck edits return a busy message so an old edit cannot run unexpectedly after startup. A live command gives an implicit companion connection 40 ms. If startup takes longer, check `dj mixxx jobs` and repeat the command after connecting. No delayed transport or recording change is queued. After connection, commands from the native prompt and paired controls give a live deck, mixer, FX or recording request a separate 40 ms grace period. If the connection is too slow to send in that period, Mariana drops the unsent command. Once sent, a late acknowledgment finishes on a worker. Inspect `dj mixxx jobs` and refresh the deck state before deciding whether to retry. A lost reply does not prove an operation failed. An additional command while the worker is busy is refused. These wait periods exclude command parsing and thread scheduling.

`dj mixxx midi status` reads standalone feedback on a worker. Explicit MIDI writes, audio repair, file transfers via `load` or `receive` and interactive recovery may still wait for the device or a host decision.

## Host and paired Flow

Use **Mixxx status updates** to choose manual updates or a 2, 5 or 10 second interval. While a control is being edited or the tab is hidden, the timer waits. At the default interval a failed read retries after 2, 4 and 8 seconds. A slower selection sets the minimum delay. After three failed retries, check host permission and select Refresh. Only status requests retry. Setup, cancellation, bridge operations and mixer writes still require explicit actions.

Open **Studio → Mixxx** with the usual controller grants. A pending decision hides launch buttons. The running panel shows a known activity and elapsed job seconds. It distinguishes discovery, installation, launch, staging, connection, MIDI setup, feedback and a pending control reply. Only the host can request cancellation. The dashboard shares one bridge request at a time and waits up to 40 ms for a result before returning a pending state. It retries on a visible panel when controls lose focus. A new setup invalidates an earlier probe. No deck paths, installation prompts or raw error strings enter these snapshots.

For a connected Mariana Decks bridge, try transport, volume and crossfader, then sync, one-, four- or eight-beat loops and seek on a loaded deck. The seek control requires both duration and position. The panel recognizes numeric load and loop flags from the native bridge. On loaded decks, supported controls include mute, headphone cue, key lock, quantize, slip, gain, rate, pitch and low, mid and high EQ. Switches send explicit on or off values. A slider sends its value on release.

The master panel includes gain, crossfader, headphone volume and blend, clipping indication, recording state and a level snapshot when available. Meter values reflect the most recent poll. They can miss brief peaks. Each FX unit with bridge feedback exposes wet level and absolute route switches for available decks. Loaded decks show jumps to active hotcue slots. Setting or clearing cues remains an explicit command.

| Control | Example sent through normal command review |
| --- | --- |
| Headphone mix | `dj mixxx mixer headphone-mix 45` |
| Master gain | `dj mixxx mixer main-gain 0.9` |
| FX dry/wet | `dj mixxx fx mix 1 35` |
| Route deck C | `dj mixxx fx route 1 C on` |
| Jump to cue 5 | `dj mixxx deck A hotcue goto 5` |

The paired Console commands `dj mixxx state`, `dj mixxx status` and `dj mixxx state json` obtain the same approved view as the panel. The JSON includes only the filtered `decks`, `setup` and available mixer, MIDI or progress information. The native host retains detailed state including file paths. Paired state inspection never launches the companion or requests an installation.

With standalone Mixxx and the configured MIDI mapping, use **Read MIDI** on the desktop or `dj mixxx midi status` in the native terminal. When the companion is absent, both panels show up to 30 seconds of recent feedback with snapshot age, A/B play states, volumes and crossfader. A failed MIDI exchange clears the snapshot. Dashboard refresh never opens a MIDI port. The paired view has no standalone MIDI commands or installation approvals. Both panels represent bridge controls and levels. They do not stream the native application window.

## Patch reconciliation

The following implementations supersede earlier Mixxx patches. Applying the old diffs again would risk reverting newer command routing and host checks. Keep the original files available for recovery until machine verification.

| Inventory | Retained implementation | Regression evidence |
| --- | --- | --- |
| 64, 65 | `mixxx_audio` and `output_devices` preserve extra routes, follow device and sample rate changes, and recheck the backup during restore | `test_mixxx_audio.py`, `test_mixxx_output_follow.py` |
| 66, 72 | Explicit native `dj mixxx midi setup` uses the background wizard, reviewed controller files, language and menu choices, and recovery after missing feedback | `test_mixxx_setup.py`, `test_mixxx_resumption.py`, `test_phase2_controls.py` |
| 67, 70 | `mixxx_control.midi_command` and `mixxx_setup._ports` retain live transport and fader feedback and normalize WinMM display suffixes | `test_mixxx_control.py`, `test_mixxx_setup.py`, `test_mixxx_flow_live.py` |
| 68, 69, 71 | `mixxx_live_load`, `mixxx_deck_controls` and `packaging/decks` retain authenticated local file load, receive, aliases, state and four-deck operations | `test_mixxx_live_load.py`, `test_mixxx_deck_controls.py`, `test_mixxx_flow_live.py` |

## Regression checks

`tests/test_mixxx_studio_progress.py` exercises a delayed loopback reply, rejection of stale writes, shared stage reporting, host-only MIDI approval, standalone first-install orchestration, mixer filtering and paired-state revocation. `tests/web_studio_desk.test.mjs` checks master, route and hotcue commands on both surfaces and the host-only setup controls. The disposable-host tool in `tools/check_mixxx_host.py` selects standalone setup and checks `dj status` while the worker awaits approval. Its offline fixture substitutes the package manager and child process. A live run must use an approved, clean APT or Homebrew test machine.

## Verification still needed

1. On Windows, test both an existing standalone installation and a clean first install. Confirm an installer that needs another source only proceeds after the host approves it.
2. During setup, play a local track, inspect `dj status`, refresh the paired panel and verify a second setup does not launch. Decline, cancel and retry a pending question.
3. Attach a real MIDI device. Check the configuration backup, restart, verify first-run prompts and confirm stereo routing. Compare the four deck controls, master gain, headphone routing, cue jumps and FX wet levels against audible output.
4. Disconnect the bridge while a probe runs. Check other panels stay usable, and reconnect. Test on each supported platform with its actual package manager.

Additional checks cover deferred discovery and review in `tests/test_mixxx_deferred_external.py`, installer cancellation in `tests/test_mixxx_setup_paths.py`, repeated offline setup in `tests/test_mixxx_tools_cache.py`, playback in `tests/test_mixxx_dj_edges.py`, and both Studio panels in `tests/web_studio_desk.test.mjs`.
