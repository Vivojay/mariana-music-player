# Paired video and Studio services

## Static controller references

| POST endpoint with an empty JSON object | Returned data | Revoke on host |
| --- | --- | --- |
| `/api/studio/v1/mixxx-controls` | Deck actions, switches and numeric limits. Seek has a null upper limit because it depends on the track. | `web services deny mixxx-controls` |
| `/api/studio/v1/speech-engines` | Supported host engines and listen and confirmation durations | `web services deny speech-engines` |

Neither route probes a device, checks private configuration, opens the microphone or performs an action. Engine support does not indicate local installation. Read them in the paired Service inspector.

## Audio reference services

The approved session exposes up to 39 read-only v1 routes and 46 Studio paths in total. POST an empty JSON object to either route with the existing session grant. The two routes are independent of playback controls and can be denied separately at the native prompt.

| Endpoint | Fixed projection | Example revocation |
| --- | --- | --- |
| `/api/studio/v1/equalizer-bands` | Engine frequencies in Hz, Q, transition seconds and preset capacity | `web services deny equalizer-bands` |
| `/api/studio/v1/replaygain` | Supported modes, analysis target in LUFS and default headroom in dBTP | `web services deny replaygain` |

The inspector renders the band centers and mode names. Neither route exposes the active profile, track metadata or saved presets. Revoked routes leave discovery and response schemas. [Validation](TESTING.md).

## Factory envelope services

Send an empty JSON object by POST to `/api/studio/v1/pulse-time-curves` or `/api/studio/v1/pulse-volume-curves` under the existing approved session. Each returns the named lane, 15 banks and 36 ordered pads per bank. Points are triples of normalized position, lane value and shape. The host may independently use `web services deny pulse-time-curves` or `web services deny pulse-volume-curves`. Restore with the corresponding `allow` command. No user edits, files or playback history are returned. Switching banks and inspecting points requires no new read. Formatting the full JSON waits until its disclosure opens.

A stalled browser video request now expires on the next active state poll after 30 seconds. It cannot erase or draw over a newer transfer.

Choose **schema** in the paired **Service inspector** and read a snapshot. **Inspect response schema** lists approved routes with their field types and choices. Selecting another service during a pending read discards the old response. A late reply cannot unlock a newer read. No additional grant or write route is introduced.

The **podcast aliases** service lets a paired user search built-in feed names offline. It excludes URLs, dynamic feeds and listening history. The owner can use `web services deny podcast-aliases` to remove its grant.

## Read setup progress and preset values

Choose **mixxx job** for the current background state or **effect settings** to browse parameter values from a factory recipe. Each snapshot is read-only. Switching recipes after loading uses the same result. Use `web services deny mixxx-job` and `web services deny effect-settings` independently. A replacement picture invalidates a stale transport or picture-window reply with HTTP 409.

## Factory browser

The paired inspector lists `pulse-pads` and `effect-controls` when authorized. Read one snapshot and switch banks, lanes or search locally. Positions run from 1 through 36 on each lane. Choice defaults are zero-based indices into the ordered choices. The routes return built-in metadata only. Use `web services deny pulse-pads` or `web services deny effect-controls` at the host to remove each grant and its schema independently.

## Choose where the picture opens

In the paired picture options, set Zoom from 100% to 300% and adjust horizontal and vertical focus. Reset framing restores the full image. The crop affects only this video element. It survives ordinary segment refreshes and clears on close, a new presentation or loss of access. It sends no command to the host. The caption area stays outside the crop.

The [native picture](VIDEO_PLAYBACK.md) has its own wheel, drag and reset controls. Changing the native crop leaves the paired tab unchanged.

Mariana routes a command according to where it was submitted. A paired browser command opens silent video in that tab. The host continues playing audio. Entering the same command directly at the Mariana prompt opens the native renderer. A host-side `web draft video open` prepares text. Submitting the draft in the browser makes it a browser request.

1. Start a finite local recording with a video stream, run `web session`, then connect the loopback invitation with library sharing enabled. Use `web approve share` at the host prompt only for a trusted controller.
2. Enter `video open` in the browser Console. Confirm the picture appears above it. Switch to Flow and check that the picture spans the player. Try captions on a captioned source, full screen, pause, speed and a seek across a window boundary.
3. Enter `video close` in the browser. Run `video open` directly at the host prompt and check that the native window opens. Try `video status` and `video close` from each surface.
4. Open another browser video, then change tracks during a slow download. The previous picture and captions should disappear. Open video twice between refreshes and confirm the older response cannot replace the newer one.
5. Issue `web revoke` on the host. Verify that the browser clears the picture and caption, exits full screen and stops fetching video. Disconnect with `web close`.

