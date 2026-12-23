# Review one spoken request on the host

For deliberate rack replacement, choose **Replace effects rack** or use `speech preview replace effects with tape echo`. Review `fx preset tape-echo` before confirming. The same 89 built-in recipes are available for adding a layer or replacing the rack. The preview warns about replacement. User-defined names, compound requests and automatic sign-in remain outside the voice action catalog.

**Effect recipes** · All 89 built-in recipes can be rehearsed under **Voice action group → Effect recipes**. For example, `speech preview add effect tape echo` prepares `fx add tape-echo`. The host must review and confirm the pending action once. The engine rejects extra clauses and arbitrary rack names. The 734 reviewed phrases include the original playback and housekeeping actions. No cookie capture or silent browser sign-in was added. [Validation](TESTING.md).

The host status panel reuses model diagnostics for up to two seconds and invalidates them when model paths or search settings change. Use `speech models` for an immediate check. Recognition validates configuration independently. This cache contains no recording, transcript or sign-in cookie.

Use **Voice action group** to narrow the phrase list to bank combinations, other Pulse actions, XP, video and captions, or other commands. Text search further filters that group. Selection alone never starts a microphone. **Preview without mic** still requires a separate confirmation.

Try “combine time bank four and volume bank fifteen”. All 225 ordered pairs of factory banks map to fixed commands. Numeric or spoken indices work. Review and confirm before the change takes effect. Unknown or compound requests clear the pending action.

## Choose a bank by name

The 15 banks now accept named requests for Time, Volume and both lanes, adding 45 previews. Try “load time bank momentary”, “load volume bank cut and scratch” or “load pulse bank after hours”. Review the proposed command in **Voice & sign-in** or use `speech preview load time bank momentary`. Confirm within 30 seconds or cancel. Only reviewed phrases map to commands. Microphone and model trials, visible sign-in and Android workflows remain separate acceptance checks.

Try “load time bank four” or “load volume bank 15” on the host. Both lanes support banks 1 through 15. Review the proposed single-lane command before confirming. The other lane stays intact. The existing temporary recording and cancel options still apply.

## More confirmed actions

Try “trigger time pad twelve”, “trigger volume pad 36”, “show daily listening”, “show daily artists” or “show monthly artists”. Time and Volume each support pads 1–36. Daily and monthly mean rolling 24 hours and 30 days. Review the exact command on the host. Voice access does not grant account access. Keep sign-in visible and user-directed. No background cookie copying is included.

## Live caption regression

Interactive tests must use a saved recording with `buffer=None`. The mock previously omitted this field and the worker exited before mounting the dialog. Check the worker result as soon as it finishes. Preserve the temporary-recording guard in the player. The Linux direct harness exercised the caption view and a real pseudo-terminal. Windows verification remains pending.


Use **Studio → Voice & sign-in** on the native computer, or enter `speech listen vosk`, `speech listen whisper` or `speech listen canary` in Mariana. Each request starts a background job. Wait until the microphone is recording before speaking. Only one job can run at a time. There is no wake-word listener. Paired controllers cannot start recording or approve a command.

1. Search **Filter voice actions** by phrase or command and choose an example to see what it does. Choosing makes no changes. **Preview without mic** stages the selected example for the same confirmation as a recording. In the terminal, `speech actions` lists all 734 phrases and `speech actions chapter` filters them and displays their commands.
2. Decide whether you want a saved recording. To keep the previous take, tick **Temporary voice requests** before recording. Choose **Listen with Vosk**, **Listen with Whisper** or **Listen with Canary**. Say “Mariana, play next song” to request `.next`. “Next song” alone previews the next item using `next`. An optional “Jarvis” or “Mariana” prefix works after capture starts.
3. Press **Stop** to finish early or let the seven-second recording finish. **Review** or `speech review` shows the proposed command or the latest recognition error. Use **Refresh** if a control has focus and updates pause.
4. Approve within 30 seconds using **Confirm** or `speech confirm`. The desktop shows the seconds remaining at each refresh. The button checks the displayed preview ID. A new preview invalidates older buttons. Playback changes and expired previews block dispatch. A confirmation consumes its preview.
5. **Cancel** or `speech cancel` stops a short take and discards its pending action. Whisper and Canary stop at the next process check. Late results cannot restore cancelled previews.

Playback and household controls include “skip ten seconds”, “go back thirty seconds”, “normal speed”, “next chapter”, “show queue”, “captions on”, “show pulse banks”, “show my points”, “pause in thirty minutes” and “cancel sleep timer”. Available commands still depend on the loaded media. Compound requests and arbitrary transcripts are rejected.

