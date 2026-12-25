# Video presentation: finite-media experimental slice

## Switching tabs and using two screens

Flow and Console keep the authorized decoder, captions, pending requests and
audio buffer across tab switches. The browser may suspend a background tab
or require a tap to resume. Returning to a suspended tab reuses playback
when possible. After a long suspension the server may have released its
stream and a fresh buffer is needed. Revoking access or leaving the page
still releases the player. Captions overlay the picture, keeping the controls
at the same height between cues.

The native CLI window uses its own decoder. If no usable frame arrives while
the host clock is fresh and playing, it can reopen the picture at the current
position after 3, 6 and 12 seconds of consecutive stalls. Pauses and stale
clocks do not trigger retries. Two seconds of usable frames reset the budget.
Audio and other viewers continue independently. A persistent failure shows
a diagnostic and can be inspected with `video status`.


A browser online event can wake a scheduled video reconnection early. The event and timer consume the same retry once. They request current state and never resubmit an open command. The host must still allocate a picture to that controller. Terminal-origin video retains native routing.

**Paired network interruptions** · If a browser video is allocated and a state fetch fails at the network layer, the controller aborts the old transfer, clears captions and releases the picture. It retries only a state read after 500 ms and then 1,000 ms. The new state decides whether to request a new segment. It never resends the video command or falls back to a host window. Authorization errors and exhausted retries end pairing. Native commands continue through the native path. [Validation](TESTING.md).

A browser segment request that remains unresolved for 30 seconds is aborted at the next paired state poll. A new request reads the latest clock and presentation. Late bytes from the abandoned request cannot replace the new window. Host audio and native picture routing remain separate.

If the host switches to audio-only while a browser segment is downloading, the second status read now releases the old object URL, pauses video and clears captions immediately. A preparing response keeps the picture hidden. Commands entered in the terminal retain their native destination.

When the host becomes unavailable, the Mini-player now clears pending actions even when the same recording remains selected. A delayed seek failure from the earlier connection cannot replace the new status.

## Replacement and detach behavior

A paired read of the picture window or Studio transport returns HTTP 409 if the picture changes during the read. Fetch a fresh snapshot before retrying. This also covers a failed replacement that retains the old object. The desktop follower pauses a detached element and clears a pending start when disabled. Re-enabling it can start a new picture even if the old promise never settles.

Test both origins on real displays. Submit `video open` in the paired browser to open that tab’s picture. Submit it at the host prompt to open the native picture. Confirm pause, seek, replacement, revocation and reconnection independently.

A paired caption command now rechecks picture identity, revision and approval after a playback snapshot returns. A replacement or lost grant during that read stops the stale request. Completion must still match the initial revision. This has an isolated regression test. Live native and paired display checks are pending.

## Paired picture ownership

A paired `video open` targets the controller. A native terminal request keeps its native surface. A rejected or synchronously failed replacement keeps the preceding controller picture. Status checks revalidate ownership and the playback occurrence after reading the player. Switching to audio retires the previous picture. A later asynchronous decoder failure can still stop playback of that picture. Exercise both command origins on real displays.

The first video slice adds an optional picture surface to the existing backend
audio player. It does not replace the queue, decoder controls, history, favourites,
or command loop. YouTube defaults to audio-only. In Electron and a graphical
CLI or TUI session, starting a local file with a confirmed moving-picture track
automatically opens the separate Mariana Video window. The Electron window
opens as preparation begins and keeps keyboard focus on the command prompt
where supported. FFprobe identifies the streams, so a cover-art attachment does
not trigger video. A finite local video without an
audio stream uses generated silence as its playback clock. Select
`--audio` to suppress the picture for a playback request.

Standalone FLOW and browser Console play imported local video through a native browser
video element. Audio and picture follow the same playhead in that element.
Use **Library → Import** to select a file, then play its row. Older
imports are checked when their stored file is opened. Browser playback depends
on the device's codecs. Try WebM with VP8/VP9 or MP4 with H.264 where supported.
When a browser cannot decode the original, its picture panel gives a local-video
error. The native player uses FFmpeg to decode and prepare supported formats.

## Video in a paired tab

Enter `video open` in an approved [paired native session](PAIRED_NEXT.md) to show the silent picture in that tab. Use **Captions, picture and timing** for numbered caption tracks, synchronization and filters. Entering the same commands directly at the terminal operates the native window. Each presentation has its own settings. Playback, pause, seeking and audible output stay with the host. Choosing a provider caption explicitly requests that track from the host resolver. Closing the browser picture releases its temporary choices.

## Separate window from the CLI or TUI