Browser commands and playback controls carry their origin only during dispatch. A pending playback commit retains the browser target for that recording. Each new controller presentation changes `pictureRevision` in the paired state, which invalidates outstanding downloads and releases the old blob URL. A change of playback occurrence retires the old picture, even when the same recording plays twice. Automatic mode closes the panel if the recording is known to be audio-only or the probe later finds no picture.

The browser refreshes the host clock after a download and discards tickets that changed in transit. Small drift adjusts video speed by up to 0.03×. Larger drift and paused seeks use the window-relative clock. The provider must supply a finite decodable recording. Live video remains unsupported. Native window placement, actual network delays, hardware decoding and mobile full-screen behavior still need device checks.

### Adjust just the paired picture

With an approved browser picture open, expand **Captions, picture and timing** in Flow or Console. A second native picture can remain open on the same recording. Each surface has independent caption, filter and timing settings. Both follow the same host audio. Browser playback continues polling the host during a delayed start so a hidden tab can still receive a pause or seek.

| In the paired tab | In its command box | Expected change |
| --- | --- | --- |
| Caption track | `captions tracks`, then `captions select 2` | Choose an embedded, matching sidecar or provider track by its number. The provider is contacted for subtitle bytes only after selection. |
| Show available captions | `captions off` or `captions on` | The checkbox hides the text locally. The commands disable or enable the paired player's cue output. Use **Enable captions** to restore an available but disabled track. |
| Captions → Earlier, Later or Reset | `captions shift -250`, `captions shift +250`, `captions offset 0` | Shift subtitles by 250 ms per click, within 60 seconds either way. |
| Filter → Black and white threshold | `video filter threshold 42` | Adjust threshold from 0 to 100. All ten presets, including Original, use the shared video filter definitions. |
| Picture → Advance, Delay or Reset | `avsync shift +100`, `avsync shift -100`, `avsync reset` | Advance or delay the image by 100 ms per click, within five seconds. The displayed picture delay has the opposite sign to the audio offset. |

Use `captions language en hi` to rank local alternatives within the open browser presentation, `captions auto` to repeat local discovery or `captions clear` to clear the current choice. The native player retains its own preferences. File-based `captions load` and `captions replace` stay on the host, as does `video detect`. Closing or revoking the browser picture discards its settings. If there is no approved current browser picture, these paired controls cannot change the host renderer.

The ready response to an empty `/api/video-window` POST includes `controls` with the two millisecond offsets, a caption revision, loading/error and availability flags, up to 32 numbered tracks and the current filter. A track exposes its ordinal, a generated source/language label and a selected flag. Raw labels, paths, provider URLs and internal track IDs remain on the host. A choice made through the menu carries the picture and caption revisions. A stale menu cannot select a different track that happens to occupy the old position. Image bytes still require a current ticket. The controls send ordinary commands through the session's command approval path.

**Repeatable acceptance check.** With two matching sidecars, select the second track, pause and seek from the first second to second 13. Confirm that a different MP4 window shows the second track's new cue and the old ticket is refused. Run `video filter sepia` in the tab and `video filter status` at the terminal. Check that only the tab changed. Try `web revoke` while a selection is pending. The offline tests cover the real FFmpeg seek with two sidecars and a simulated provider response. Still verify actual provider fetches, native windows and the mobile browser decoder on supported devices.

## Limit Studio adapters from the host

Run these commands at the native Mariana prompt while a web session is open. The paired tab cannot issue them. The list applies only to the current invitation.

| Host command | Effect |
| --- | --- |
| `web services` | List allowed and denied v1 adapters |
| `web services deny mixer` | Disable the mixer endpoint and remove it from discovery |
| `web services deny all` | Disable every v1 endpoint, including discovery and schema |
| `web services allow queue` | Enable only this additional adapter |
| `web services allow all` | Restore the session's default adapter list |
| `web revoke` | Withdraw session and output approval, stopping Studio access and the browser picture |

Each change takes effect immediately. Repeating the same command leaves the permission revision unchanged. A change while a read is running invalidates the response, even if the owner restores the grant before the read finishes. Restrictions survive revocation and reapproval within the same session. A fresh invitation begins with all twenty-five adapters listed and still requires approval.

