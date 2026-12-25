# Mariana Command Help

[Search order, recurring mixes, batch commands and the Python API](docs/DISCOVERY_TOOLS.md) · [Control Mariana from another device](docs/PUBLIC_WEB_SESSION.md) · [Listen without controls](docs/LIVE_AND_DISCOVERY.md)

Use `web session --public` and approve your own phone with `web approve CODE all`. Tap **Lyrics** to request lyrics or enter `/ys "Daft Punk" 5` to choose a video on that device. For listeners use `live start --info Evening`. Layer effects with `fx add` after the first preset. Use `live fx on` to follow the rack.

[Live Rooms, Discover, automatic microphone ducking and quick capture](docs/LIVE_AND_DISCOVERY.md)

| Try | Action |
| --- | --- |
| `f simar --sort rating --desc 5` | Show the five highest ratings. Default find order is ascending index. |
| `schedule on` · `schedule status` · `schedule off` | Manage recurring discovery on this host. |
| `recommend daily` · `recommend weekly` · `recommend trending` | Show saved picks using library numbers. |
| `live start --info NAME` · `live info off` | Share or hide track progress and neighbouring titles. |
| `live fx on` · `live fx off` | Include the rack or send clean programme audio. |
| `live local` · `live start [NAME]` · `live status` · `live stop` | Preview locally, share public programme audio, inspect or close the listener link. Muting speakers leaves the broadcast audible. |
| `explore NAME` · `explore open 1` · `explore next` · `explore back` | Browse artists, release groups, editions and tracks. Use `explore local NAME` offline. |
| `duck on` · `duck off` · `duck status` | Control automatic speaker attenuation during microphone use. |
| `clip last 15` · `clip snap` · `clip start` then `clip save` | Export a recent excerpt, a still or a marked region to the host. |

Studio supports **Previous bank** and **Next bank** with the same source pad selected. In the host console, use `speech preview replace effects with tape echo` to review a rack replacement or `speech preview add effect tape echo` for an additional layer. The host can revoke new paired references with `web services deny mixxx-controls` or `web services deny speech-engines`.

Press **Tab** in the Mariana prompt to complete a command, subcommand or flag. In the TUI press **:** first. For example, type `dj cro` then Tab to insert `dj crossfade`. See [keyboard and touch command completion](docs/COMMAND_COMPLETION.md).

Native playback defaults to a five-second equal-power crossfade for track selections
(including `.NUMBER`, `.+` and `.-`) and prepared queue transitions. The outgoing track
continues during source lookup. The overlap starts when the new decoder is ready and is
limited by the audio remaining in either recording or selected region. Use `crossfade 10`
to change the duration, `crossfade status` to inspect it, or `crossfade off` for a hard switch.
An existing crossfade setting is kept.

Mariana is a local-first media player. Enter commands at the `)>` prompt. Use
`help`, `h`, or `?` for the compact command map, and `help <topic>` for examples
from one category. `help all` and `help full` show the complete map.

Use `catalog play <recording-id>/<edition-id>` to play a private catalog edition from the terminal or a paired Flow command box. The [private catalog guide](docs/PRIVATE_CATALOG.md) includes a generated recording and the local ingest and withdrawal commands.

Arguments in angle brackets are required. Items in square brackets are
optional. A vertical bar separates alternatives. Quote names and paths that
contain spaces.

Named stream requests use `play @name`. Define routes with `forward` and inspect the selected path with `forward viewgraph name`. Add `--visual` to open the diagram. [Media forwarding](docs/MEDIA_FORWARDING.md)

## Getting started

| Command | Purpose |
| --- | --- |
| `help [topic]`, `h [topic]`, `? [topic]` | Show all help categories or one category |
| `all`, `all*` | List the first configured number of library items, or all items |
| `ls [count]` | List library items |
| `<number>`, `play <number>` | Play a library item by its one-based number |
| `now`, `now*` | Show safe active-media metadata and status; `now*` adds source, queue, seekability, and chapter detail |
| `progress`, `prog` | Show one concise playback-status line with progress and queue position when available |
| `progress*`, `prog*` | Show detailed progress, source, state, seekability, queue position, and chapter |
| `cls`, `clear` | Clear the terminal display |
| `exit`, `quit` | Confirm and close Mariana |

Start with `library status`, then use `all` or `ls` to see indexed local media.

Launch `python main.py --workspace "Friday Set"` to create or reopen a separate listening workspace. Add `--tui` for the terminal player. Use `--list-workspaces` to find saved names. See [named listening workspaces](docs/NAMED_WORKSPACES.md).
If the library is empty, inspect its configured roots with `library roots` and
run `library scan changed` after correcting them.

## Studio shortcuts

- In **Pulse → Combine banks**, select a Time source and a Volume source. `fx pulse combine 4 15` loads Time 4 and Volume 15 together. `fx pulse undo-bank` restores both. Each bank number runs from 1 to 15.
- Use `streams xp 1d` or `streams artists 1d` for plays started during the last 24 hours. The 7d and 30d windows remain available. Voice examples include “show daily artists” and “trigger time pad twelve”. Confirm the preview on the host.
- At the standalone host prompt, `volume 125` asks before amplifying. Press Enter to decline. Higher gain can clip. The maximum is 200%. Automatic commands and paired clients are limited to 100%.
- `ls ^Alpha-Live$` matches a full title case-insensitively. `.f3 music` chooses the third match. `+3` moves forward three entries. `..` retains replay behavior.
- Use `web services` on the host to review access to `catalogue` and `pulse-families`. Both provide read-only metadata in the paired service inspector.

In Pulse choose **MIDI pads** and connect an input. In Mixxx choose the refresh interval or Manual only. In Listening XP choose a period, or use `streams xp 7d` and `streams artists 30d`. To rehearse a command try `speech preview trigger pulse pair 12`. Use the host to confirm or cancel.

Use [Voice & sign-in](docs/VOICE_NEXT.md) for `speech listen whisper`, Vosk or Canary, then review and confirm the action on the host. The [paired controller](docs/PAIRED_NEXT.md) shows browser-requested video in the requesting tab. Run `web services` at the host to inspect adapter access. In approved paired Flow, open **Studio → Service inspector** and choose **Read snapshot**. Use `speech models` or `speech preview next chapter` to check the assistant without recording. In standalone Flow, open **Studio → Sound design → Pulse** to edit and play local banks. See [artist XP](docs/XP_NEXT.md) for profile ownership and sharing.

