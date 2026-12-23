# Mariana Live, Discover and quick capture

## Host a listening room

Use a native Mariana prompt on the computer playing the music. The host needs FFmpeg with libmp3lame. The listener needs a current Web Audio browser.

1. Play something you can broadcast. For a private test, type `live local After Hours`, open the printed loopback link on the same computer and press **Tune in**. Wear headphones to avoid hearing the delayed copy over your speakers. Type `live stop`.
2. For a hosted public link, install [Tunnelmole](https://tunnelmole.com/docs/) **once on the host** if needed. With npm on Windows, use `npm.cmd install --global tunnelmole` in PowerShell and check `Get-Command tmole.cmd`. The client is MIT licensed and the server is AGPLv3. The relay operator handles the public HTTPS traffic and can see the programme, room name and connecting clients. Its shared service can impose limits, show a browser notice, go offline or change its terms.
3. In Mariana type `live start After Hours`. The title is optional. Share the entire HTTPS listener link, including the path. Anyone with it can listen and pass it on. No account, app, invitation approval or Mariana installation is required on a listener device. There is no directory listing.
4. Use `live status` to recover the link. `live stop` closes the room, and a fresh start generates a different link. A disconnected relay ends the room. Start again to publish a fresh link.

The **ON AIR** badge is a reminder that speaker volume, mute and microphone ducking leave this audio running. Pause or stop the room to interrupt it. The listener can still play a few buffered seconds. The room sends programme audio from the native player, including crossfades. It has no microphone input, chat, controller, full system audio or library API. Any recording or microphone content mixed into the programme itself will be audible. Music in another app does not enter this bus. Programme audio leaves the machine only after a public start or a separately configured relay. There is no recording archive on this server. Treat a public link as public even when you only send it to one person.

The stream uses 128 kbps MP3. The host keeps the last ten 1.2-second blocks in memory. Each listener adds roughly 58 MB per hour of host upload, plus protocol overhead. The browser uses a little audio from adjacent blocks to decode each join and buffers 3.6 seconds before playback. Expect a few seconds of delay. If the network stalls for longer than the buffer, the player buffers again. Listeners may hear different moments of the same song. To collaborate on track choices, use the separate `jam` commands. Keep your `web session` invitation private. The commands `room`, `jam` and `broadcast` continue to work independently.

### Show track details and hear effects

Try `live local Demo` and expand **Media info**. The host clock can lead the buffered audio by several seconds. Live or unknown durations show elapsed time. Queue neighbours describe adjacent positions around the current occurrence. Shuffle, repeat or queue edits can change what plays next.

Public rooms start with audio only. `live start --info Demo` shares the current title, artist, album, source, progress and up to one neighbouring title on each side. This can reveal local filenames for untagged songs. The relay and anyone with the link can read these fields. `live info on` and `live info off` change the current room. Previously viewed information cannot be recalled. `live local --private Demo` hides details in a preview. The listener can only tune in or stop their own audio.

At the host enter `fx preset wide-stereo`, then `fx add level-trim`, then `fx status`. Each `fx preset` replaces the rack. Use `fx add` for each additional layer, up to four total. Compare `live fx off` and `live fx on` after a few buffered seconds. The room applies the active layers and Pulse on an independent encoder-side processor. Its delay buffers and Pulse timing start fresh. Monitor EQ, speaker mute, mic monitoring, isolated stems and speaker ducking stay local. If processing fails, `live status` reports the dry fallback. Heavy effects can cost extra CPU. The original broadcast and capture feeds are unchanged.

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
