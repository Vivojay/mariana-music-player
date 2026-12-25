# Use the web player from another device

Start Mariana on the host. Use `web session --public` for Flow or `web session console --public` to start in Console. Both views use the native companion and can switch at any time. Plain `web session` and `web session flow` stay on this computer. Local trust flags cannot be combined with public access.

The host needs a [public relay client](LIVE_AND_DISCOVERY.md#choose-the-public-relay). Guests use a browser without an app or account. The hosted relay can see and modify HTTPS traffic, including tokens, library data and controls. Only use this with a relay and devices you trust. This is not end-to-end encrypted. Keep the exact invitation private, including the part after the hash.

1. Open the invitation on the other device. Enter a short device name and tap **Request access**.
2. Check the six-digit code on that screen. Type `web approve 123456 all` on the host with the actual code for your own device. For guests, choose a smaller set of rights. Device names are just labels.
3. Type `web devices` to list IDs. Use `web permissions 1 transport` to replace the rights for device 1. Its page refreshes with a new session, discarding private panels, pending commands, unsent text and video. Commands already executing can finish.
4. Use `web revoke 1` to disconnect one device. `web revoke all` disconnects every tab and invalidates the invitation. `web close` ends controller access. An open listening room keeps its own link. The relay stops after the last public route closes.

## Choose access

Each approval starts with current playback information. Use `view` alone for read-only access. Combine rights with spaces. For example, `web approve 123456 transport library queue` permits browsing, playback and queue edits. Each browser tab needs separate approval.

| Right | Allows |
| --- | --- |
| `listen` | Receive the current programme in this browser. No transport, file or library access is implied. Included in `all`. |
| `transport` | Shorthand for `playback seek skip volume` |
| `playback` | Play and pause. Add library to choose a recording, and queue for queue replacement or jumps. |
| `seek` | Seek, speed and replay |
| `skip` | Previous and next |
| `volume` | Player volume and mute on the host |
| `library` | Home, history, artwork, collections, similar tracks, Explore and lyrics |
| `queue` | Change queue order, repeat and entries. Adding indexed recordings also needs library access. |
| `favorites` | Likes, ratings and chapter preferences |
| `video` | Controller picture and captions. Include `library`. |
| `studio` | Studio views and supported FX, Pulse and deck controls. Include `library`. |
| `clips` | Capture frames and clips into the host's clips folder and change shared clip marks. Include `library`. |
| `console` | Additional player queries and printed output from allowed commands. This may include private media information. |
| `organize` | Create, rename and append to playlists, save racks with Studio, and change discovery schedules. Include `library`. |
| `online` | Use YouTube search with playback or queue permission. With `organize` also change Home discovery consent. Include `library`. |
| `downloads` | Save eligible current audio and look up missing covers on the host. Local cover lookup can write tags. Requires `library`. |
| `all` | All of the above. Reserve this for your own trusted devices. |

Both views enforce the same device grants. Console can submit permitted player commands such as `p`, `.next`, `seek +10s`, `volume 40`, `play 42`, `video open` and `fx status`. Some shared menus show commands that require other rights or the host. Unknown commands, arbitrary paths and URLs, account sign-in, microphone activation, installations, host administration and persistent paired command recall are unavailable remotely. Shared player, queue, discovery selection and effect changes affect everyone. To hear the programme on this device, choose **Listen here**. Speaker mute on the host does not mute this feed.

Use `web to 1 view console`, `web to 1 notice Hello` or `web to 1 services deny meters` to address one browser. `web help` lists the controls.

Invitations last 10 minutes. `web invite` replaces the link and cancels unapproved requests. Requests expire after three minutes. Complete pairing promptly after approval. **An approved, paired public device stays authorized until you disconnect it, revoke it or end the running session.** A sleeping phone is marked silent. Closing a tab can leave a silent entry, so revoke unused devices from `web devices`. Limit access to trusted tabs and grant only the permissions each needs. The host allows 16 devices including up to 8 pending requests.

A normal same-tab reload uses a one-use session storage ticket and rotates both credentials. It keeps the device, permissions and running job without resubmitting commands. A fresh invitation takes precedence. New tabs, blocked storage, a discarded page without a handoff, a stopped relay or restarting Mariana can require pairing again. A permissions change invalidates the old credentials immediately. Local-only sessions keep their existing expiry policy.

## Control the host from Flow or Console

When a [listening room](LIVE_AND_DISCOVERY.md#compare-the-controller-and-the-listener) is open, Flow labels the host clock and estimates the audible position on the selected listener. Seeking always operates on the host. Public Flow starts with **Follow Tune-in** active when a room is running. Switch to the host clock if you are using the host speakers. Local Flow starts on the host clock.

### Remember a phone across new links

Use `web approve 123456 transport library --timing phone` in the PC1 terminal with the actual six-digit approval code. Add `--timing phone` at the end of any grant that includes library access. Pick a different name for each device or output, for example `tablet` or `phone_bluetooth`. The host chooses the name (1 to 24 letters, digits, underscores or hyphens, starting with a letter or digit). Names are case-insensitive and one active approval can use each name at a time. Use the same name when approving a new link to recover the manual base and up to 200 song adjustments in the active host database. The browser-supplied device label never selects a saved profile. Approval is still required on a new link.

Without this option, adjustments stay in this browser for this site. A new tunnel hostname or clearing site data can start with empty preferences. If storage is blocked, settings last only for this page. A named profile takes precedence over browser preferences.

### Listen and watch in one tab

1. Start `web session --public`. Approve your device with `web approve CODE all`
   or `web approve CODE transport library video listen`. For a local trusted
   session, use library sharing and session approval with output sharing.
2. Tap **Listen here** once in Flow or Console. A browser may ask for a second
   tap to start media playback. Use the volume slider in **This device** for
   local loudness. The transport volume control still changes the host.
3. Select **Video** or type `video open` in that tab. If a separate Tune-in
   page is playing on the same device, stop it to avoid hearing two copies.
4. **Stop listening** returns to the host-speaker display. Closing the picture
   returns the listener to audio only. `web revoke ID` withdraws access.

The host combines the programme mix, including the listener rack, with the
inspected picture into a single fragmented MP4. Short authenticated responses
append to a single browser decoder. Playback uses the browser media clock.
Normal position updates never seek that stream or change its playback rate.
The output buffers behind PC1. A seek, new item, rate change, picture toggle
or explicit quality change can open a new stream. Auto begins at 720p on a
public link or 1080p locally, with 360p for data saving. It backs off after
repeated stalls. Each active device consumes encoding time and upload capacity.
Try 360p if the connection is constrained. Browsers need MediaSource for AAC
and, for picture, H.264. The independent audio-only room remains available.

### Video controls and buffering

The video toolbar uses icons for playback, ten-second skips, sound, captions,
the mini player, system picture in picture, full screen and close. Buttons
retain keyboard access, tooltips and screen reader names. Numerical speed and
quality are visible. The headphones button **Listen here** starts this device.
The speaker icon controls the host. Use **This device** for local volume.

Open **Picture, captions & sync** during combined playback to see the quality
limit, buffered seconds, last request time and rebuffer count. Request time
includes encoder wait. The normal starting reserve is 3.5 seconds on a public
connection or 1.75 seconds locally. This adds some delay behind PC1. After a
real underrun the player rebuilds a larger reserve up to six seconds. A single
read can collect up to four available fragments without waiting to fill a
batch. Manual resolution stays pinned. Auto can lower its limit after two
underruns. Sustained throughput below the encoded bitrate can still interrupt
playback.

With sound on PC1, compatible browsers append adjacent, authorized picture
windows to the same video element timeline. Seeks outside the buffered range,
codec changes and browsers without compatible MediaSource support may still
need a fresh video source. The separate audio-only Tune-in stays read-only.

### Match lyrics to the audio on this device

With **Listen here**, timed lyrics follow the local playback position and
keep the recording adjustment. Use the steps below only when listening in
a separate Tune-in tab.

1. Use `live start --info` and `web session --public` from one running host. Open both fresh links as separate tabs on the same phone in the same browser profile. Confirm both use the same HTTPS hostname. Tap **Tune in**, then open **Lyrics** in the approved Flow tab with library access. **Timing** shows **this browser** when automatic measurements arrive. The estimate changes with the output buffer. It adjusts the lyrics and estimated position only. **Versions** lists alternate lyrics and refresh.
2. For different browser profiles or devices, tap **Link timing to Flow** on Tune-in. In Flow open **Lyrics → Timing → Device delay & timing code**, enter the eight-digit code and tap **Link**. Re-enter it after a controller reload. It grants no control permissions.
3. A saved manual base overrides automatic measurement. **Auto** clears the manual value and code. **Linked estimate** means the explicit code is in use. **Room target** is a fallback of 1.8 seconds when there is no recent sample. Samples expire within five seconds and are never saved as a permanent device delay. Use **Set delay** with the complete measured delay, for example `5800` for 5.8 seconds. **Unlink** removes an explicit code. Uncheck automatic sync on Tune-in or select the host clock to stop following this browser’s output.
4. Use **Earlier** or **Later** for any remaining song-specific error. At normal speed, with zero PC1 correction, a 5800 ms base and a −200 ms song adjustment make the words appear 5600 ms behind PC1. At double speed the base spans twice as much song time. The song adjustment stays in media milliseconds.

With Auto and both tabs on the same managed site, Tune-in reports the estimated audio frame at the output about every 60 ms while the browser permits it. Flow follows that frame between server responses. It can change lines and word highlights within the current track, ease small timing corrections and follow a new buffer delay in either direction. It stops advancing on a stale host clock. A background tab may report less often. If you see **room target**, check that the two tabs share the same hostname and browser profile, or use the code. The code sends delay estimates through PC1 and is less precise.

Auto follows playback timing. It cannot tell if the lyric file itself is early or late, or measure speakers beyond the browser output. For a small remaining error, open **Device delay & timing code** and use **20 ms earlier** if the words arrive late or **20 ms later** if they arrive early. **Reset** clears this song’s trim. Choosing Auto keeps the trim.

PC1 uses the previously saved recording or chapter correction, defaulting to zero. Explicit `lyrics offset` commands still edit that shared recording correction. The timing panel changes only this device. With no room, the Tune-in delay does not apply. No listener audio is embedded or automatically started on the control page.


On your own phone, open the exact link from `web session --public`. After confirming its six-digit code on PC1 with `web approve CODE all`, use either view. To replace the rights on an existing connection, run `web devices`, then `web permissions 1 all` using the actual device number. The tab reloads with the replacement rights. For a smaller grant use `web approve CODE transport library queue`. Add `favorites` for Like and ratings, `studio` for effects or `console` to see command output.

- With library access, the player shows the host’s current cover. Tap it to enlarge it. **Save artwork** saves the displayed image in this browser. The decorative sleeve is the fallback when no cover is available. Use `thumb status` on the host to inspect automatic lookup. `thumb enable` opts in to automatic provider artwork.
- With `library downloads`, **Download artwork** requests a missing cover through the desktop lookup and can embed a tag in a local file. **Download audio** uses the desktop MP3 queue on the host for an eligible finite online item. Confirm only for media you have permission to save. The request is tied to the current playback occurrence. Changing tracks invalidates a pending selection. Playback remains on the host. No browser-supplied URL, format or path is accepted. Local sessions require library sharing and use normal host review.
- In **Local library**, scroll through results directly in the workspace. The search bar stays below the navigation on compact screens. Search returns to the first result, and the up arrow returns to Now playing. **Show more** is available if automatic paging stalls.
- For timed lyrics, **Earlier** subtracts 100 ms, **Later** adds 100 ms and **Reset** clears just the local song adjustment. The range is ±60 seconds. Plain text has no timing controls.
- Tap **Lyrics** during playback. The panel requests the current recording once, follows track changes, and offers available versions and a refresh button. Closing it closes this tab's view. The same host resolver handles `lyrics current`, `lyrics search TITLE --artist ARTIST`, `lyrics pick 1`, `lyrics offset +100` and `lyrics hide`. A provider may have no match. Explicit lookups may send title and artist to the configured provider.
- Enter `/ys "@yeatmusical" 15` to play or `queue ys "Daft Punk" 5` to append. Choose a row in this browser. A single result goes straight to the requested action. A result list belongs to one tab and action, expires in five minutes and can be used once. Starting another multi-result search replaces it.
- Use `playlist create "Road trip"`, then `playlist add "Road trip" media 4 7`. Use current library numbers. Rename with `playlist rename "Road trip" "Drive"`. Delete and clear stay on the host.
- Try `home search language:de`, `home details wfmu` or `artist search Daft Punk` from Console. Artist search needs online access.
- Control host EQ with `eq band 1000 -2`, `eq deesser gentle` or `eq preset apply "My mix"`. Saving a preset also needs organize access. Host EQ affects the speakers. The shared FX rack can also reach the room.
- To see video on your phone, grant `library video` along with any other needed permissions and play a supported recording with a video stream. In Flow choose **Studio → Show current video here** or enter `video open` in that browser’s Console. Use `video status` or `video close` there. The muted picture follows the linked Tune-in clock when available and the host otherwise. Lyric adjustments remain independent.
- Use **Studio** to edit the shared FX rack. Run `fx preset wide-stereo`, `fx add level-trim`, `fx save travel`, `fx load travel`. Deck controls require a running bridge. Have the host perform initial Mixxx setup.
- Open **Commands** for schedule and mix shortcuts. A draft can be edited before submission. Use `recall off` to stop remembering new commands in this public tab. `recall clear` clears tab history. Private terminal history stays on the host.

An anonymous Live Room has no controller actions. Use `live start --info Evening` at the host for a read-only progress panel and adjacent queue entries. The host controls whether these details are shared and whether listeners hear the rack. The public session and the room have different invitations on one managed hostname. A room URL only grants listening. The web page shell is visible on the same hostname, but browser access still requires the separate invitation and approval. Share only the full `/r/…/` link with listeners. Keep the link containing `#pair=` private.

### Video on a slow connection

For the host-speaker path, choose **Quality** in the video panel. **Auto** starts public links at 360p
and local links at 1080p. Two fast segment transfers can raise it one step.
It steps down after a slow transfer and keeps a recovery margin. Browser
data saving keeps Auto at 360p. Choose 360p, 720p or 1080p to set a limit
for this viewer. The size next to the selector shows the decoded picture.
A change affects newly prepared segments. Allow one or two segments for
the transition or close and reopen the picture after the next status update.

With device listening off, Flow and Console receive silent H.264 video. HD preserves typical film
frame rates up to 30 fps and fits within 1280 × 720 or 1920 × 1080 without
enlarging smaller sources. The 360p option uses up to 640 × 360 at 20 fps.
Persistent encoder delay can trigger a smaller catch-up picture even with
a manual choice. The first segment covers up to six seconds, later ones up
to eight seconds, with two seconds of overlap. For unmodified local video
use a compatible desktop decoder. The file on disk is unchanged.

The browser may fetch one upcoming segment while the current one plays.
Only the host can promote it for display. A seek or changed track invalidates
stale frames. If the host state read fails, the tab releases the video and
captions and waits for fresh authorization. An interrupted video read retries
with backoff. No command needs to be repeated.

If **Host time stale** appears, the latest host clock sample is old.
This message alone does not identify an audio dropout. If stalling persists,
close the picture from the paired Console with `video close` and compare
Tune-in alone with both tabs open. Check `live status` and `web status`
on the host. Remove private links and codes before sharing any output.

### When the connection drops

Use `web status` or `web devices` on the host. A public controller polls for state. After 15 seconds without an authenticated request its badge changes from **connected** to **silent**. That can mean the phone is asleep, the browser is in the background or the route is down. Approval survives silence. Use `web revoke ID` to remove it immediately.

- **Invitation inactive** with an otherwise working route means you can use `web invite`. Opening a new invitation cancels no approved devices. Generating it cancels pending requests.
- **CHECK WEB LINK** means the latest check from the host failed. Every 30 seconds while the managed tunnel runs, Mariana makes a small HTTPS request to a separate random path. It checks a random reply for this session without sending the invitation, any device credential, room URL or media. Local DNS or TLS problems can cause a warning even when another network still works. A successful check cannot guarantee reachability from every phone. The check never renews a device or changes access.
- `web invite` checks the existing public route before rotating the invitation. A failed check leaves existing grants intact. If both managed routes stay unreachable, enter `web close` and `live stop` on the host, then restart the desired services and share the new links. A relay process exit ends both managed routes. Mariana does not automatically republish a running session or transfer its credentials to another provider.

Flow and Console freeze controls and retry a failed state read after 0.5, 1, 2, 4 and 8 seconds. Public sessions keep retrying reads every 16 seconds until access returns or the host denies it. Coming online can bring the next attempt forward. No player command is automatically repeated. A temporary plain-text error page no longer appears as a JSON exception. The browser discards stale video frames and captions while waiting. Denials and revocations end access immediately. Check the host before manually repeating any write whose result is unknown.

### Manage live layers and saved racks

Open **Studio → Effects** and select a layer. **Replace layer** keeps its position
and bypass setting. **Replace rack** starts over with one preset. **Duplicate**
inserts a copy directly below the selected layer. The rack holds up to four layers.
**Undo edit** restores the last live layer state. Open **Saved racks** to see
the order before loading, create a named copy, update, rename or delete a set.
**Deleted racks → Restore** recovers the latest removal without changing playback.
Layer editing and loading require Library and Studio. Changes to saved files also
require Organize. The same commands are listed in [Sound design](SOUND_DESIGN.md).

### Watch and control a recording

Use `web approve CODE transport library video listen` for the phone you trust.
Open **Video** from Now Playing or use **Studio → Show current video here**.
Tap the picture to hide or restore its controls. The transport bar stays in fullscreen. Seek, volume, mute,
speed, play and queue navigation act on the host under the device's grants.
The scrubber shows the host playhead. Framing, filters, subtitles and fine
tuning apply to this screen. Select **Picture, captions & sync** to adjust them.

With device listening active, audio and picture use one clock. With it off,
choose the matching clock for the separate picture.

- **Auto** matches the silent picture and its subtitle clock to the most recent
  measured Tune-in delay. Enable clock sharing in Tune-in. Keep both pages in
  the same browser profile on the same managed hostname. If the browser
  isolates tabs, enter the listener code in Lyrics. A saved lyric base or
  song adjustment affects lyrics only. The clock works with Lyrics closed.
- **PC speakers** follows the source when you can hear it directly.
- **Tune-in on this device** can use the room target as an estimate before
  measurements arrive. Check the time under the picture. A measured delay
  can span multiple segments. Expired samples and obsolete playback clocks
  are discarded. Device output latency and wireless headphones can still
  leave a small error. Use **Fine tuning → Picture** to advance or delay
  just this display. Nothing in these settings seeks the audio.

**Mini** floats video in the tab or opens a compact transport for audio.
Scrolling below the video docks it automatically. **Restore** brings it back.
**PiP** requests a system picture above other apps where available. A browser
may require a tap or restrict background playback. The system video surface
may omit custom overlays and captions. If PiP is unavailable, Mini stays in
the page. Leave the Tune-in tab open for sound. Revocation closes the picture.