Spoken numbers and common transcription variants lead to the same preview. “Volume twenty-five percent”, “volume 25 percent” and “volume 25%” all request `volume 25`. The allowed volume levels are 10, 20, 25, 30, 40, 50, 60, 70, 75 and 80 percent. Skip or go back 5, 10, 15 or 30 seconds, or one minute. Pause in 5, 10, 15, 20, 30 or 45 minutes, or one hour. Other numbers and compound commands fail without dispatch.

## Try an action without recording

Try `speech preview trigger pulse pair thirty-six` or `speech preview load pulse bank 3`. Review the proposed command. Confirm on the host within 30 seconds or cancel. A bank load replaces pads, so save custom edits first. The picker also accepts **undo pulse bank**, **show weekly listening** and **show weekly artists**. Numbers are restricted to the published 15 banks and 36 matching pairs. A spoken phrase cannot provide a shell command, sign in, retrieve browser data or confirm another action.

Enter these commands in the native Mariana prompt to inspect the available controls and then discard a rehearsal.

```text
speech models
speech actions chapter
speech preview Jarvis, go to chapter 7
speech review
speech cancel
```

To perform an action, replace the final cancel with `speech confirm` after checking the proposed command and current media. A rehearsal replaces a pending preview. A voice job in progress blocks a rehearsal. Arbitrary command strings, scripts, compound requests, account changes and credential handling are outside the phrase list.

| Say after starting a take | Proposed command | Scope |
| --- | --- | --- |
| Go to chapter seven | `chapters goto 7` | Chapters 1 through 20, spoken as words or digits |
| First chapter | `chapters first` | Current recording |
| One and a half speed | `speed 1.5` | Pitch-preserving playback on supported recordings |
| Repeat queue | `queue repeat all` | Repeat all entries |
| Stop repeating queue | `queue repeat off` | Turn off queue repeat |
| Auto advance off | `autonext off` | Change the auto-advance setting |
| Pause station | `station pause` | Current station |
| Show caption tracks | `captions tracks` | Inspect available tracks |
| Show pulse meters | `fx pulse meters` | Inspect active effects |
| Equalizer off | `eq off` | Disable equalization |

For a successful recording, **Voice & sign-in** and `speech review` show the engine, duration of captured audio and elapsed time from the start of the worker to the result. A live request also shows milliseconds after capture. Vosk performs part of its recognition while recording. The post-capture time alone cannot compare total CPU cost across engines. Numbers are local to that preview and disappear on confirmation, expiry or a change of playback.

## Local setup and privacy

**Local model configuration** and `speech models` check for installed components without starting the microphone or loading model weights. The panel only shows setup guidance. A detected interpreter or model file still needs a real recognition test.

- Vosk uses the model specified by `MARIANA_VOSK_MODEL`. [Microphone setup and exports](LIVE_SPEECH.md) describes the audio input and model folder.
- Whisper uses the local whisper.cpp executable and model already supported by `speech transcribe`. Set `MARIANA_WHISPER_CLI` to your installed executable or put `whisper-cli` on PATH, then set `MARIANA_WHISPER_MODEL` to a model file. The host checks both paths before opening the microphone. Voice requests use English, time out after 120 seconds of recognition and remove their temporary draft. To compare engines on one completed take, use **Run Whisper** or `speech whisper` and then **Run Canary** or `speech canary`. Each new request replaces the last preview.
- Canary uses a separate interpreter selected by the absolute path in `MARIANA_CANARY_PYTHON`. A Python source checkout defaults to its current interpreter. Packaged Mariana requires the separate interpreter to avoid relaunching itself. Install compatible NeMo dependencies and cache the Canary-Qwen weights before use. The interpreter must exist and be executable before the microphone starts. The recognizer requests offline model loading, checks for cancellation and times out at 120 seconds. Mariana reads a bounded JSON result in a dedicated temporary folder, then removes the folder. This release does not bundle or install weights.
- By default, short recordings use the existing host speech folder. WAV files and available Vosk captions persist even after cancellation. `speech status` gives the local path. Keep recordings private. Longer manual recordings still need **Stop**. Preview only completed takes of 30 seconds or less.
- The optional Deepgram backend belongs to caption drafting only. The native `--send-audio` option is required. A source change during extraction aborts before upload. None of the three voice actions use that backend.

### Temporary requests

Use `speech listen vosk --temporary`, `speech listen whisper --temporary` or `speech listen canary --temporary`. The equivalent checkbox applies to short requests for the current Studio panel session. It leaves manual `speech record` and `speech start` unchanged.

- Temporary capture stores at most seven seconds of mono PCM in memory. Vosk needs no WAV or caption file. Whisper and Canary receive a WAV inside an isolated short-lived directory under the local speech folder.
- On success, failure or normal cancellation, the worker removes the temporary files and restores the previous take if it is still the active recording slot. If the driver hangs during close, `speech stop` can still reach it. A forced process exit or filesystem failure can leave temporary files. Check the host speech folder if that happens.
- Temporary takes cannot be exported, shared or used as a source for another preview. The proposed command still appears in the normal review interface. To compare several models on the same recording, use an ordinary saved take.