With a supported track already playing or paused, enter `play current --video` or `video open`. Keep using the same terminal for playback. For example, `p` toggles pause and `seek +10s` moves forward ten seconds. The window takes its position from Mariana’s audio clock, including the configured `avsync` offset. The picture also follows `speed 0.8` or `speed 1.25` on eligible finite tracks. During preparation or a seek the picture may take time to catch up.

### Frame a detail in the native window

Use the wheel over the picture or press `+` or `-` with the window focused. Zoom runs from 1× to 4×. Hold the left mouse button and drag to pan. Double-click the picture or press `0` to reset. The same controls work while paused. The crop follows the same recording across seeks and new video segments. A change of recording or a new window resets it.

The window scales the selected rectangle from the decoded frame. Zooming cannot add detail beyond the decoded resolution. Captions stay legible at their normal size. Detection boxes track the visible crop. These gestures only affect the local picture. The paired tab retains its own framing controls.

### Playback and timing

While the window is open it follows the active track, including supported items promoted from the queue. Use `video status` to inspect the window and video preparation. The terminal viewer reports time to first displayed picture, recovery after a clock jump, and visible-picture gaps of at least half a second during active playback. Use `video close` or close the window itself to continue listening. You can reopen it at the current position. In the TUI, enter these commands with **:**. In Electron, typing `play current --video` in Mariana's terminal opens the separate window before its renderer finishes loading. The terminal keeps keyboard focus where the platform supports inactive windows. Closing during loading takes effect immediately.

The separate Electron window receives preparation, ready, and playback updates
after it opens. It shows the preparation step and its elapsed time while the
first window is built. A visible picture window requests fresh clock samples.
Concurrent requests from the main player and the separate window share one
backend exchange.

During playback, the muted Electron renderer follows the backend clock. It
uses small rate adjustments for ordinary drift and waits for a pending decoder
seek to complete. Large drift corrections are spaced apart. A new authoritative
seek still updates the picture promptly. If clock updates stop, the picture
holds its current frame until a fresh sample arrives. This path does not
validate playback on every Windows decoder, long high-resolution file, or
unstable provider connection.

The standalone picture pauses its estimate of the playhead after 400 ms without
a fresh audio clock sample. When the next sample arrives, Mariana checks how
far the audio advanced over the whole interval. A late update during normal
playback can resume the existing decoder. An actual seek discards old frames.

The standalone window reports readiness after the OS maps it. While the source
is loading it displays the preparation stage and elapsed seconds. A warm YouTube
audio selection can supply its already-discovered picture format for the same
recording and browser profile for up to two minutes. Mariana still validates byte
ranges, duration, and format before showing the picture. Without an eligible
alternate extractor, a cold YouTube picture lookup can wait up to 28 seconds
in total for the original request and any eligible retry. If lookup times out, enter
`video open` to retry while the current audio keeps its place. One expired audio-time
hint triggers a fresh format lookup. Cold starts depend on extractor, host and network. A stalled YouTube format
lookup leaves the loading state after 30 seconds with a retry message. The OS
can still take longer to return from DNS or browser credential access. At most
one such outstanding lookup is allowed and a late result cannot open a stale picture.

Finite media resolution allows two attempts per format lookup. Python yt-dlp normally gets ten seconds per attempt. Starting audio playback from a YouTube recording has a 45-second total Python lookup window. If its first lookup is still running at ten seconds, Mariana checks for a configured alternate. If none is selected, it waits for the original lookup to finish within that window. With no alternate configured, Mariana may retry a transient transport or extraction failure once. At most four in-process workers can remain busy if an operating-system or extractor call outlives its deadline.

Choose one optional secondary executable before launching Mariana. It runs only on that second attempt. Use its installed absolute path.

| PowerShell example | Eligible requests |
| --- | --- |
| `$env:MARIANA_YTDLP_BINARY = 'D:\tools\yt-dlp.exe'` | Separate yt-dlp installation. An explicitly selected browser profile is passed through. |
| `$env:MARIANA_YOUTUBE_DL_BINARY = 'D:\tools\youtube-dl.exe'` | Independent youtube-dl implementation for anonymous public YouTube videos. Matching video identity and restriction metadata are checked before accepting output. |

When the selected playback transport is already expired or expires within 15 seconds, a finite public recording gets one fresh lookup of its original page with the same selected profile. Mariana reads provider expiry metadata and the Google Video CDN's signed `expire` timestamp. A slow first YouTube audio lookup can still use that refresh within the original 45-second window. Waiting for the first worker counts as one lookup. The refresh shares the existing two attempts per format. A second expired link ends the lookup. A 401, 403, 429, geographic restriction or sign-in request does not trigger an alternate extractor or an account change. Public dedicated extractors use an anonymous lookup and report exhausted timeouts and rate limits directly to the player.

