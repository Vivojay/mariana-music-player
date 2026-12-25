# Mariana Live, Discover and quick capture

## Host a listening room

Keep using `live start` or `live start --info` for an anonymous, read-only
link. This view shares the device panel and regional settings with Flow.
It serves audio and permitted metadata only. It cannot pair or control PC1.
For sound and picture together, use [one approved web tab](PUBLIC_WEB_SESSION.md#listen-and-watch-in-one-tab).
That path works without a live room. A separate public listener can remain
connected while you watch in Flow.

Use a native Mariana prompt on the computer playing the music. The host needs FFmpeg with libmp3lame. The listener needs a current Web Audio browser.

1. Play something you can broadcast. For a private test, type `live local After Hours`, open the printed loopback link on the same computer and press **Tune in**. Wear headphones to avoid hearing the delayed copy over your speakers. Type `live stop`.
2. Mariana offers the optional Cloudflare client during first setup and at the first public command. Accept on the host or use an existing [relay](#choose-the-public-relay). Only enable public access if you trust the relay operator with your stream and session traffic.
3. In Mariana type `live start After Hours`. The title is optional. Share the entire HTTPS listener link, including the path. Anyone with it can listen and pass it on. No account, app, invitation approval or Mariana installation is required on a listener device. There is no directory listing.
4. Use `live status` to recover the link. `live stop` closes the room, and a fresh start generates a different link. A disconnected relay ends the room. Start again to publish a fresh link.

The **ON AIR** badge is a reminder that speaker volume, mute and microphone ducking leave this audio running. Pause or stop the room to interrupt it. The listener can still play a few buffered seconds. The room sends programme audio from the native player, including crossfades. It has no microphone input, chat, controller, full system audio or library API. Any recording or microphone content mixed into the programme itself will be audible. Music in another app does not enter this bus. Programme audio leaves the machine only after a public start or a separately configured relay. There is no recording archive on this server. Treat a public link as public even when you only send it to one person.

The host keeps twelve seconds of 128 kbps MP3 in memory, split into 480 ms blocks. Each listener uses about 58 MB per hour of host upload for audio plus timing data and protocol overhead. Adjacent blocks supply decoder context. The browser trims the first block to aim for a common point **1.8 seconds behind the host**. Network jitter, device audio latency and suspended browser tabs can move the actual delay. This target is an estimate, so simultaneous playback through nearby speakers can still echo.

### When the connection is slow

A delayed block can briefly interrupt audio. The listener keeps its existing
stream and adds up to six seconds of scheduling margin above the usual
1.8-second target. The phone displays **extra buffering** while using this
margin. An uncertain status sample alone cannot reset the player. A genuine
seek, a long suspension or a missing block can still require a new join.
A burst of seeks gives the host time to settle.

If the phone runs out of sound, it collects two complete decoded blocks before
resuming. A second or third interruption within 30 seconds raises that to four
or six blocks (0.96, 1.92 or 2.88 seconds of sound). A short fade at an exposed
edge limits clicks. Continuous blocks play at their original speed without
a fade between them. The actual delay includes time spent waiting for data.
A relay error alone cannot signal a seek. The listener checks the current room
revision and the oldest available block before discarding its queue.

Use **Re-sync** once after the link improves to try the normal delay again.
A linked Flow tab follows the listener estimate, including the extra margin.
Without timing linked, the room target is only an estimate. Controls on the
host remain independent. The browser discards its added margin on stop.

### Troubleshoot a listener link

`live status` shows the listener room and `web status` shows the separate controller. **ON AIR** means the host is sharing. A managed public room checks its route from the host every 30 seconds, including when no listener has joined. The HTTPS check uses a separate random path and a small random response. It shares no listener link, programme data or credentials. **CHECK LIVE LINK** means this check failed. DNS, TLS or reachability can differ between networks. A failed check alone neither stops the room nor proves that everyone has disconnected.

If a listener loses access, tap **Tune in** again. A missed metadata update hides stale information while healthy audio keeps playing. If **LIVE OFFLINE** appears, read `live status`. Use `live stop` to close a remaining room or clear the notice. Start again with `live start` for audio only or `live start --info After Hours` to share titles and progress. Distribute only the new URL. An unused listener link has no three-minute timeout in Mariana. A relay can still go away at any time.

### Compare the controller and the listener

Flow controls the host clock. Its second readout estimates the Tune-in position from playback speed and the measured delay when available, otherwise from the room target. At normal speed, if Flow shows the host at 1:00, expect to hear about 0:58. The two tabs do not exchange invitations, device credentials or audio. A listener can use **Re-sync** to discard its own queued audio and rejoin without moving the player or other listeners. Large stalls and manual transport changes automatically invalidate stale playback. A seek can introduce a short gap. Ordinary end-of-track transitions keep the previous audio tail.

The Tune-in delay estimate compares the playhead scheduled in Web Audio with the host's programme frame counter. The host samples the playback clock outside the sound callback and only attaches track markers when sharing is enabled. A listener sees the title and neighbours for the audible position. Before joining, the preview shows the current host track. With audio only, numeric stream timing is still needed to follow playback. No track information accompanies it.

To [match Flow lyrics to this listener](PUBLIC_WEB_SESSION.md#match-lyrics-to-the-audio-on-this-device), open the two managed links in the same browser profile. Tap **Tune in**. Leave **Sync lyrics in Flow on this browser** checked. The listening tab sends the estimated audible frame and delay on a room-specific browser channel. Flow uses a short window of timed cues to update lines and word highlights between server responses. It leaves the playback rate, audio buffer and host lyric offset alone. An approved controller can include the estimate in its state reads. No audio, invitation, library or access token crosses that channel. Uncheck the box to stop. A separate **Link timing to Flow** option sends an eight-digit code, random sender key and delay samples in audio request headers visible to the relay. Use that option when automatic timing is unavailable. Speaker and Bluetooth latency may still require a small manual correction. Neither timing method moves audio. Keep your controller invitation private. The commands `room`, `jam` and `broadcast` remain independent.

### Show track details and hear effects

Try `live local Demo` and expand **Media info**. The listener clock follows the scheduled audio while playing. Live or unknown durations show elapsed time. Queue neighbours describe adjacent positions around the current occurrence. Shuffle, repeat or queue edits can change what plays next.

Public rooms start with audio only. `live start --info Demo` shares the current title, artist, album, source, progress and up to one neighbouring title on each side. This can reveal local filenames for untagged songs. The relay and anyone with the link can read these fields. `live info on` and `live info off` change the current room. Previously viewed information cannot be recalled. `live local --private Demo` hides details in a preview. The listener can only tune in or stop their own audio.

At the host enter `fx preset wide-stereo`, then `fx add level-trim`, then `fx status`. Each `fx preset` replaces the rack. Use `fx add` for each additional layer, up to four total. Compare `live fx off` and `live fx on` after a few buffered seconds. The room applies the active layers and Pulse on an independent encoder-side processor. Its delay buffers and Pulse timing start fresh. Monitor EQ, speaker mute, mic monitoring, isolated stems and speaker ducking stay local. If processing fails, `live status` reports the dry fallback. Heavy effects can cost extra CPU. The original broadcast and capture feeds are unchanged.

### Choose the public relay

The normal commands are `live start --info Demo` for Tune-in and `web session --public` for control. Either can start first in one Mariana process. They share a single managed relay, even when no listener has joined. Keep the complete links separate. The listening room uses a random path. The controller still requires a private invitation, host approval and a per-device grant. An existing self-hosted `MARIANA_LIVE_ORIGIN` remains independent.

Set `MARIANA_RELAY` in the host's environment before launching Mariana. This option affects only managed public links.

| Value | Clients on the host |
| --- | --- |
| `tmole` | Use the installed Tunnelmole client. |
| `cloudflared` | Use an installed Cloudflare Quick Tunnel client. |
| `auto` (default) | Try installed clients in order, Cloudflare first and Tunnelmole second, only when opening the first route. |

Use a relay only if you trust its operator with the shared traffic, including controller tokens. [Quick Tunnels](https://developers.cloudflare.com/tunnel/get-started/quick-tunnels/) are temporary and have no uptime guarantee. Neither device needs a Cloudflare account. Set a single provider to prevent fallback.

### Set up the host client

Source and packaged hosts use the same setup. During interactive onboarding, choose **y** to preinstall cloudflared or press Enter to defer. Starting a managed public link in an existing installation offers setup if needed. Run `tools setup` to retry after configuring the media tools. These prompts never start public sharing by themselves. Local playback and guest browsers do not install a client. Headless launches need an existing client.

The installer first looks for an existing client. Otherwise it downloads a matching [official release](https://github.com/cloudflare/cloudflared/releases/tag/2026.12.2), checks the file length and SHA-256 against the pinned GitHub asset metadata, then checks the executable version. It stores the client under the active profile’s `tools/public-relay` directory without administrator rights, a background service or PATH changes. Windows can retry a failed Python connection using the system curl with TLS verification. Unsupported platforms can provide cloudflared on PATH. A failed download leaves playback available. An installed [Tunnelmole](https://tunnelmole.com/docs/) client is the fallback in automatic mode.

Before showing a managed link Mariana requires two consecutive HTTPS requests from the host to return fresh, exact random answers. No room URL, audio or credentials are used for these checks. Windows can retry a Python certificate validation error with the system curl and certificate verification enabled. A failed first route has at most two launch attempts. A failed additional route leaves the existing service alone. A host check cannot guarantee connectivity from a different network or future availability.

If the relay answers “no matching domain”, waiting for device approval will not fix it. Check `live status` and `web status`. If both routes stay down, close both before restarting. Use only the fresh links. Terminating the shared process ends both services. Stopping just one service leaves the other running.

### Self-host the HTTPS endpoint

If you already operate a public host with HTTPS, point a **dedicated** reverse proxy at the listener service on that same computer. For example, using Caddy with your own DNS name and reachable HTTPS port, a site block can be as short as

```caddyfile
listen.example.org {
    reverse_proxy 127.0.0.1:48761
}
```

Set `$env:MARIANA_LIVE_ORIGIN = 'https://listen.example.org'` in PowerShell before opening Mariana. Replace the example hostname with your own. To change the local listener port, set `MARIANA_LIVE_PORT` and change the proxy to match. Only `live start` uses this origin. `live local` always uses a random loopback port. Never proxy the pairing service. This option requires a route to your host. Software licensing does not cover connectivity, DNS or hosting costs.

## Discover music

- Try `explore Simar`, `explore open 1`, `explore next` and `explore back`. Pick a name using its disambiguation, country and catalogue identity. Go through a release group to a specific edition and disc. Each album has play and queue commands. Use `album play ALBUM-ID --tracks 2` for one track. The player resolves availability separately.
- `explore local NAME` searches tagged albums and tracks without sending a query online. Regular `explore NAME` sends the search terms to MusicBrainz. `explore apple NAME` requests the configured Apple storefront. Set `MARIANA_APPLE_COUNTRY` to `IN` for India. Apple results are limited to 200 per query and provide discovery links. Catalogue metadata does not supply an Apple Music audio stream.
- Use `web session flow`, connect with **library access** on your own computer, then type `web approve share` in the host terminal only after verifying the paired tab is yours. This trusts browser commands and shares output. In **Discover**, use the search bar or **Explore current artist**. The artist page provides follow, release types, editions, credits and track lists where indexed. Console has the same controls under **Discover music & capture** and understands `explore` commands. The two views share your page stack.
- `web revoke` returns to per-command review and clears the visible catalogue. `web close` ends pairing. The host uses its regular playback prompt with **WS waiting** or **WS connected**. A connected tab may still require approval.

## Local ducking

Native playback starts with input activity detection enabled. `duck status`, `duck off` and `duck on` affect this run. When an input is active the local gain falls to 25% over 140 ms and returns over 480 ms when all inputs stop. Detection may add a polling interval. Keeping a recording session open in a muted call can keep ducking on. A manual volume setting remains independent. No microphone samples are requested by the detector.

- Windows checks active WASAPI capture sessions. macOS uses the Core Audio process input flag where available. Linux needs PulseAudio or PipeWire with JSON-capable `pactl`. Monitor sources are ignored. Unsupported probes leave playback at normal gain.
- Android and Wear OS use recording configuration callbacks for the activity's lifetime. Audio focus, call policy and device firmware can still interrupt playback.
- The portable web player observes its own speech and effect capture. On iOS the local Web Audio path can apply gain. Direct remote media may ignore programmatic volume. On watchOS the player observes audio session interruptions. The OS may suspend playback entirely. These signals cannot report every other app's microphone state. Each device reacts to its own input signals.

## Quick capture

Use **Studio** in paired Flow or **Discover music & capture** in Console. Files go to the host's clips folder. In the host terminal try

| Command | Result |
| --- | --- |
| `clip last` | Previous 15 seconds, shortened near the start |
| `clip last 30` | Previous 30 seconds as MP4 for video or M4A for audio |
| `clip last 10 mp3` | Audio from the previous ten seconds |
| `clip start` then `clip save` | From the start mark to the current playhead |
| `clip snap` or `clip snap 1:20` | PNG from the source video at the current or specified time |
| `clip clear` | Clear marks without deleting exports |

The existing `clip range`, `clip export`, `clip share` and `clip link` remain available. Exports require FFmpeg and FFprobe and a seekable local file or eligible downloadable direct URL. A snapshot uses the source picture. Player overlays, subtitles and visual effects are excluded. Live streams and restricted provider media cannot be exported this way. For YouTube use `clip link`.

## Before publishing this change

Run `python -m unittest discover -s tests -p test_live_explore.py -v` and `node --test tests/web_explore.test.mjs tests/web_paired_flow.test.mjs` from the review checkout with the existing project dependencies. The tests never open a public relay. Verify the Windows mic using an existing call or recorder, including silent input and release. Check the local and public listener from separate browser sessions using only a test tone you intend to share. Verify that muting the host leaves the room audible and that stopping the room prevents reconnecting. Test native phone and watch builds on hardware before distribution.

### Watching while listening

Use the same managed host and browser profile for Tune-in and the separately
approved controller. The room stays read-only. The listener's output clock
can also [align the controller picture](PUBLIC_WEB_SESSION.md#watch-and-control-a-recording).
A guest never gets controller permissions from a listening link.