## YouTube sign-in

The host displays whether a browser profile is configured. The panel receives no profile path. “Check YouTube sign in” previews `youtube auth status`. No voice action selects a profile or copies credentials.

1. Try **Test access** while anonymous. Enter a video ID, an HTTPS watch URL or a short youtu.be URL. Remove tracking and playlist parameters first. The panel sends only a canonical YouTube recording URL to `youtube auth test`. Check the console for the result.
2. Tick **Allow use of selected browser** and choose Firefox on Linux, macOS or Windows. Edge is also available on Windows. A regular browser window opens and Mariana remembers that profile for later YouTube requests. The extractor can read cookies from the selected profile. Finish in the browser, close it and repeat the test. Retry playback separately. A native interactive playback command may offer a one-time guided retry after a sign-in error. It asks before opening the browser and again before retrying. On other desktop platforms use `youtube auth set` after signing in manually.
3. **Forget browser** or `youtube auth clear` restores anonymous access. To end the browser session, sign out in the browser itself. A separate `accounts connect youtube` grant is for read-only account features and has its own disconnect action.

On Android, use **Connections → YouTube Music → Open YouTube Music to sign in** or enter `accounts setup youtube` and tap the link. Android opens the registered service destination only after a tap. The session stays in the external app or browser. Mariana receives no sign-in result and Android playback remains separate. Public channel bookmarks still work alongside this action.

In audio and video playback, a selected profile is eligible only for a recognized HTTPS YouTube recording URL. An ambiguous video ID, embedded user information, a redirect URL, a nonstandard port or a different host leaves the request anonymous. An auth failure never switches to a different account. Use `youtube auth test <YouTube URL>` after signing in manually. Clearing the preference invalidates recovered audio selections for subsequent requests. A request already in progress may still complete.

### Send a recording to YouTube Music

On Android or in the standalone HTTPS browser player, choose **Connections → YouTube Music → Listen in YouTube Music**. The portable console command `accounts handoff youtube` opens this form. Include an optional 11-character video ID to prepare a link directly.

1. Paste a video ID, a clean HTTPS YouTube watch URL, or a short youtu.be URL. Use **Prepare recording link**. Remove playlist, tracking, time and fragment parameters first.
2. Check the ID shown on the prepared link. Editing the input removes the previous link. **Discard** clears it. Preparing a link leaves the external app closed.
3. Tap **Open … in YouTube Music**. Android permits only the canonical HTTPS Music watch address for this feature and requires a main-frame user gesture. Sign-in and playback belong to the external destination. The account connector stores neither the recording link nor credentials. A typed command can still appear in the current console transcript.

The handoff grants Mariana no access to the external account. To end that sign-in, use YouTube Music or the browser. Connecting an Android identity directly to Mariana playback remains open.

## Verification still required

Run `python -m pytest tests/test_voice_actions.py tests/test_voice_transcription.py tests/test_voice_connections.py tests/test_voice_playback.py tests/test_voice_youtube.py tests/test_source_auth_boundaries.py tests/test_speech_capture.py tests/test_studio_controls.py tests/test_studio_command_grammar.py tests/test_transcription.py tests/test_main_studio_intents.py` and `node --test tests/web_studio_desk.test.mjs tests/web_accounts.test.mjs` on the candidate. Synthetic tests exercise bounded PCM, saved-take preservation, temporary cleanup, Whisper and Canary cancellation, one-use previews, profile checks, OAuth refresh, provider failures and extractor recovery. The browser tests check invalid inputs, discarded links and Android's URL pattern. They do not launch Android activities.

On each supported host, exercise a real microphone, device denial, missing weights, noisy speech, a playback change during inference, cancellation during cold startup and a failed browser sign-in. Record model versions, latency and wrong-action rates before choosing a default. Test Android external navigation and permission denial on-device. An explicit, revocable Android account handoff to Mariana playback remains pending. No build copies active browser sessions automatically.

## Voice and browser checks

Try `speech preview hey jarvis show my play queue` and review `queue list`. Confirm it once. The same confirmation cannot trigger a second action. Use `speech actions captions` to find the supported caption phrases. Unknown words and ambiguous requests can require another take. The host handles recognition and confirmation. A browser cannot activate the microphone.

On Android open **Connections → YouTube Music**. Use either **Open YouTube to sign in** or **Open YouTube Music to sign in**. Credentials stay with the external destination. To connect playback on the desktop, use the host's own sign-in flow independently.