These controls apply to v1 service requests. The native UI, regular paired player state, browser commands and separate paired-desktop status service have their own permissions. Some values, including queue and volume, are also visible in regular player state. Use `web close` to end all access for the tab.

## Read-only service contract

Use same-origin JSON POST with body `{}`, `Content-Type: application/json` and the active pairing bearer in the authorization header. Each request requires a connected tab, library sharing, session approval, shared output and the adapter grant. Never put a bearer in a query, report or shared screenshot.

| Endpoint | Response |
| --- | --- |
| `/api/studio/v1/services` | Allowed paths, method, write flag and shared budget |
| `/api/studio/v1/schema` | Request schema, response fields, typed response schemas by allowed path and error codes |
| `/api/studio/v1/transport` | Source and playback state, timing in seconds, rate, live and seek flags, controls and browser picture allocation |
| `/api/studio/v1/chapters` | Start and end seconds for up to 500 chapter markers, plus a truncation flag |
| `/api/studio/v1/queue` | Queue position, count, order and repeat mode |
| `/api/studio/v1/mixer` | Host playback volume as a percentage and mute state |
| `/api/studio/v1/advisories` | Declared explicit and NSFW flags, minimum age and provenance. Listener notes stay private |
| `/api/studio/v1/filters` | Filter IDs, labels, kinds and threshold range |
| `/api/studio/v1/voice` | Host-only flag and available phrases |
| `/api/studio/v1/similarity` | Availability, modes, result limit and analysis settings |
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
| `/api/studio/v1/samples` | Accepted PCM formats, sample categories and pack limits |

### Inspect a service in paired Flow

For offline station and programme metadata, select **catalogue**. For built-in sound catalogs choose **pulse families**, **pulse banks**, **effect recipes** or **wavetables**. They read static metadata. Local pad edits, installed plug-ins and user paths stay private. For example, run `web services deny pulse-banks` at the host. Check discovery and schema, then restore that one grant with `web services allow pulse-banks`.

1. At the host prompt run `web services`. A shared, approved session can open **Studio → Service inspector**. Discovery requires the `services` grant.
2. Select **broadcast**, then **Read snapshot**. Check the dropped block and reconnect counters. Expand **JSON response** to see the complete projection. Broadcast profile names, endpoints, credentials, titles and raw errors are excluded. For a layer, **meters** reports linear full-scale peaks and a low, mid, high gain reduction array when present. No rack names are included.
3. Run `web services deny broadcast` at the host. The next controller state poll clears the inspector and refreshes its choices. An outstanding read cannot return a result under a previous grant. Restore with `web services allow broadcast`.
4. Read **schema** to inspect typed field contracts. The inspector requests one snapshot per click. It never runs an SDK method selected by the client or sends a command.

All successful v1 responses include `version: 1`. The schema's `responseFields` map keeps the original field-name lists. Use `responses["/api/studio/v1/chapters"]`, for example, to validate the complete reply, including nested segment objects. Playback projections omit media IDs, titles, paths, URLs and tokens. Unavailable numbers and mute state are null. Undeclared advisory labels are `unknown`. Live streams omit finite duration and cannot be sought. The transport picture flag includes preparation. Only the separate video-window route delivers media bytes.

The 39 v1 adapters share a limit of 12 requests per one-second window. Back off one second on HTTP 429. On 409 refresh playback state before retrying. A 403 means access is missing or has changed. On 410 discard pending responses. All adapters expose allowlisted data and accept no user-selected code, URLs or file paths.

## Offline regression checks

From the repository root with project dependencies installed, run the focused tests. They use temporary data, simulated GUI events and a local loopback connection. The provider transcode case also requires FFmpeg and FFprobe.

```powershell
python -m pytest -q tests/test_studio_monitor.py tests/test_studio_services.py tests/test_studio_paired_approval.py tests/test_studio_paired_boundaries.py tests/test_studio_paired_video.py tests/test_paired_picture_controls.py
node --test tests/web_studio_desk.test.mjs tests/web_paired_picture.test.mjs tests/web_paired_flow.test.mjs tests/web_paired_console.test.mjs
```

### Controller services added in December

See [current Studio paths](EIGHT_TASKS.md) for clip formats, discovery options, listening totals and windows, caption availability, Mixxx levels and routing. Query the schema from the same session after an access change. A public device needs `library studio` for Studio projections. Video requests separately require `library video`. Use `web to 1 services deny listening-summary` and `web to 1 services deny listening-periods` on the host for the indicated device.