Open **Studio** for both Pulse grids, preset assignment, wavetables, Mixxx and local listening XP. Use `streams xp` or `streams artists` locally. With a configured shared artist service the host can read `streams global ARTIST-UUID` and `streams leaders`. Use `streams share-xp confirm` to opt in to aggregate artist sharing. For separate device histories see [play sync](docs/XP_NEXT.md#sharing-independent-device-histories). Preview with `streams preview-plays`, sync with `streams share-plays confirm` and read `streams shared-xp`. Withdraw the owner’s shared credits with `streams withdraw-xp confirm`. See the [eight-task review](docs/EIGHT_TASKS.md) before sharing.

Try `tone procedure play twinkle --bpm 90 --chorus 50`, `soundbank play glass-opal 330`, `fx presets`, `profile list`, or `accounts setup`. **Ctrl+R** searches command history. [Full studio command guide](docs/STUDIO_WORKBENCH.md)

**Live effects.** Use `fx pulse help` for time and volume controls in the native
player. Try `fx pulse time 2`, then `fx pulse on`. Open the Electron editor
with `fx pulse open`. Use `fx pulse off` to keep the rest of the rack active
or `fx off` to bypass everything in the monitor rack.
[Pulse pads, presets and saved racks](docs/SOUND_DESIGN.md#pulse-fx-on-the-desktop)

**Command history.** Press **↑** or **↓** in the console to recall and edit commands. Down past the newest command restores your draft. Use `recall status`, `recall on`, `recall searches`, `recall off` or `recall clear`. [Saving and privacy](docs/TUI_CAPABILITIES.md#remembering-commands)

## Playback

| Command | Purpose |
| --- | --- |
| `<number>`, `play <number>` | Play local media by library number |
| `p`, `pause` | Pause or resume |
| `s`, `stop` | Stop playback |
| `+`, `next`, `queue next` | Play the next queue item |
| `-`, `prev`, `queue previous` | Play the previous queue item |
| `m`, `mute` | Toggle mute |
| `v`, `vol`, `volume [0-100]` | Show or set playback volume. The standalone terminal also accepts 101–200 with confirmation. |
| `mv`, `mvol`, `mvolume [0-100]` | Show or set host master volume when supported |
| `autonext [on|off|status]`, `autoplay [on|off|status]` | Continue through queue/library order after a track ends |
| `reset` | Seek the current finite item to zero while preserving play or pause |
| `restart` | Seek to the saved region start (or zero) while preserving play or pause |
| `..` | Play the current or just-finished track from its saved region start (or zero) |
| `play @name`, `forward help` | Play a named recording or inspect its [forwarding rules](docs/MEDIA_FORWARDING.md) |
| `open [number|path]` | Reveal local media, or open the active online source in a browser |
| `path [number]` | Show the active or selected local path |

`autonext off` leaves playback stopped at the end of the active item. Local
stop, pause, and exit always remain under the user's control.

## Video, captions, and chapters

`chapters` and `chapters list` show the complete chapter timeline with the
current chapter marked. `chapter`, `.chapter`, and `.chapters` are aliases.
`chapters current`, `chapters show [N]`, and `chapters find <text>` inspect
metadata without seeking. `chapters N` or `chapters goto N` selects a one-based
chapter. `next`, `prev`, `first`, `last`, `restart`, `+N`, and `-N`
are also supported after `chapters`. Navigation preserves pause state, respects
preferred play-region bounds, and does not wrap. Use `chapters help` for details.

`play <number|path|current> [--audio|--video|--auto]` chooses presentation.
Local media with a moving-picture track opens as video by default. Use `video filter list`, `video filter sepia` or `video filter threshold 42` to change the picture while it plays. The standalone video window also accepts `video detect on "<local model.onnx>"` with the optional ONNX Runtime.
Quote paths containing spaces. Selecting `current` changes presentation without
restarting audio. The same flags work with `/ys`, `/yl`, and `/ml`; for
example, `/ys "concert" 5 --video` preserves the existing result-choice flow.
Use `video mini` for pinned playback controls and `video mini close` to dismiss them.
In an approved browser, use **Mini** or **PiP** in the player.

In the standalone CLI or TUI, `play current --video` or `video open` opens a
separate picture window for the active recording. Use `p` or `seek +10s` in the
terminal to control playback, `video status` to check preparation, and `video close`
to dismiss the picture. In the native picture window, use the wheel or `+` and `-`
to zoom, drag to pan, and double-click or press `0` to reset. YouTube starts in audio mode by default. See
[video playback](docs/VIDEO_PLAYBACK.md) for requirements and supported sources.

In a [paired session](docs/PAIRED_NEXT.md), submit `video open` in the approved browser tab to view the picture there with audio on the host. Open **Captions, picture and timing** or use the commands below in that tab. Browser choices live only for that presentation. File-based caption loading and object detection require the host prompt.

| Command | Purpose |
| --- | --- |
| `captions`, `captions status` | Show caption availability, selection, language preferences, and offset |
| `captions tracks` | List available embedded, matching sidecar, or resolver-supplied tracks without fetching one merely to list it |
| `captions select N` | Select the numbered track from the current catalogue |
| `captions auto` | Restore automatic selection for the current media |
| `captions language en hi` | Persist ordered language preferences; `captions language auto` clears the preference |
| `captions load "movie.srt"` | Load a user-selected local subtitle file |
| `captions replace "replacement.vtt"` | Explicitly replace the selected subtitle file |
| `captions on`, `captions off`, `captions clear` | Enable, hide, or clear the current caption selection |
| `captions offset 250`, `captions shift -250` | Set an absolute caption delay or apply a relative shift, in whole milliseconds |
| `avsync`, `avsync status` | Inspect picture/audio synchronization offset |
| `avsync set 250`, `avsync shift -100`, `avsync reset` | Set, adjust, or clear synchronization offset without restarting the audio decoder |

`caption` is an alias for `captions`. Positive caption offsets display text
later. Positive `avsync` offsets mean audio is later relative to picture: Mariana
adjusts picture timing against its authoritative audio timeline rather than
creating another audible player. Caption selection and offset preferences use
hashed local-media identity; public control state does not expose local paths or
private resolver URLs. Captions are not generated and no subtitle-search service
is contacted automatically. `help video`, `help captions`, and `help chapters`
provide a compact command guide.

Long finite media can receive a saved resume-position offer after reopening.
Offering a position never seeks automatically; accepting it uses the ordinary
identity-bound seek boundary. Resume records stay in the local database, retain
at most 500 items for one year, and omit paths and transient playback URLs.

## Seek and fade

Seeking is available only for media that Mariana has verified as finite and
seekable. Live radio and other non-seekable streams reject seek requests.

| Command | Purpose |
| --- | --- |
| `waveform`, `w` | Pin or unpin the waveform on the desktop seek bar. In Console or Explore, press Enter to run the command. |
| `seek 90` | Seek to 90 seconds |
| `seek :30`, `seek 01:20`, `seek 01:20:30` | Seek using clock notation |
| `seek 1:02:03:04` | Seek using `DD:HH:MM:SS` |
| `seek 1d 2h 3m 4s` | Seek using labeled duration fields |
| `seek +30`, `seek +30s`, `seek -2m`, `seek +1h` | Seek relative to the current position |
| `seek 50%` | Seek to a percentage of known duration |
| `seek start`, `seek end` | Seek to the beginning or safe end margin |
| `fade in [seconds]`, `fade out [seconds]` | Fade from silence or toward silence; default is five seconds |
| `fade to <0-100> [in <seconds>]` | Fade from current volume to a target |
| `fade from <0-100> to <0-100> [in <seconds>]` | Fade between explicit volumes |
| `fade <from> <to> [seconds]` | Legacy fade syntax, retained for compatibility |

Relative seeks clamp to the playable range. `seek end` avoids requesting an
exact decoder EOF position. A zero-second fade applies its target immediately.

## Queue

The persistent queue is the source of next/previous playback. It is initialized
in library order and can contain nested groups up to eight levels deep.

| Command | Purpose |
| --- | --- |
| `queue list`, `queue tree` | Show the flat queue or hierarchical groups |
| `queue add <media>` | Add a library number, indexed path, or supported URL |
| `queue ys "<query>" [count]`, `queue youtube "<query>" [count]` | Search YouTube, select a result when needed, and append its canonical reference without interrupting playback |
| `/ysq "<query>" [count]` | Short alias for `queue ys` |
| `queue insert <position> <media>` | Insert media at a one-based position |
| `queue remove <position>` | Remove an occurrence from the queue |
| `queue move <from> <to>`, `queue swap <a> <b>` | Reorder occurrences |
| `queue jump <position>` | Move the cursor and play that item |
| `queue next`, `queue previous` | Navigate the queue |
| `queue shuffle [seed]` | Shuffle reproducibly when a seed is supplied |
| `queue repeat off|one|all` | Configure repeat policy |
| `queue consume on|off`, `queue autofill on|off` | Configure consumption or recommendation refill |
| `queue save <name>`, `queue load <name>` | Save or restore a compatible queue snapshot |
| `queue undo`, `queue redo` | Restore a prior queue mutation |
| `queue reset` | Rebuild the queue from current library order |
| `queue clear [y|yes|--yes]` | Confirm and remove all queue occurrences; media files are not deleted |
| `queue group create|rename|move|remove|atomic ...` | Manage nested groups |
| `queue order sequential|shuffle|priority|artist-fair|smart|custom [--group <path>] [--seed N]` | Order upcoming nodes without restarting the active item |
| `queue priority <path> <integer>` | Assign stable priority |
| `queue dedupe identity|uri` | Remove duplicate occurrences by the selected key |

Group paths are one-based, such as `2.3.1`; durable node IDs are also accepted.

## Search and online sources

| Command | Purpose |
| --- | --- |
| `find <terms> [count]`, `f <terms> [count]` | List local tracks in ascending index order. Use `--sort relevance` for ranked results |
| `rfind <terms> [count]`, `rf <terms> [count]` | Match terms while treating numbers literally |
| `lfind <terms> [count]`, `lf <terms> [count]` | Match any normalized term |
| `find --regex <pattern> [count]`, `find --re <pattern> [count]` | Search the selected collection with a case-insensitive regular expression |
| `find --exact <terms>` | Match all normalized substrings in collection order |
| `rf --fuzzy <terms>` | Enable typo tolerance from the raw command family |
| `.fN <terms>`, `.findN <terms>` | Play the Nth matching result (one-based), collecting at most N matches |
| `find --in favs <terms> [count]` | Search saved favourites |
| `find --in blocked <terms> [count]` | Search playback-blocked media without making it playable |
| `find --in queue <terms> [count]` | Search the current queue without changing its order |
| `find --in playlist "<name>" <terms> [count]` | Search one named playlist in playlist order |
| `/ys <query> [count] [--new]` | Search YouTube and play the selected result (replays the remembered canonical match unless `--new`) |
| `/ys "@handle" 15` | List up to 15 videos from a channel’s Videos tab. One result plays immediately. Use `/ysq "@handle" 15` to queue instead. Add words after the handle for a normal text search. |
| `queue ys "<query>" [count]`, `/ysq "<query>" [count]` | Search YouTube and queue the selected result without playing it |
| `/yl <YouTube URL>` | Play a YouTube URL |
| `/ml <URL>` | Resolve and play a public yt-dlp-supported media page or direct media URL |
| `pod <vendor>`, `pods <vendor>` | Browse configured podcast vendors |
| `/rss <feed URL>` | Browse an RSS feed |
| `album search|show|tracks|fetch|play|queue|save ...` | Resolve distinct album editions and their tracks |
| `station start|status|list|more|pause|resume|stop ...` | Build a music-only station from a verified track seed |
| `recommend [count]`, `recommend related [count]` | Show explainable local recommendations |
| `similar [current\|<library index>] [--mode hybrid\|audio\|tags\|fingerprint]` | Rank similar local items and show the evidence |
| `similar scan [--limit N] [--retry]` | Build acoustic profiles from short local excerpts. See [media similarity](docs/MEDIA_SIMILARITY.md). |
| `recommend autofill [count]`, `recommend train` | Fill the queue or train the lightweight local model |

Prefix `find`, `rfind`, or `lfind` with `.` to play the first match, or `/` to
play a random playable match. Append a positive result number to a dotted command,
such as `.f3 artist title`, to play that numbered match. The numbered form also
works with `find`, `rfind`/`rf`, and `lfind`/`lf`, including explicit scopes.
Available scopes are `library` (default), `favs`/`favorites`/`favourites`,
`blocked`/`blacklist`, `queue`, and `playlist "<name>"`.
Scoped matching includes trusted title, artist, album, and provenance text.
The CLI, Electron terminal, and TUI command editor preview the top matches while you type.
Ranked library search supports `artist:`, `title:`, and `album:`, including quoted phrases.
For example, `find artist:"Nancy Ajram" hagta` can match “Fi Hagat.”
Results retain collection positions, active-media markers, independent hearts
and stars, local sizes, and detected formats. Immediate selection remains bound
to the displayed media identity and refuses stale collection positions.

Add `--regex` (or `--re`) to interpret the complete query as one case-insensitive
regular expression, for example `find --regex "^(Alpha|Gamma) - Live$"`.
Regex mode also works with scopes and immediate selection. Library searches
match displayed titles; other scopes match their trusted metadata projection.
Expressions are limited to 512 characters; invalid expressions are reported
without changing playback.

Online resolution can fail because of network
availability, authentication, rate limits, geographic restrictions, DRM, or
provider changes. Mariana reports these failures and does not bypass service
protections. `/ml` supports sources that yt-dlp and FFmpeg can access; it is not
a universal authenticated or DRM playback command.

Mariana does not currently provide SoundCloud catalog search, so `queue sc`
and `/scq` are not commands. Known public SoundCloud URLs remain supported by
the extractor-backed `/ml` playback and `download-ml` commands.

Use `extractor list` in the native CLI, TUI, Electron terminal or a paired
browser command to inspect the installed yt-dlp registry offline. Use
`extractor list instagram`, `extractor list facebook`, `extractor list tiktok`
or `extractor list --page 2` to narrow or page the results.
`extractor match <public-post-URL>` checks whether a dedicated extractor
recognizes the URL's format. It does not access the post or use browser cookies.
The provider decides whether a particular recording is available. Play a
permitted public recording with `/ml <URL>` and use `download-ml <URL>` for an
authorized finite download. Public RSS articles may supply direct media enclosures.
The standalone browser can play compatible direct media and publisher enclosures.
Native extractor commands require a running native session.

Transient playback lookup failures can retry once. A configured yt-dlp executable
can supply the second attempt. A separately configured legacy youtube-dl can
serve an anonymous public YouTube recording when the alternate yt-dlp is unset.
The chosen YouTube browser profile is explicit and remains scoped to YouTube.
An access denial or rate limit ends that attempt. See [extractor settings and limits](docs/VIDEO_PLAYBACK.md).

### Spoken-word listening

Use `archivebook search TITLE` to browse Internet Archive's public-domain-labelled
recordings from a native or paired session. Use `archivebook chapters ID`,
`archivebook play ID TRACK` or `archivebook queue ID TRACK` with the printed item identifier.
The second searchable audiobook catalogue is LibriVox. [Audiobook commands and examples](docs/SPOKEN_SUITES.md)

Use the **Podcasts & audiobooks** strip in the desktop player to soften sharp S sounds. Choose Off, Gentle, Balanced, or Strong while listening. The setting applies to podcast episodes and LibriVox chapters. Back 15s, Forward 30s, and a chapter selector (when markers exist) appear for spoken tracks.

In the terminal, use `eq deesser off`, `eq deesser gentle`, `eq deesser balanced`, or `eq deesser strong`. Run `eq status` to see the current level. The setting is independent of graphic EQ bypass and presets. [Listening controls and scope](docs/SPOKEN_LISTENING.md)

### LibriVox audiobooks

LibriVox uses its official, keyless catalog API only after an explicit command.
Search result numbers belong to the latest LibriVox search; use
`id:<catalog-id>` when you need an unambiguous reference that does not depend on
that result list. The short aliases are `lv` and `libri`.

| Command | Purpose |
| --- | --- |
| `librivox help`, `lv help` | Show the complete audiobook command family |
| `librivox status` | Show local result state and the official API reference without making a network request |
| `librivox search <title> [--limit N] [--offset N]` | Search audiobook titles |
| `librivox author <surname> [--limit N] [--offset N]` | Search by author surname |
| `librivox genre <genre> [--limit N] [--offset N]` | Search catalog genre text |
| `librivox recent [days] [--limit N] [--offset N]` | List projects added during a recent time window |
| `librivox show <result|id:ID|current>` | Show project, attribution, source, feed, archive, artwork, and description metadata |
| `librivox chapters <result|id:ID|current>` | List playable sections, readers, languages, and durations |
| `librivox play <result|id:ID|current> [chapter]` | Play a section and append any missing sections from that book to the persistent queue |
| `librivox current` | Show the active/selected book, chapter number, reader, state, and safe stable IDs without a network request |
| `librivox goto <chapter>` | Play a numbered chapter from the current audiobook |
| `librivox next [count]`, `librivox previous [count]` | Move between the current book's separate section files without wrapping; `prev` aliases `previous` |
| `librivox first`, `librivox last` | Play the first or final chapter of the current audiobook |
| `librivox restart` | Seek the current chapter to its start while preserving the controller's playback state |
| `librivox resume` | Resume a paused current chapter, or start the chapter selected by the restart-persistent queue cursor |
| `librivox queue <result|id:ID|current> [chapter|all]` | Append one section or the complete book to the existing queue |
| `librivox download <result|id:ID|current> [chapter|all] [--format mp3|flac|wav|m4a|opus] [--to <folder>] [--yes]` | Confirm and download finite chapter audio through the existing media downloader |
| `librivox rss <result|id:ID|current>` | Open the official project RSS feed |
| `librivox open <result|id:ID|current> [catalog|text|archive|download|rss]` | Open an official project destination or whole-book ZIP link |

Chapter favourites and queued entries use the LibriVox catalog ID plus section
ID within the official project feed. The downloadable MP3 address is transport,
not identity, so an updated archive URL does not turn the same chapter into a
different favourite. LibriVox sections are separate finite audio resources rather
than timestamp markers inside one file: ordinary `seek` and the progress bar move
within a section, while the `librivox goto/next/previous` family moves between
sections. Normal automatic queue advancement applies when autoplay is enabled.
Artwork and descriptions come only from catalog metadata;
Mariana does not scrape book-cover images. See [docs/LIBRIVOX.md](docs/LIBRIVOX.md)
for source, privacy, and availability details.

YouTube operations share one optional browser-profile reference:

```text
youtube auth status
youtube auth set firefox
youtube auth set edge:Default
youtube auth signin firefox
youtube auth signin edge:Default
youtube auth clear
youtube auth test <YouTube URL>
```

Browser cookies are read by yt-dlp only while a YouTube command runs; Mariana
does not persist cookie data.

## Downloads

| Command | Purpose |
| --- | --- |
| `download-yv [YouTube URL] [y|yes|--yes]`, `dl-yv ...` | Download YouTube video; omit the URL to use the active YouTube item |
| `download-ya [current|YouTube URL] [--track] [--quality best|worst] [--to <directory>] [y|yes|--yes]`, `dl-ya ...` | Download one audio item |
| `download-ya --album [current|album-ref|YouTube-playlist-URL] [--tracks <selector>] [--missing-only] [--allow-partial] [--quality best|worst] [--to <directory>] [y|yes|--yes]` | Create an explicit album download job |
| `download-ya status [job-id]` | Inspect persistent download work |
| `download-ya pause|resume|cancel <job-id>` | Control a download job |
| `download-ml <current|URL> [mp3|flac|wav|m4a|opus] [output path] [--yes]`, `dl-ml ...` | Download the active finite online item, public extractor-backed page, or direct media URL; an existing output requires confirmation |

Plain `download-ya` means the active track, never the entire album. Complete
album expansion requires `--album`. Downloads run in the current Mariana
session and do not start a nested Mariana REPL. The same external-service
limitations described under online sources apply to extractor-backed downloads.

If Windows reports a file sharing violation, Mariana waits briefly for the lock
on the download worker. Waits apply to file operations only. Inspect the job
with `download-ya status JOB-ID`. Leave the partial files in place. For an
authorized download, close any program holding the file and use
`download-ya resume JOB-ID` after the lock clears. A provider may require
another transfer. Never publish a temporary file by renaming it yourself.

## Library

`lib.lib` remains the human-editable source of library roots. The incremental
profiler stores its catalog and resumable work in Mariana's writable SQLite
database.

Use `ls all` or `ls *` for the whole library, or a case-insensitive title
expression such as `ls "^Alpha|Gamma$"` to filter it. `recents` accepts the same
filtering syntax. Existing count, index, numeric range, `o`, and `desc` forms
remain available; hyphens inside a pattern are not numeric ranges.

| Command | Purpose |
| --- | --- |
| `library roots` | Show configured roots and availability |
| `library scan [changed|full]` | Reconcile changed files or request a full discovery pass |
| `library status` | Show file counts and profiler state |
| `library pause`, `library resume` | Control background profiling |
| `library errors` | Show per-file profiling failures |
| `library jobs <index|path|library-id>` | Show one file's profiling stages, attempts, retry delay, and errors |
| `library retry [file|all]` | Retry failed profiling stages |
| `library verify` | Check database health and unavailable paths |
| `library info <index|path>` | Show indexed metadata and profiler state |
| `library clean --missing [y|yes|--yes]` | Confirm and remove missing-file tombstones only; never delete media |
| `reload` | Refresh the legacy library projection from the current index |
| `include downloads`, `exclude downloads` | Add or remove Mariana's managed download root without editing user roots |
| `rename short [current|index|path] [--dry-run] [y|yes|--yes]` | Preview a confidence-labeled rename from trusted metadata; placeholder-only or equivalent proposals are refused |
| `replaygain scan [changed|full]`, `replaygain rescan <index|path>` | Queue non-destructive loudness analysis |
| `rating`, `rating current` | Show the current media rating (zero means unrated) |
| `rating <1-5>`, `rate <1-5>` | Rate the current media with one to five stars |
| `rating clear` | Clear the current media rating |
| `rating <current|library-index> <1-5|clear>` | Set or clear a durable rating for current or indexed media |
| `ratings [count]` | List positively rated media, highest ratings first |
| `ratings --stars 5`, `ratings --stars 4-5` | List an exact star rating or an inclusive range. Add an optional count to limit matches. Use the displayed number with `.rating` to play. |
| `rating show <rated-index>` | Inspect one entry using its stable number from `ratings` |
| `.rating <rated-index>` | Immediately play that rated entry |
| `fav`, `fav current` | Inspect the current media's saved-favourite heart without changing it |
| `fav +`, `fav -`, `fav !` | Add, remove, or toggle the heart; preserve stars and block policy |
| `favs [count]`, `fav list` | List saved favourites, whether rated or unrated |
| `fav <favorite-index>`, `.fav <favorite-index>` | Inspect or immediately play an entry from the favourite list (not the rated list) |
| `block current`, `block <library-index>` | Block future playback without hiding, deleting, or unfavouriting the media |
| `unblock <library-index|current>` | Restore playback eligibility |
| `blocked`, `blocked list`, `blocked <count>` | List playback-blocked media; legacy `blacklist` remains an alias |
| `region <current|library-index> <start> <end>` | Save both non-destructive preferred playback bounds |
| `region <current|library-index> start <time>` | Change ONLY the starting bound; preserve the saved ending bound |
| `region <current|library-index> end <time>` | Change ONLY the ending bound; preserve the saved starting bound |
| `help region`, `region help` | Show complete region syntax, examples, and validation rules |
| `region show <current|library-index>` | Show the saved preferred play region |
| `region clear|clear-start|clear-end <current|library-index>` | Clear both bounds or one bound |
| `regions` | List saved preferred play regions without revealing paths |
| `bl [!|+|-]`, `like`, `dislike` | Compatibility forms for active-media preference changes |

Unavailable roots do not block startup. Missing media remains as history-aware
tombstones until explicitly cleaned.

Hearts and stars answer different questions: **a heart saves a favourite** for
quick access; **one to five stars assess the media**, with zero meaning unrated.
Neither implies the other: an unrated favourite and a rated non-favourite are
both valid. Clearing stars leaves the heart; removing the heart leaves stars.
Blocking remains independent of both. `rate` is the short alias for `rating`.
The desktop footer exposes both controls and waits for backend-confirmed state.
Both use the same durable media identity; transient generic URLs remain ineligible.

Upgrades preserve saved hearts and explicit star values. Older heart-only records
remain unrated rather than receiving an invented five-star assessment. If a prior
development build already stored both values from one action, both are retained:
the original intent cannot be inferred safely, so either can now be cleared independently.

Local media rows in library/search, favourites, rated-media, blocked, queue, playlist,
recommendation, station, region, album-track, and recent listings include a
human-readable file size plus the FFprobe-detected container/audio codec (for
example `WebM / Opus`). `Unknown` means the profiler has not established the
actual format; Mariana does not infer it from the filename extension. These
media tables show a heart (`♥`) in `Fav` for saved favourites and independent
stars in `Rating`; an empty star cell means unrated. Only the favourite list omits
the redundant heart column. It retains stars because its entries may be unrated
or have different assessments. Favourite and rated lists have separate index spaces.
`▶` in the `Now` column marks the authoritative active item across these media
lists while it is playing or paused. The marker is bound by stable identity, so
matching titles or stale search/queue indices cannot highlight the wrong row.

Blocking is a playback policy, not deletion or hiding. Blocked items remain in
the library, searches, ratings, and queue with a `Blocked` marker. Direct
play refuses them; random and automatic queue traversal skip them. Bare numeric
targets in `block N` and `unblock N` always mean library indices.

Preferred play regions do not trim or rewrite media. A start-only region begins
at its saved timestamp; an end-only region completes through the normal queue
path at that timestamp; two bounds do both. Times accept `5.180`, `5.180s`,
`00:05.180`, `1:05:03.180`, `1h5m3.180s`, or spaced forms such as `1h 5m 3s
180ms`. Quote a spaced timestamp when using the two-bound form. Region commands
require finite media with a known duration, bind bare numbers to library indices,
and never alter the source file. Blocking remains independent and takes
precedence over a saved region.

For example, `region current start 0:30` changes only the start to 30 seconds;
`region current end 3:45` changes only the end to 3 minutes 45 seconds. Use
`region 12 start 5.180` to change the start of library item 12 instead of the
active track. If the other bound has never been set, it remains unset (the
natural beginning or end). A lone unlabeled timestamp is refused: explicitly
write `start` or `end` so there is no ambiguity. Invalid updates leave both
saved bounds unchanged. Bounds persist across restarts and apply on the next
playback start; saving them does not interrupt or seek the current playback.

## Playlists

| Command | Purpose |
| --- | --- |
| `playlist list` | List local versioned playlists |
| `playlist create <name> [--description <text>]` | Create a playlist |
| `playlist show <name> [--tree]` | Show tracks or nested structure |
| `playlist rename <old> <new>` | Rename a playlist |
| `playlist delete <name> [y|yes|--yes]` | Delete the playlist record after confirmation unless a bypass token is supplied |
| `playlist clear <name> [y|yes|--yes]` | Confirm and remove all playlist contents |
| `playlist history <name>` | Show the current and retained playlist revisions |
| `playlist restore <name> <revision> [--yes]` | Confirm restoring an earlier tree as a new revision; retain the current tree in history |
| `playlist add <name> media <reference> [<reference> ...] [--at <path>]` | Add one or several library indexes, local paths, or media URLs as one playlist revision |
| `playlist add <name> album|playlist <reference> [--at <path>]` | Add an atomic album or nested-playlist snapshot |
| `playlist remove <name> <path>` | Remove a node |
| `playlist move <name> <path> --parent <path|root> [--at N]` | Move a node |
| `playlist order <name> <strategy> [--group <path>] [--seed N]` | Apply a queue-compatible strategy |
| `playlist play <name>` | Replace the active queue and begin playback |
| `playlist queue <name> [--at next|end|N] [--flatten]` | Add a snapshot to the current queue |
| `playlist import <name> <m3u|m3u8|YouTube-playlist-URL>` | Import a snapshot without modifying its remote source |
| `playlist export <name> <path.m3u8> [--yes]` | Export canonical references as UTF-8 M3U8; an existing file requires confirmation |
| `transfer copy to playlist <name> from playlist <name> items <selection> [...]` | Copy ordered selections from one or several playlists in one atomic command |
| `transfer move to playlist <name> from favs items <selection> [--yes]` | Move favourites to a playlist; destructive moves confirm unless `--yes` is supplied |
| `transfer copy|move to favs from playlist <name> items <selection> [...]` | Add selections from one or several playlists to favourites; `move` also removes the source rows |
| `transfer ... --dry-run` | Preview every selected row and destination without changing any collection |

Local M3U/M3U8 imports must be valid UTF-8 (an optional BOM is accepted), at most
8 MiB, with no more than 5,000 media entries and 64 KiB per line. Tabs and ordinary
line endings are supported; malformed text or oversized input is rejected before
any playlist is written. Importing references does not fetch or play them, and a
missing local file remains an explicit reference rather than being substituted.

Transfer item selections use the one-based row numbers shown by `playlist show <name>`
or `favs`. Combine indexes and inclusive ranges with commas, such as `1,2,6`,
`3-5,9`, or use `all`. Each additional source begins with another `from` clause:

```text
transfer copy to playlist "playlist7" from playlist "playlist1" items 1,2,6 from playlist "playlist4" items 3,9
transfer move to favs from playlist "playlist1" items 1-3 from playlist "playlist4" items 3,9 --yes
transfer copy to playlist "Road trip" from favs items 1-5 --dry-run
```

`copy` leaves every source unchanged. `move` is atomic: either all selected rows move,
or no collection changes. Use the existing `playlist move` command to reorder nodes
inside one playlist.

Playlist edits bind the original playlist ID and revision. A concurrent edit or
rename rejects the stale operation without overwriting newer contents. History
survives restarts; restore recovers tracks, nesting, and ordering, not an old
playlist name or description. Deleting a playlist still deletes its history.

## Composition

### Clip and share a recording

Use `karaoke demo` to try the two-part practice track. `karaoke status` explains availability for the loaded media. `karaoke start` displays live words by singer. Use `lyrics voices` for singer-labelled reading and the [duet guide](docs/KARAOKE.md) for verified score import, vocal control, and practice invitations.

Use `lyrics detect OUTPUT.json` or `speech transcribe OUTPUT.vtt` to draft captions for the loaded local audio or video. `lyrics credits import OUTPUT.json` opens the draft for singer review. Use `lyrics credits help` for simultaneous lines, unknown singers, corrections and export. The default recognizer runs on the host. A separately configured hosted provider can label speakers and language changes after explicit consent. [Transcription setup](docs/LIVE_SPEECH.md#draft-a-transcript-for-a-recording)

Use `clip start` and `clip end` at the playhead, or enter `clip range 0:15 0:25`.
Run `clip share --format story` for a vertical MP4 with a file-sharing picker,
or `clip export "my clip.wav"` to save audio. For YouTube or YouTube Music, `clip link` prints a timestamped watch URL. Use `clip social` to share a public music link. See [clip formats and sharing](docs/CLIP_SHARING.md).

### DJ studio

The native `dj mixxx external` command starts discovery in the background. You can also run `dj mixxx external background` or choose **Studio → Mixxx → External Mixxx** in the desktop app. Check `dj mixxx jobs` and answer each pending question with `dj mixxx continue` on the host. Use `dj mixxx cancel` to stop at the next safe step. See [Mixxx setup and controls](docs/MIXXX_NEXT.md).

`dj mixxx` connects to Mariana Decks. Use `dj mixxx external` to send the loaded local tracks to standalone Mixxx in deck order. Mariana offers guided installation if standalone Mixxx is missing. On the native host, enter **y** for the defaults, enter **folders** to choose directories, or paste an absolute folder path directly. When both locations are available, select **download**, **install**, or **both** for the pasted path. After confirmation, Mariana continues the original command in the current session. If the Windows x64 MSI download fails, the host can supply a verified installer from the official Mixxx download page and continue with the same folders.

On a Mac, the wizard supports Homebrew and a verified publisher disk image. On Linux, a system package manager controls its package cache and installation paths. In the standalone browser or phone Console, `dj mixxx` opens Mariana’s portable mixer. Apple Watch and Wear OS offer stream playback. See the [installation and device matrix](docs/DJ_STUDIO.md#first-use-of-mixxx).

`dj mixxx setup` connects to the managed companion. For the optional standalone
Windows MIDI bridge, use `dj mixxx midi setup` in the native terminal. For deferred host review, use `dj mixxx midi setup background` or **Set up MIDI** in Windows desktop Flow.
Use `dj mixxx midi status` to verify feedback. To target that bridge, insert
`midi` before play, pause, cue, volume or crossfader in the commands below.
A failed companion command never switches to MIDI automatically. The wizard offers to install
missing components, reuses a detected Mariana MIDI port, and can create it through Windows MIDI
Services when its console supports basic loopbacks. With loopMIDI, the wizard opens the app and
guides you through its one-time port creation dialog. Save your Mixxx work and close the app when
asked. Mariana enables the mapping in Mixxx's default settings, reopens Mixxx, and checks for
a controller reply. You can choose English and a visible menu bar for Mixxx.
If Mixxx times out, the wizard shows relevant local controller log lines and walks
you through selecting the mapping and retrying the connection.

| Command | Control in the running Mixxx instance |
| --- | --- |
| `dj mixxx status` | Read both deck play states, deck volumes, and the crossfader |
| `dj mixxx play A`, `dj mixxx pause B`, `dj mixxx cue A` | Operate either loaded deck |
| `dj mixxx volume A 75` | Set a deck fader from 0 to 100 |
| `dj mixxx crossfader 50` | Set the crossfader from 0 (left) to 100 (right) |

On Windows, use `dj mixxx audio status` to inspect Mixxx's saved Main audio route.
`dj mixxx audio repair` offers to route Main to the same Windows output Mariana
detects and follow it on future launches from Mariana. It uses a confirmed stereo
WASAPI route. `dj mixxx audio restore` restores the previous route and disables
following. Apply a change during an existing Mixxx session by saving and reopening
Mixxx through Mariana.

On Windows x64, `dj mixxx setup companion` installs the separate Mariana Decks
application when a verified build is pinned in your Mariana release. It is based on
Mixxx and includes the native live loader. The installer verifies the package
checksum and provides the matching source link. When installed, Mariana uses that
build for its DJ commands.

A compatible Mixxx build with the Mariana native live loader supports
`dj mixxx load A 39` and `dj mixxx load B current` while Mixxx keeps running.
Enable the loader once with `dj mixxx live-enable`, then start that Mixxx build.
A successful response names the loaded track. A playing target deck is refused,
leaving the other deck untouched. The bridge source and client target Windows,
macOS, and Linux. Packaged-build support is verified separately. When using a
custom Mixxx settings directory, set `MARIANA_MIXXX_SETTINGS_PATH` in Mariana to
that same directory. The native companion can handle the deck commands without
a MIDI loopback driver.

On a companion build with native deck controls, `dj mixxx state` reads the current
Mixxx UI and hardware state on demand. At the native prompt, add `json` for track paths, loop and hotcue
readback, mixer routing, and meters. The paired Console receives the filtered Studio snapshot with host approval.
Studio offers master and headphone controls, active cue jumps, wet levels and FX routes when the bridge reports them.
Slow control replies finish on a worker. Check `dj mixxx jobs` and refresh before retrying. `dj mixxx receive B A` stages the track from
Mixxx deck B in Mariana deck A without starting playback. Deck C and D are
available only when the Mixxx instance has them.

| Example | Operation |
| --- | --- |
| `dj mixxx deck A play` or `dj mixxx deck A pause` | Start or pause playback |
| `dj mixxx deck B seek 90`, `dj mixxx deck B cue` | Seek to seconds or recall the cue |
| `dj mixxx deck B hotcue set 1`, `dj mixxx deck B hotcue goto 1`, `dj mixxx deck B hotcue clear 1` | Edit or recall a hotcue |
| `dj mixxx deck A loop 4`, `dj mixxx deck A loop off` | Start or stop a beat loop |
| `dj mixxx deck A rate 1.04`, `dj mixxx deck A pitch -2`, `dj mixxx deck A sync` | Set a rate multiplier, pitch in semitones, or request native sync |
| `dj mixxx deck B keylock on`, `dj mixxx deck B quantize on`, `dj mixxx deck B slip off` | Set deck modes |
| `dj mixxx deck B gain 0.8`, `dj mixxx deck B volume 75`, `dj mixxx deck B eq low 0.5` | Set the input gain, fader percent, or default EQ band multiplier |
| `dj mixxx deck B pfl on`, `dj mixxx deck B mute on`, `dj mixxx deck B eject` | Cue in headphones, mute, or eject a paused track |
| `dj mixxx mixer crossfader 50`, `dj mixxx mixer main-gain 1`, `dj mixxx mixer headphone-mix 0`, `dj mixxx mixer headphone-gain 0.6` | Set the mix position in percent or gain multiplier |
| `dj mixxx fx route 1 A on`, `dj mixxx fx mix 1 30` | Route a native effects unit and set its wet percent |
| `dj mixxx record start`, `dj mixxx record status`, `dj mixxx record stop` | Control the native mix recording |

Mixxx uses the audio, recording destination and effects you configured in its
native interface. The bridge reports readback for value controls and acknowledges
momentary operations. It does not copy cue and grid metadata into Mariana's
library when receiving a file.

Use `help dj` for two local decks, hotcues, loops, playback rate, an equal-power crossfader, stereo WAV recording and file sharing. Press **F8** in the TUI to see both decks and select mixer controls, or enter the same commands in its prompt. See [DJ Studio](docs/DJ_STUDIO.md).

### Tone generator

Type `tone help` in the CLI, Electron terminal, or web Console to see the available waveforms.
Tones play offline through the selected output. Use the normal pause, seek and
stop controls, or enter a new tone command to change the sound.

| Command | Result |
| --- | --- |
| `tone sine` | Play 440 Hz for two seconds at 15% generator level |
| `tone triangle 220 --seconds 3` | Play an A3 triangle wave |
| `tone square 110 --level 8` | Play a quieter square wave |
| `tone sawtooth 330` | Play a sawtooth wave |
| `tone harmony 220 277.18 329.63 --wave triangle` | Mix the three pitches into an A-major chord |
| `tone harmony 220 --chord minor7` | Build an A minor seventh from its root in equal temperament |
| `tone sweep 100 1200 --curve linear --seconds 4` | Sweep upward at a constant number of hertz per second |
| `tone sweep 1760 110 --curve log --seconds 5` | Sweep downward at a constant number of octaves per second |

Enter frequencies from 1 to 20,000 Hz, a duration from 0.05 to 60 seconds
and a generator level from 0 to 100 percent. Harmony mixes two to eight voices
at equal gain. The master volume still applies. Sweeps and harmonies accept
any of the four waveforms with `--wave`. CLI and Electron previews live in a temporary
session directory. The web player adds generated previews to its queue and saves
them when browser storage is available.

### Strudel

The desktop **Patterns** button opens a compact Strudel project studio. Project
source is saved locally in Mariana's writable application data and is revision
checked, so an older editor cannot overwrite a newer save. The editor renders a
bounded stereo WAV preview in an isolated background surface and then gives that
preview to Mariana's existing playback pipeline. It does not create a second
audible Web Audio player, alter downloads, or publish project source.

| Command | Purpose |
| --- | --- |
| `strudel`, `strudel open` | Open the desktop pattern studio |
| `strudel list` | List saved project names, short IDs, revisions, and preview durations |
| `strudel new <name>` | Create a saved project from the starter pattern and open it in the desktop |
| `strudel show <name-or-id>` | Print a saved project's bounded source and revision |
| `strudel export <name-or-id> <file>` | Write the source to a new UTF-8 file and print its revision |
| `strudel import <name-or-id> <revision> <file> [preview-seconds]` | Save edited source if the revision still matches. Optional preview duration is 1–60 seconds. Quote names and paths containing spaces |
| `strudel render <name-or-id> <new.wav>` | Write an offline oscillator preview to a new WAV file using Node.js 20+. The desktop editor supports additional syntax. |
| `strudel play <name-or-id>` | Ask the desktop renderer to render the saved revision, then play it through Mariana |
| `strudel delete <name-or-id> [y\|yes\|--yes]` | Confirm deletion of a saved project; generated previews remain disposable runtime data |

In the editor, `Ctrl+S`/`Cmd+S` saves and `Ctrl+Enter`/`Cmd+Enter` renders the
currently saved revision. Unsaved changes cannot be rendered. Preview duration is
1–60 seconds, source is limited to 64 KiB, and at most 100 projects are stored.
Rendered previews are disposable runtime data capped at 24 files and 192 MiB;
the preview currently being handed to playback is retained during cleanup.
Sample-based patterns may fetch the official Strudel sample maps and samples on
first render; failures remain nonfatal. Synth-only patterns do not send local
media paths or Mariana credentials to a remote service. This first integration is
render-and-play rather than zero-latency live coding: edit, save, then render again
to hear a change.

## Tags and tag-result playback

`tag` lists definitions; `tag help` explains the complete family. For example:

```text
tag create "Late night"
tag attach current "Late night" instrumental
tag show current
tag find --all instrumental --not live
tag play 1
tag queue 2
tag detach current instrumental
tag group create "Quiet music"
tag group add "Quiet music" ambient instrumental
tag find --group "Quiet music"
```

Attach/show targets are the current durable item or a library number. Play/queue
numbers refer specifically to the last tag result set, bound by media identity.
They are not interpreted as changing library indexes. Tags do not rewrite media
files or change ratings/block policy. Deleting an in-use tag requires explicit
confirmation. See [tags and reusable groups](docs/TAGS.md) for every operation.


## Lyrics

| Command | Purpose |
| --- | --- |
| `lyrics`, `lyr` | Display lyrics for the active item |
| `lyrics edit [y|yes|--yes]`, `lyr edit ...` | Edit an adjacent `.lrc`, confirming before cached lyrics create one |
| `open lyrics`, `open lyr` | Open the current lyrics file in the configured editor |

Resolution prefers embedded or adjacent local lyrics, then cached or provider
results. Missing identities or provider records produce a clear no-lyrics
result; Mariana does not fabricate lyric text.

## Recording canvas in the portable player

Select a recording, expand **Recording canvas** under Now playing, and choose a local MP4 or WebM up to 12 seconds, 8 MiB and 1920 × 1080 in either orientation. The muted video loops while that edition plays. Pausing playback or enabling reduced motion restores the regular cover and title. **Clear canvas** removes the attachment. Each browser listener profile keeps its own copy on this device. A reimported recording has a new identity and can have a different canvas, even if the title matches.

## Local session recipes

Use `session record <name>` to start an opt-in local listening recipe, then
`session stop` to seal it. `session status` reports preparation, recording,
replay, errors, and incomplete capture. `session list` lists names;
`session inspect <name>` validates and describes one without playing anything.

`session play <name>` asks before replacing current playback and the queue.
Use `--yes` only when you explicitly intend that replacement. During replay,
`session seek <seconds|mm:ss|hh:mm:ss>` restores effective recipe state and
`session stop` stops replay. Ordinary playback/queue controls remain guarded.

Replay supports verified finite local files and freshly verified public YouTube
identities in flat or nested queues. Missing/changed provider identity or duration stops
replay; no other recording is substituted. Generic URLs/podcasts and preferred
regions are not supported for replay. Version-three recipes also restore supported
two-source equal-power crossfades and their frozen program gains. Nested groups,
effective order, duplicate occurrences, seeds and policies are preserved; private
group names are replaced with generated labels. Older recipes are validated and
upgraded in memory without modifying the original file.
Source seeks or gain-setting changes during an overlap remain unsupported;
use recipe-relative seeking to restore an already recorded mix. Stop active sleep,
station, Focus, loop, and stem sessions first. No audio recording, terminal
commands, paths, signed URLs, deletion, downloads, or credentials are stored in
the journal. ReplayGain settings are included; local EQ and volume are not.
See [Session recipes](docs/SESSION_RECIPES.md) for exact limits and timing behavior.

## Radio

| Command | Purpose |
| --- | --- |
| `radio search <query>` | Search the station catalog |
| `radio list [favorites]` | List available or favorite stations |
| `radio play <station>` | Play a station by ID or slug |
| `radio add <URL> [name]` | Add a direct station URL |
| `radio info <station>` | Show station and endpoint health information |
| `radio metadata` | Show current ICY metadata |
| `radio resync` | Restart the active radio stream at the live edge |
| `radio favorite <station> [off]` | Set or clear favorite state |
| `radio health [station]`, `radio refresh [station]` | Probe cached or freshly resolved endpoints |
| `radio leveling on|off|status` | Control optional live loudness leveling |
| `radio credentials set|status <station> [username]` | Store or inspect private-stream credentials in the OS keychain |
| `radio credentials delete <station> [y|yes|--yes]` | Confirm and delete a private-stream credential |
| `broadcast profiles|start|stop|test|status` | Control one configured Icecast source broadcast |
| `broadcast credentials set|status <profile>` | Store or inspect broadcast credentials in the OS keychain |
| `broadcast credentials delete <profile> [y|yes|--yes]` | Confirm and delete a broadcast credential |

Station availability is external and cannot be guaranteed. Endpoint failure
does not silently become success; Mariana reports health and failover state.

## Discord Presence

Discord Rich Presence is optional, off by default, and uses local Discord RPC.
It does not use OAuth or require an end-user token.

| Command | Purpose |
| --- | --- |
| `discord presence status` | Show mode and publisher state |
| `discord presence app` | Publish only that Mariana is running |
| `discord presence track` | Publish sanitized title/artist when safe |
| `discord presence session` | Add safe album/source/timing context when available |
| `discord presence refresh` | Republish the current projection |
| `discord presence off` | Clear presence and disable publishing |

Paths, URLs, filenames derived only from paths, cookies, tokens, browser
profiles, queue contents, device names, and host identity are never published.
Mariana packages its public Discord Application ID; users do not configure an
application, secret, token, or account. `status` distinguishes not configured,
the local RPC dependency being unavailable, Discord Desktop being absent, and
a lost transport that is retrying. If it reports connected but no activity is
visible, check Discord's Activity Privacy setting. Discord absence or failure
never affects playback or startup.

## Settings

| Command | Purpose |
| --- | --- |
| `accounts list` | Show available browser sign-ins, previously confirmed identities and saved public profiles. See [Connections](docs/CONNECTIONS.md). |
| `accounts connect <service>` | Open the official consent screen. For Last.fm, return and enter `accounts finish lastfm`. |
| `accounts verify\|activity\|disconnect <service>` | Recheck identity, show supported listening history or playlists, or remove a local authorization. |
| `accounts link <service> <username>`, `accounts open\|unlink <service>` | Save, visit or remove a public profile bookmark. |
| `tui` | Open the [terminal workspace](docs/TUI_CAPABILITIES.md). Press F6 to browse commands, : or F1 to type one, Ctrl+O for output, and Q from a workspace view to return to the prompt. With `python main.py --tui`, Q asks to exit Mariana. |
| `web session --public` | Open the same Flow and Console over HTTPS. On the host, verify the code and type `web approve CODE transport` or `web approve CODE all`. The host can install cloudflared during setup or on first public use. The relay can see session traffic. Paired devices stay approved until disconnected, revoked or closed. Use `web devices`, `web revoke ID` and `web close`. [Permissions](docs/PUBLIC_WEB_SESSION.md) |
| `web session [flow|console] [--trust [--share-output]]` | Pair native Console or Flow. At the paired terminal, type `web help` for browser controls and `web revoke` to restore per-command review. [Connection and host capabilities](docs/SURFACE_PARITY.md) |
| `theme PRESET` | Select aurora, windows, kitty, gruvbox, winamp (Classic Amp), napster, dracula, vampire, vamp or redblood |
| `theme colors` | List editable chrome and terminal color tokens for the selected preset |
| `theme color chrome.accent #ef839d` | Save a six- or eight-digit hex override for this preset. Every listed token is editable. |
| `theme reset` | Restore this preset’s original colors |
| `theme list`, `theme current` | List presets or show the active one |
| `banner status`, `banner show` | Inspect occasion greeting policy or redraw the startup banner |
| `banner occasions on|off` | Enable or disable date-aware greetings without hiding the normal banner |
| `banner country auto|<ISO>` | Use the operating-system region or an explicit two-letter country code |
| `banner subdivision <code|none>` | Select a supported state/province calendar; an invalid code lists available choices |
| `banner country detect [--yes]` | Confirm a country-only network lookup, then save that country; never runs automatically |
| `banner preview YYYY-MM-DD`, `banner help` | Preview the greeting, verse and colors for a date or explain calendar controls |
| `desktop open <panel>` | Open mini, queue, playlists, albums, downloads, sleep, or station from inside the desktop terminal |
| `desktop close [tray|quit|status]` | Hide to the system tray on window close (default), quit on close, or show the current policy |
| `autonext [on|off|status]` | Configure automatic queue progression |
| `sleep <duration> [pause|stop] [fade <duration>]` | Start a session-scoped sleep timer |
| `sleep status`, `sleep cancel` | Inspect or cancel the sleep timer |
| `youtube auth status|set|signin|clear|test ...` | Set a browser profile, open it for guided sign-in on Windows, or verify access |
| `replaygain on [track|album|auto]`, `replaygain off` | Enable or disable non-destructive normalization |
| `replaygain mode <track|album|auto>`, `replaygain preamp <dB>` | Configure ReplayGain selection and preamp |
| `output device` | Show the operating system default and Mariana's active-device handoff state |
| `include downloads`, `exclude downloads` | Configure managed-download library inclusion |

There is no general `config set` command. Other validated settings remain in
Mariana's writable user settings file.

### Personal interaction hotspots

Local interaction history is disabled by default. It stores successful play,
pause, and seek actions, not listening duration or global popularity.

```text
hotspots status
hotspots enable
hotspots disable
hotspots retention 90
hotspots logging on
hotspots clear --yes
hotspots current 10 linear
hotspots current 10 log1p
```

Retention accepts 1–3650 days. Disabling capture retains existing history; clearing
requires explicit confirmation. Ordinary logging is optional and independent of
structured persistence. See [capture and aggregation](docs/PERSONAL_INTERACTION_HOTSPOTS.md)
for privacy, overflow, shutdown, and normalization behavior. The visual overlay is
a separate delivery.

## Diagnostics

| Command | Purpose |
| --- | --- |
| `now`, `progress` | Inspect active playback |
| `media advisory [current\|index\|indexed-path]` | Inspect explicit-content, NSFW, provenance and any declared minimum age for this recording. |
| `media advisory set explicit <explicit\|clean\|clear> [target]` | Save or clear your profile's explicit-content label separately from the source's declaration. |
| `media advisory set nsfw <flagged\|unflagged\|clear> [target]` | Save or clear an NSFW label for audio or video. |
| `media info|probe|metadata [current|index|path]` | Show catalog and FFprobe metadata |
| `media stream-url` | Show the full HTTP(S) input URL from the last failed playback in the native terminal |
| `media fingerprint [current|index|path] [--full]` | Show or calculate a Chromaprint fingerprint |
| `media identify [current|index|path]` | Resolve a conservative AcoustID/MusicBrainz identity |
| `media identify [current|index|path] --candidates` | List candidate recordings and scores without choosing an identity |
| `media identify key` | Enter an AcoustID application key at a hidden native-terminal prompt for the current session |
| `media album [current]` | Look up the current YouTube recording by artist, title and duration in the Apple Music catalog. Verified results are cached locally. |
| `media local-match current` | Check for one strong local copy. The displayed item number follows the current list. Use the returned `library info` command after the list changes. |
| `media video-cache status`, `media video-cache clear` | Inspect picture cache use or release the retained data. |
| `tools status` | Show FFmpeg, FFprobe, FFplay, fpcalc, rsgain, and JavaScript-runtime status |
| `tools setup`, `tools install`, `tools repair` | Configure or provision managed media tools |
| `setup status`, `setup resume`, `setup repair` | Inspect or recover transactional first-run setup |
| `library status`, `library errors`, `library verify` | Inspect profiler and catalog health |
| `replaygain status`, `replaygain verify` | Inspect active gain or run the rsgain verification probe. Verification and manual scans requiring rsgain offer host-confirmed setup where a managed installer is available. Enter **folders** or paste a full path during setup to keep the verified archive or choose the tools directory. |
| `discord presence status` | Inspect presence without changing its mode |
| `station status`, `broadcast status` | Inspect background station or broadcast state |
| `hist`, `history [count]`, `open history` | Open persistent history or show its entry count |
| `check_dev` | Show whether development mode is active |

There is no consolidated `doctor` command yet. Use `tools status`,
`library verify`, `setup status`, and the feature-specific status commands.

## Dangerous/destructive commands

| Command | Effect and safeguard |
| --- | --- |
| `rm <index|path> [y|yes|--yes]`, `del ...` | Confirms, then sends indexed local media to the OS trash; it refuses URLs, directories, and paths outside the indexed library |
| `playlist delete <name> [y|yes|--yes]` | Deletes a playlist record, not media files; prompts unless a bypass token is supplied |
| `playlist clear <name> [y|yes|--yes]` | Confirms before clearing playlist contents without deleting media |
| `queue clear [y|yes|--yes]` | Confirms before clearing queue occurrences without deleting media |
| `library clean --missing [y|yes|--yes]` | Confirms before permanently removing missing-file tombstone records, never media files |
| `setup restart [y|yes|--yes]` | Confirms before resetting setup progress while preserving settings, media, history, library data, and preferences |
| `rename short ... [y|yes|--yes]` | Renames an indexed media file without prompting when bypassed; use `--dry-run` first |
| `refresh all [y|yes|--yes]` | Confirms before refreshing library metadata and related state |
| `lyrics edit [y|yes|--yes]` | Bypasses only creation of a missing adjacent `.lrc`; editing an existing sidecar needs no prompt |
| `exit|quit [y|yes|--yes]` | Bypasses only the normal exit confirmation |

Confirmation tokens are command-scoped; Mariana never strips a trailing `y` or
`yes` globally. Bare forms are recognized only as a final, unambiguous argument.
If a playlist, album reference, or indexed path is literally named `y` or `yes`,
leave it in the normal positional slot and use `--yes` as the bypass flag.

## Common workflows

Play local media:

```text
library status
all
1
now
```

Search and play online media:

```text
/ys artist title 5
/yl https://www.youtube.com/watch?v=...
/ml https://soundcloud.com/artist/track
```

Build and navigate a queue:

```text
queue add 4
queue add 9
queue ys "artist title" 5
queue list
autonext on
queue next
```

Download media in the current session:

```text
download-ya current --yes
download-ml https://soundcloud.com/artist/track mp3
download-ya status
```

Seek and fade:

```text
seek +30s
seek 50%
fade to 35 in 3
fade out 10
```

Inspect and maintain the library:

```text
library roots
library scan changed
library status
library errors
```

Enable privacy-scoped Discord presence, then disable it:

```text
discord presence status
discord presence track
discord presence off
```

Inspect runtime health:

```text
tools status
setup status
library verify
help diagnostics
```

## Desktop terminal behavior

In the Electron terminal, Ctrl+C copies selected text. With no selection it
sends an interrupt to the Mariana PTY. When a secondary terminal view exits,
that view closes cleanly and a remaining view becomes active; the desktop
restart action explicitly starts a replacement session.

## Compatibility aliases and retired commands

These testing-snapshot aliases remain recognized and route to modern behavior:

| Aliases | Behavior |
| --- | --- |
| `.`, `.*` | Show the current media name or full reference |
| `+`, `-`, `.+`, `.-` | Historical next/previous display or play forms |
| `.arand`, `=arand`, `arand`, `arand*`, `/arand` | Historical random-media forms |
| `mute` | Alias for `m` |
| `vh`, `volh`, `volumeh` | Player-volume compatibility forms |
| `dl-yv`, `dl-ya`, `dl-ml` | Download command aliases |
| `/ysq` | Queue the selected YouTube search result without starting playback |
| `/reddit-session`, `/reddit-sessions`, `/rpan` | Recognized retired RPAN forms; no network action occurs |

`beta [on|off]` remains recognized and explains that formerly gated features
are always available. Misspelled download commands offer a correction and do
not execute. The legacy Google Drive `weblinks` collection and RPAN service are
retired; use radio, queue, and supported online-source commands instead.

## Read-only paired desktops

`room` is a local-network companion foundation, not a public room or a chat
service. Nothing listens or reconnects automatically at startup. Opening Home
does not enable pairing. Every paired device initially receives only permission
to read a sanitized current-playback snapshot; it cannot seek, change queues,
browse files, download media, or publish anything.

On the host, choose its actual private IPv4 address and an available port:

```text
room host 192.168.1.10 8765
room status
room invite "desktop-invitation.json"
room status
```

Operations are queued in the background. Use `room status` to inspect completion
before proceeding. Omitting the port selects an available temporary port. Use a
fixed port when restarting an already paired host. No router or firewall rules
are created; existing network policy can prevent connection.

Share the new invitation file only with the intended recipient. It contains a
single-use pairing secret and expires after five minutes. Compare the host's
full certificate fingerprint using a separate trusted channel, not merely the
same invitation file. On the recipient:

```text
room connect "desktop-invitation.json" <verified-host-fingerprint> "Music desktop"
room status
```

Compare the displayed device proof on both desktops. Then the host uses
`room requests` followed by `room status`, and explicitly approves the matching
request with `room approve <request-id> <verified-device-proof>`.
`room reject <request-id>` refuses it. On the recipient, `room poll` checks
approval and `room now` fetches the host's current status. Inspect each result
with `room status`; no automatic remote playback commands are available.

`room devices` lists trust records. `room revoke <device-id>` prevents subsequent
access. `room stop` stops the listener and pending invitations for this run but
preserves approved trust. `room cancel` cancels a pending outgoing pairing;
`room disconnect` forgets the outgoing connection and its local credential. It
does not replace revocation on the host. Delete invitation files after use.

Credentials require supported operating-system protected storage. An unavailable
or plaintext-only backend is refused, without a file or environment-variable
fallback. See [paired desktop boundaries](docs/PAIRED_DESKTOPS.md) for resource
limits, trust lifecycle, and the separate two-device acceptance requirement.

## Artist chat rooms

Run `fanroom help` for account setup, room membership, message reads, posting and reporting on your chosen Matrix homeserver. See [artist chat rooms](docs/FAN_ROOMS.md).


## Artists and culture

Use `home search` to list the bundled programmes and radio stations offline.
For example, `home search language:de` filters by language and
`find --in catalogue provider:SomaFM 2` lists at most two matching sources.
Filters include `title:`, `creator:`, `programme:`, `provider:`, `language:`,
`region:` and `category:`. Quote a multiword term as a single argument.
`home details wfmu` displays the available actions and restrictions.
Only `radio play wfmu` requests playback. Catalogue search never opens a stream,
downloads a feed or searches individual episodes. Date filters return no entries.

Use `home sources QUERY` to search offline or open `home` for music press, record directories, performance channels,
festivals and conventions. The `artist` commands work in the terminal and in
Electron's terminal. Use `artist discover` for artists with recently indexed or
upcoming releases, `artist emerging indie` for recently formed groups tagged indie,
or `artist search Suggahunny` to look up a specific performer. If MusicBrainz has no result or cannot be reached, Mariana also searches Apple Music (US by default). Copy the artist ID
from the results into `artist follow ID` (a MusicBrainz UUID or `apple:NUMBER`). Read your list offline with `artist list`.
Run `artist releases`, `artist tracks` and `artist news` to check your follows.
Add a followed ID to narrow any of these checks. Use `artist refresh` to save new items, `artist inbox` to read updates offline, and `artist read all` to acknowledge them. Remove a follow with
`artist unfollow ID`. Coverage and source status are in
[Artist discovery](docs/ARTIST_DISCOVERY.md).

For release, radio and episode choices, use `home picks [query]`, copy the displayed
`home pick <card-id> [page]` command, and inspect `home choices`. Use
`home versions <revision> <row>` for track versions, then `home play <revision> <row>`
or `home queue <revision> <row>`. Use `home cancel` to close the selection.
See [terminal player capabilities](docs/TUI_CAPABILITIES.md) for navigation, settings and host-specific features.

### Music walls and listening history

In the Mariana prompt, `wall help` lists the commands. Quote multiword titles,
artist names and review text. The desktop terminal and native CLI use the same
SQLite wall. Browser and phone profiles live on their own device.
In the browser, open **Exchange walls**, choose **Show my JSON**, then
**Download JSON**. The phone apps offer **Share JSON** when the system share
sheet accepts files and **Copy JSON** otherwise. The selected text can also
be copied using the system text menu.

```text
wall profile Vivan
wall add album "KATSEYE" "SIS (Soft Is Strong)"
wall article "My Artist" "Release notes" "How we recorded the opening track."
wall review "KATSEYE" "Touch" 4 "The vocal layers are my favorite part."
wall listen current
wall history
wall stats
wall quiz
wall badges
wall export "my-music-wall.json"
wall import "friend-wall.json"
wall profiles
```

Use `wall follow PROFILE-ID` after importing to include that wall in `wall feed`.
`wall matches` reports the share of distinct artists in common across the union
of two selected music collections. Re-import a newer snapshot to update it.
The snapshot identifier associates a file with an imported profile. Accept
updates from people you trust. `wall forget PROFILE-ID` removes the local
import. Your export contains your wall posts, profile ID and display name.
Actual playback history and top artists are private local views of catalogued
play starts recorded under the existing hotspots preference. Publishing a
listen to the wall takes an explicit `wall listen` command.