On Linux/macOS use `export MARIANA_YOUTUBE_DL_BINARY=/absolute/path/to/youtube-dl` or set the yt-dlp variable similarly. When both are configured, yt-dlp takes precedence. A legacy executable cannot import a named browser profile, so profile-based requests stay with Python yt-dlp when only youtube-dl was configured. The secondary process has an 18-second deadline and bounded JSON output. It ignores user extractor configuration, disables geographic bypass, and has no further fallback on failure. A lookup that switches to the external extractor waits up to approximately 30 seconds including process cleanup. A recording can require separate audio and picture lookups.

For an eligible account use `youtube auth set edge:Default` or `youtube auth set firefox` after signing in to the browser. Explicit sign-in, regional, age, rights, and quota errors stop retries. A rate-limited session can be tried again later. [yt-dlp options](https://github.com/yt-dlp/yt-dlp#usage-and-options) · [youtube-dl options](https://github.com/ytdl-org/youtube-dl#options)

Standalone viewing requires a graphical display, a Python installation with Tk and Pillow, and Mariana’s FFmpeg and FFprobe tools. For YouTube it uses Mariana’s existing resolver and range cache for supported finite recordings. Live video and sources without a suitable picture track remain unavailable.

## Current interface

- In the desktop, start a supported finite item and select **Video**.
- `play <library number> --video` starts local playback and prepares its picture.
- `play "C:\Videos\Concert.mp4"` selects a local path and opens its picture automatically.
- `/yl "<YouTube URL>" --video` and `/ys "artist concert" 5 --video` request video
  through the existing link/search-and-select commands. Omitting the flag keeps
  YouTube audio-only, including a YouTube link supplied through `/ml`.
- `/ml "<public media-file URL>"` uses automatic presentation; `--audio` prevents
  video retrieval. Supported extractor pages also accept `--video`.
- `--audio`, `--video`, and `--auto` override presentation for that playback request.
- `play current --video` enables picture without restarting the audio.
- `play current --audio` / **Audio only** removes picture without seeking or
  recording another listen. Conflicting presentation flags are rejected.
- Existing pause/resume, seek, reset, volume and chapter controls remain authoritative.

## Picture filters and local object detection

| Command | Result |
| --- | --- |
| `video filter list` | Names of all filters. |
| `video filter sepia` or `video filter grayscale` | Apply a continuous color transform as picture frames are displayed. |
| `video filter threshold 42` | Render luminance as black or white at the selected percentage. `bw` is shorthand for threshold. |
| `video filter high-contrast`, `invert`, `blue-gold` | Increase contrast, invert the colors, or remap luminance to an explicit blue–gold palette. Put the preset name after `video filter`. |
| `video filter protanopia`, `deuteranopia`, `tritanopia` | Simulate the corresponding form of color-vision deficiency using the published Machado–Oliveira–Fernandes severity-1 linear-sRGB matrix. The blue–gold and high-contrast filters are optional alternatives for visual accessibility. |
| `video filter off` | Restore the original picture. |

Filters are presentation effects in the standalone window, Electron and
portable browser player. They leave the recording and any clip export intact.
The browser accepts the same commands and has a preset menu under the picture.
Electron offers the filter menu under **Captions & sync** and applies the same
selection in its mini and separate video windows. On slower processors the
standalone window may reduce its decode resolution to follow playback.
[Machado, Oliveira & Fernandes, 2009](https://lume.ufrgs.br/handle/10183/27630)

The standalone CLI/TUI picture window supports optional local YOLO11 or YOLO12
detection exports via ONNX Runtime. Install `onnxruntime` in the Python
environment that starts Mariana. Supply a local, trusted detection model you
have rights to use. Export a detection checkpoint with batch 1, a fixed RGB
input size such as 640 × 640, and integrated NMS disabled. The player only
loads the supplied ONNX file. The runtime and model weights are separate
installations. Use the weight license that applies to your model.

```text
video detect on "C:\Models\yolo11n.onnx"
video detect status
video detect off
```

A single background worker accepts up to four pictures per second and drops
obsolete work across seeks, source changes, or slow inference. The boxes
use model labels, confidence, and class-aware suppression. YOLO is currently
scoped to the source-installed standalone window. A browser and Electron
overlay, actual YOLO checkpoint inference on target machines, and detector
latency across hardware remain acceptance items.
[Ultralytics ONNX export documentation](https://docs.ultralytics.com/integrations/onnx/)

The Electron viewer overlays a centered play/pause control and Mariana's shared timeline
along its bottom edge, with elapsed/duration text. Chapter markers, snapping and
preferred-region clamping use the same components as the footer and Mini-player.
The separate Mariana Video window and the Mini-player's picture mode mount the
same viewer. Use **Captions & sync** in either window for caption track selection,
file loading, visibility, exact offsets or 250 ms shifts, A/V delay, chapter
snapping, and picture filters. The viewer also exposes fullscreen and audio-only
mode. The native player remains the playback clock for both windows.
The seven-pixel visual track sits inside a thirty-two-pixel invisible hit target
in the video viewer, making pointer entry and clicking easier without thickening
the displayed bar. When local interaction history exists, its noninteractive
white hotspot silhouette appears above the track.
Main-track hover follows the pointer; the enlarged track refines a fixed range.
Leaving both tracks closes the preview after 300 ms unless it retains keyboard
focus. The precision panel stays inside the viewer in fullscreen.

Controls appear on viewer hover, keyboard focus, or pending actions, and remain
visible on touch devices. A stationary fine pointer no longer pins the controls:
after ten seconds without movement they fade away, while pointer movement, keyboard
focus, or a pending action reveals/pins them. The top overlay provides
Fullscreen/Exit fullscreen, Audio only, and the caption/synchronization menu.
Blank video space performs no action. Play/pause and seek use typed, identity-bound
backend controls, never terminal input or browser audio playback.

## Captions and synchronization

For local video, caption discovery runs asynchronously beside picture preparation.
Mariana first checks the media directory for an exact same-basename `.srt` or
`.vtt`, then a language-suffixed match such as `Movie.en.srt`. It also accepts
matching `.ass`, `.ssa`, and text `.sub` sidecars by converting them through the
managed FFmpeg tool. FFprobe also enumerates embedded **text** streams so the
user can choose alternatives even when a sidecar exists. Ordered preferred
languages rank first; without a language match, sidecars precede embedded tracks,
then default and forced flags break ties. Only the selected usable track is
decoded. The same first-usable embedded-text check applies to a supported finite online container
through its private bounded loopback handle; remote references never enter the
renderer contract. Bitmap subtitles such as PGS/VobSub require OCR and are not
treated as text. Discovery failure is nonfatal and never delays or interrupts audio
or the first picture window.

The main viewer also loads one explicit UTF-8 SRT or WebVTT file for the current
media. Files are limited to 2 MiB, 20,000 timed cues, and 1,000 plain-text
characters per cue. Markup and control characters are removed before the renderer
receives only active cue text, safe labels, language/codec/disposition information,
opaque selectors and origin (`sidecar`, `embedded`, `manual`, `provider`, or
`provider-generated`)—never caption paths or provider transport references.
A manual load is authoritative over an
in-flight automatic result. Loading refuses to overwrite an existing track; use
**Replace CC** or `captions replace <file>` when replacement is intentional. The
Mini-player can show/hide and shift a track loaded from the main viewer or command
line.

`captions tracks` lists alternatives after a supported video has been opened;
`captions select <number>` chooses from that current revision. Desktop selections
carry both the media identity and catalogue revision. `captions language en hi`
persists ordered preferences; two- and three-letter codes are accepted, including
region subtags such as `pt-BR`. Up to five codes are allowed; common equivalents
are normalized (`en` → `eng`). `captions language auto` clears language preferences.
`captions auto` forgets the current file's explicit choice and rediscovers tracks.
All are available in **Captions & sync**; selection does not seek, pause, or
restart the audio decoder. Positive caption offsets display text later (±60,000 ms).

Local discovered-track selections, show/hide state, and caption offsets persist in the
existing user settings under `captions`. Up to 128 recent explicit choices use
hashed media identities, opaque track selectors, and a size/mtime file-change
guard—not file paths or secret URLs. This guard is not a cryptographic content
identity: moved or modified media may need a new selection. A missing/changed
saved track produces a visible message and no substitute; choose a listed track
or Automatic to recover. Manual file loading and Clear remain session-only;
Clear does not erase the remembered choice. Explicit preferences survive upgrades.

Discovery scans at most 1,024 directory entries and exposes up to 32 candidates.
One background worker holds one active and one latest pending request; new choices
cancel stale work. FFprobe/FFmpeg calls have 15-second timeouts and bounded output.
If the caption worker cannot start, its pending work is discarded, existing
captions and their display settings remain available, and a caption-only error is
shown. Video preparation continues. There is no automatic retry loop: select a
track or choose Automatic again to make another attempt. An unstarted worker is
never retained for shutdown to join.
Caption FFprobe output is capped at 128 KiB while it is received, not merely
checked after an unbounded capture. Cancellation is checked every 25 ms while
the probe or its output is pending, including a probe that closes stdout before
exiting. Termination is followed by bounded child reaping and reader cleanup.
Temporary conversion files are removed; shutdown cancels and joins caption work
within a shared 15-second deadline. Failed extraction or preference saving retains
previous captions where available and never interrupts playback.

Native-format acceptance exercises MP4 `mov_text`, Matroska SubRip/ASS tracks,
ASS/SSA and text MicroDVD sidecars, same-basename precedence, explicit alternative
selection, language metadata, and persisted selection/visibility/offset after
service reload. These are actual managed-FFmpeg extraction tests, not a claim of
packaged or public-provider subtitle acceptance. MicroDVD is frame-timed text;
bitmap `.sub`/VobSub is still excluded from text-caption support.

`avsync [status|set <signed-ms>|shift <signed-ms>|reset]` adjusts presentation
timing without restarting or seeking the authoritative audio decoder. A positive
value means audio is later than picture; Mariana therefore advances the muted
picture by that amount. A negative value makes audio earlier than picture. The
offset is bounded to ±5,000 ms. Audio/video synchronization remains scoped to the
current in-memory media occurrence and resets on a track change or restart.

### Provider caption tracks

For YouTube and existing extractor-supported finite video pages, Mariana retains
supported `subtitles` and `automatic_captions` references already supplied by the
video resolver. The [extractor metadata contract](https://github.com/yt-dlp/yt-dlp/blob/master/yt_dlp/extractor/common.py)
distinguishes provider subtitles from provider-generated captions. Mariana keeps
that distinction in labels and the public `source` field; it does not generate
or translate captions itself. One WebVTT (preferred) or SRT encoding per supplied
language/kind is exposed, up to 32 alternatives. Some extractors do not supply
subtitle metadata during ordinary video resolution; such sources still require
a manual local subtitle file. No extra scraping or catalogue-download flags are
enabled to manufacture missing alternatives.

Opening video lists available tracks but **does not fetch provider captions**.
Use **Captions & sync → Caption track (select to fetch)** or `captions tracks`
followed by `captions select <number>`. Selection explicitly downloads that track
on the existing bounded caption worker. It does not seek, pause or restart audio.
Provider choices, enabled state and timing remain session-only; restarting,
rediscovering or refreshing a provider catalogue never silently grants another
caption request. Local Automatic and language preference controls retain their
existing behavior and do not enable online retrieval.

Caption URLs and headers exist only in private, ephemeral video-resolution
objects. Neither `MediaRef`, queue snapshots, preferences nor renderer projections
receive them. Selectors bind the current media occurrence, catalogue revision and
exact transient reference; late responses after a new choice, media change, clear
or shutdown are rejected. Failed retrieval keeps prior captions. After a failed
provider selection, choose **Audio only**, then **Video**, and select a caption
track again. This refreshes the YouTube resolution rather than retrying a
known-failed reference indefinitely. Choosing Video while it is already ready
does not force a refresh.

Explicit retrieval reuses the public-address-pinned transport, hostname-verified
TLS, redirect validation and narrow header policy. Private network destinations,
URL user credentials, cookie/authorization headers, HTTPS downgrades, compressed
payloads and unsupported response types are refused. Redirects are limited to
three, socket operations use the existing five-second timeout, and transfer has
a fifteen-second cooperative budget checked between operations and again after
connection setup, before sending a request. OS DNS resolution cannot be
interrupted by this transport, and an in-flight socket operation can take up to
its timeout. The budget is therefore not a strict wall-clock completion guarantee;
late connection completion closes the connection without sending a new request.
UTF-8 text is held only
in memory with the same 2 MiB, 20,000-cue and 1,000-character cue limits. There is
no caption file download, persistent caption cache, online-account setup or new
command family. Public-provider availability and packaged/native readability
remain separate acceptance work; mocked transport and component tests do not
establish that a provider will serve a particular track.

Online subtitle-database lookup, requested translation, bitmap-subtitle OCR,
and online-container multi-track selection remain pending.
Online database lookup will require an explicit network action and
provider credentials because it discloses a media fingerprint or title; it will not
be silently coupled to local playback.

Paired browsers have separate [video quality controls](PUBLIC_WEB_SESSION.md#video-on-a-slow-connection).
The standalone terminal viewer renders up to 1920 × 1080 at 25 fps when the
window is large enough. It lowers the rendering budget if it falls behind.

Preparation is asynchronous. Desktop conversion prepares an initial six-second picture
window around the current position, then prefetch twenty-second windows with
two-second overlaps. A distant seek cancels obsolete work and prepares a
new window at that position. Paused playback stays paused and prepares at most
the current and following windows. A paused seek within a window overlap keeps
the existing picture. During playback, a prepared successor replaces the current
window near its end.
Each window has an explicit source-timeline offset, subtracted by the renderer
when following the backend clock. Converted local windows use accurate input seeking and
H.264 conversion at up to 1280×720/30 fps, an ultrafast low-latency preset, a
two-second keyframe interval, fragmented MP4 output, and two threads. Fragmented
output avoids the separate end-of-encode metadata relocation performed by
`faststart`; longer overlapping windows reduce source swaps while keeping work and
cache size bounded. The scaler keeps small sources at their native size. If the
audio clock runs past the picture being prepared, the worker retries at up to
640×360/18 fps and keeps that lower output load for the current opening. An
18-second catch-up budget applies across attempts at an advancing playhead. An
explicit seek to another position starts a new attempt. If the worker cannot
catch up, the window reports a picture error and audio continues. Check
`video status` for preparation details. Long playback on physical Windows
hardware and hardware-accelerated decoding remain acceptance items.

Online files that need conversion use the short rolling-window model. A backend-owned loopback
transport gives FFprobe/FFmpeg bounded range access to the selected remote video
track; the signed/provider URL and request headers never enter Electron or a
renderer projection. The first picture therefore needs only the current short
window, not a complete 80-minute file. A distant seek discards obsolete work and
prepares a fresh window around the authoritative audio position. There is no
image scraping and this presentation cache is not a permanent download.

Supported finite media runs for at most two hours and has input dimensions up to
7680×4320. Trailing windows have a 30-second encoding deadline. Each output has
a 32 MiB limit. A supported silent local video uses a backend clock. Unsupported
or oversized files, and source replacement during preparation, produce a
nonfatal picture error.

Online window transport is capped at 4 GiB over one presentation session, with
per-request deadlines and the same short-window output limits. Selected audio and
video tracks from one extractor response remain separate backend-only values. Only
video bytes are retrieved for picture; the existing backend audio decoder is
unchanged. Extractor selection requests at most 720p public HTTP file formats;
available formats remain provider-dependent.
Resolution is fresh on each video request. Expired/access-denied transport fails
with safe retry guidance, never signed-link output. A duration mismatch with the
active recording refuses picture instead of displaying a mismatched timeline.

The public-file transport validates and pins public addresses before connecting,
checks every redirect, verifies TLS hostnames, and does not forward provider
headers across origins. Cookie/authorization-dependent picture transport,
private-network URLs, DRM, HLS/DASH manifests, live sources, and providers that
ignore nonzero byte-range requests are refused. Media tools see only the random
loopback URL and a restricted protocol/demuxer allowlist, never the remote URL.

The application-owned `runtime/cache/video` area contains temporary video-only
windows under random handles. Local and online workers retain only current/next
windows and retry removal of obsolete files still open in the viewer, refusing
further work if the cleanup backlog exceeds six files. Owned temporary files are
removed on cancellation and normal shutdown.

Rolling windows now have small versioned ownership records with a nonblocking
operating-system lease per instance. Each record contains only random window
names and file identities, never source paths or provider references. The output
is exclusively created and recorded before encoding; FFmpeg writes its fragmented
MP4 to that already-open descriptor instead of reopening a pathname. Completed
and partially written windows from a crashed owner are therefore recoverable.

Recovery runs lazily on the picture worker, not during application construction
or on the audio/control thread. Each allocation examines at most 32 directory entries and uses
a 100 ms scheduling budget, checking the deadline between filesystem operations.
An individual slow filesystem operation is not forcibly interrupted. Active leases
are skipped without waiting. A retained scan cursor continues on later window
allocations so legacy entries cannot permanently starve newer records; shutdown
closes the cursor. This is bounded incremental cleanup, not a startup-wide
filesystem sweep. Each record
is limited to 8 KiB and eight windows, and no directory is recursively removed.

Recovery removes only a manifest-listed ordinary file whose device/inode and,
where available, birth identity still match. Symlinks, reparse points, hardlinks,
changed roots/files, malformed records, unmarked legacy windows, and unrelated
files are preserved. Windows removal acts on a verified delete-capable file handle;
POSIX removal is anchored to a verified directory descriptor with a final identity
check. This protects against normal replacement and link redirection, but the
cache is private application state—not a security boundary against malicious
same-account editing of ownership records or concurrent POSIX directory entries.

If a viewer temporarily prevents deletion, the record remains for retry. A worker
that exceeds shutdown's join budget retains its lease until it actually exits;
shutdown does not delete a window still being produced. This remains a disposable
picture cache, not a durable video library. Real FFmpeg preparation and native
Windows cross-process lease recovery are covered by focused tests; POSIX-native
filesystem and packaged acceptance remain separate evidence.

## Boundaries and synchronization

### YouTube source-quality switching

For finite YouTube media, `play current --video` / **Video** asynchronously adds
the selected original video-only stream. `play current --audio` / **Audio only**
removes picture immediately. Neither operation restarts/seeks the audio decoder,
changes the queue, or records a new listen. Picture joins the *current* audio
position after preparation; audio keeps advancing while picture loads.

For YouTube, the terminal prefers an original stream up to 720p and 30 fps
when available. With only higher formats it
can still use one of those. `video status` reports the selected picture height
when the provider supplies it. For online sources the decoded queue holds up to
32 frames or 64 MiB of RGB data. Local pictures use up to 12 frames or 16 MiB.
The terminal uses the active audio decoder’s identity to distinguish a seek from
uneven audio callback timing. `video status` reports picture decoder starts for
the current video revision, including its first start. When online frames stay late it can reopen FFmpeg
slightly ahead using its measured startup time. Frames wait for the audio clock.
Pausing or seeking during recovery targets the requested position immediately.

For a supported finite recording, the terminal viewer reads the original MP4,
M4V, MOV, WebM or MKV through a private range handle. The same path opens a
uniquely matched completed Mariana YouTube video download. Opening halfway through
starts the picture at the current audio position. The viewer decodes the selected
video track with FFmpeg. Mariana continues to own audio output, pause, speed,
effects, and queue transitions. The viewer never opens a second audio output.
Electron reads compatible MP4 and WebM files directly and uses rolling windows
when conversion is needed.

Native HTTP(S) media-page playback uses the installed yt-dlp extractor registry.
If a public URL has no dedicated extractor and the HTTP response is HTML, Mariana
also tries yt-dlp's generic extractor. The native picture transport accepts finite
direct file formats. For a completed recording that only offers segmented formats,
use `download-ml current mkv` or `download-ml <URL> mkv` to ask yt-dlp to save the
video to the configured downloads folder. Playback of the resulting file is local.
Live pictures, protected recordings, and arbitrary account-only streams remain
outside this path. The web player uses the browser's supported media formats.

The backend range cache contains original compressed picture bytes in RAM only:
64 MiB by default, adjustable from 16–256 MiB through `youtube video cache.memory
mib` in settings. Its idle expiry defaults to 600 seconds (30–1800 configurable
via `idle seconds`). Settings take effect on restart. One cache is shared by the
main and Mini viewers. The proxy gives the first block of a new range priority over queued continuation
reads. Cache hits return immediately even while another viewer is fetching a
miss. It retains the header and a small neighborhood around the newest decoder
range (two 256 KiB blocks behind and four ahead) when choosing which bytes to
evict. This uses actual file offsets, including variable-bitrate seeks. Old readers
cannot move the new cursor. One upstream miss can be in flight at once.
While picture is playing, spare transport capacity fetches consecutive blocks after
the most recent decoder range. The target is roughly fifteen seconds at average
bitrate, limited to 8 MiB or one quarter of the cache, whichever is smaller.
A paused viewer can still issue its own reads. A seek moves speculative work to
the new position after the current request completes. A 4 GiB source
size/transfer budget applies to one retained recording. No cache files, signed
URLs or cookies are written to disk. Source changes and shutdown clear the cache;
idle entries are cleared within five seconds of expiry.

Audio-only mode does not start picture retrieval. Returning to audio cancels
pending picture requests; up to one in-flight block may finish at the transport
boundary. Existing bytes remain briefly reusable, but no hidden video downloader
keeps following the audio. An uncached later position consequently needs new data.
There is no claim of instantaneous switching on an arbitrary connection or a
guaranteed network-bandwidth reservation for audio. The browser requests its own
decode buffer while picture is enabled and uses metadata-only preload when paused.

`media video-cache status` reports cached, downloaded, prefetched and reused bytes;
`media video-cache clear` drops retained bytes without seeking or stopping audio.
It can cancel a pending picture read; selecting **Video** again recovers it.
Transport resolution is reused for at most two minutes, subject to known expiry.
Renewed URLs reuse cached bytes only when format metadata, size and a strong ETag
agree. Without that validator, a changed URL starts a fresh byte cache. Changing
from an audio upload to a different music-video upload is not attempted: presentation
switching retains the same YouTube recording identity.

The host receives a short-lived loopback capability over the authenticated backend
channel. It strips that value before sending status to either renderer. The
existing `mariana-video` protocol validates the current handle/identity/revision
and streams only that capability, with no redirects, cookies or arbitrary request
headers. The renderer still has a muted picture element and the backend audio clock.

The main-window preload exposes video status and identity-bound mode changes,
plus narrow play/pause and seek intents for the overlay controls.
The Mini-player preload exposes video-status refresh, seek, caption controls,
A/V offset, and filters for both auxiliary windows. Its snapshot carries validated
current-video metadata and the sampling timestamp. Click the timeline to seek the
finite recording. It sends the selected position for the displayed media to the
native playback engine and updates from the next playback snapshot.
The existing Mini-player window shows a muted picture using the same clock follower
as the main viewer. Its playback/chapter/seek controls stay backend-authoritative.
It is always-on-top, resizable in video mode, and returns to fixed audio geometry
when the active media is no longer video. Closing still hides the auxiliary window.
The opt-in Windows development test passes a real synthetic local video through both
windows and verifies muted frames, backend-clock following, overlay geometry,
always-on-top/resizable video mode and fixed-size audio fallback. Public-provider,
physical display-scaling and packaged acceptance remain pending.
A private application protocol serves only
the current validated handle from the bounded cache, with byte-range support.
The desktop page allows media from `mariana-video://current`. The host still
validates the `current` host, active recording, and exact handle before serving
any bytes. Without the media policy entry, Chromium rejects the picture before
the decoder can read it and might keep retrying as new windows are prepared.
Renderer state contains no filesystem paths, provider credentials or signed URLs.
Converted windows contain only picture. Original files may contain audio and the viewer stays muted.

For finite online media, the same Mini-player offers **Download video** and
**Download audio** while picture is active. Video is the primary action and saves
MP4 with audio; audio is an explicit MP3 extraction. The buttons use a typed,
identity-bound backend request and a bounded progress projection, so download
percentage and transfer speed do not expose paths or signed media references.
Audio-only Mini-player mode offers MP3. Local files, live streams, unknown-duration
items, stale identities, blocked media, and non-downloadable sources are refused.

The video surface follows backend samples, interpolates fresh playing samples,
and corrects drift above 180 ms. Samples older than one second freeze picture.
This is an experimental synchronization policy, **not measured native A/V accuracy**.
Automated frame-clock checks and native FFmpeg preparation do not substitute for
long-running native output/latency measurement on each operating system.

The shared footer, main-video, and seek-enabled Mini-player timelines render the
real decoder buffer-ahead value from the authoritative playback snapshot. The
buffered band begins at the current position, ends at `position + buffered_seconds`,
and is clamped to the finite duration. It is queued decoded audio, not a claim that
the corresponding remote file bytes have been permanently downloaded.

Video and video Mini-player timelines additionally show a separate lower stripe
for the video element's actual `buffered` intervals. The upper stripe remains
queued decoded audio. Picture-buffer gaps are preserved, including after seeks;
a local source or a prepared transcode window is not assumed to be fully buffered.
Window-relative timestamps and audio timing offsets are mapped back onto the same
audio timeline used for seeking, then clamped to finite media duration. The footer
continues to show only authoritative audio buffering.

Measurements are event-driven, coalesced to at most four updates per second, and
limited to the first 64 browser intervals. Media/window/offset changes discard
stale measurements; error, empty and abort events clear them. These stripes report
presentation readiness, not download progress or permanently cached bytes. They
never seek, change playback, or add network requests.

Native buffer acceptance uses the current isolated desktop sources and a generated
45-second silent H.264/AAC fixture. It compares each main-viewer and Mini-player
stripe with the real element's `TimeRanges`, including its geometry, rather than
mocking buffered values. Positive/negative 500 ms audio offsets remap those ranges
without moving paused backend playback. The controlled Windows run passed at
760×520, 1280×820 and 1920×1080, with renderer zoom 100%, 125% and 150%, windowed and
fullscreen; audio-only fallback removed the picture-buffer stripes. The existing
pointer/precision-seek, muted-picture and no-terminal-write checks also passed.
Two earlier runs stopped at pointer-sensitive visibility assertions; the controlled
pass explicitly focused only the isolated fixture while other windows were left
untouched. This is not physical DPI, public-provider buffering, hardware A/V-sync
or packaged acceptance. Disjoint/window-relative edge cases also have deterministic
mapping tests; the native fixture does not establish every transport's behavior.

## Deferred milestones

1. Native synchronization acceptance, same-recording mode switching, source
   replacement/decoder failure cases, and online video-only sources.
2. Native public-provider acceptance, authenticated request transports, and
   resilience measurement for providers with slow or specialized range behavior.
   Rolling windows do not make this universal YouTube/web streaming support.
3. Persist per-occurrence presentation in mixed queues without changing recording
   identity, favourites or audio-only crossfade behavior.
4. Additional provider subtitle formats/catalogues, online-container multi-track selection, and an optional
   persistent presentation default.
5. Supported live HLS/DASH and verified DVR ranges, followed by temporal previews.

Defaults also apply to newly activated queue items. Explicit mode choices are
currently bound to the active in-memory media attempt; mixed-queue per-occurrence
mode persistence is not implemented. No universal source support, live recording,
DRM bypass, packaged acceptance or multi-platform A/V readiness is claimed.
