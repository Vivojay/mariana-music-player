# Mariana player controls

## On desktop

Hover over the main, video or Mini seek bar to replace the bar in place with the audio waveform. Move away to restore normal progress. Press W or choose **Pin or unpin waveform** in the keyboard palette to keep it visible. W again or Escape restores the normal bar. When typing in Console or Explore, submit w or waveform with Enter. The typing area keeps its usual keyboard behaviour.

The full track fits the original bar at 1× so your first click keeps the same destination. Scroll to zoom under the pointer up to 64×, drag to pan and click to seek. Follow moves the zoomed view with playback. Select the zoom number to return to the full track. The time label previews the seek target and chapter. Shift-hover or focus the bar and press an arrow key for the original precision controls.

FFmpeg measures up to 8,192 audio peaks from a seekable recording of known duration up to six hours. Seek hotspots on the ordinary bar reflect listener actions. They stay separate from audio peaks. The renderer keeps the current recording's waveform while the timeline remains mounted. The decoder keeps up to 16 peak sets in memory and checks file size and modification time for new requests.

For uncached online audio, hovering alone does not start a download. Choose **Cache audio to see waveform** or enable repeat. R cycles through **Off → Once → Continuous → Off**. A complete cached file supplies the next replay even when predictive prefetch is off. The current repeat item has priority over speculative queue entries. The default cache holds up to four tracks and 512 MiB in total, with a 250 MiB limit per file. The initial fill can request a second copy of an already streaming track. The completion worker allows a pending fill up to three seconds to finish before falling back to streaming. Live, segmented, unavailable, oversized and expired entries cannot promise offline playback.

Use **Download** for a permanent copy in the configured music folder. Eligible sources offer MP3, and YouTube also offers MP4. Check **Media → Downloads** to follow the job. Download only recordings you are permitted to save.

**Ctrl+K** or **Command+K** opens the searchable shortcut list. Space or K toggles playback, J and L jump ten seconds, and the arrow keys jump five. Digits jump by tenths of the recording. Use F for favourite, Y for lyrics, Home for restart, and Shift+P or Shift+N for previous or next. Ordinary typing in the console and form fields stays local to that control.

Press / to focus Explore. In Flow or Library, enter a track number to open the shared console over the current view. For a command such as dl-ya, answer the prompt inside that console and press Enter once. Hide or Escape dismisses the panel while the command continues. Return to Console to pick up a pending prompt. Find keeps its interactive search cards.

## Lyrics

Use −100 ms to show a timed lyric earlier or +100 ms to show it later. Reset returns to zero. The local Mariana database remembers offsets for each recording and for individual chapters. An offset affects lyric display only.

Open **Translation & romanization**. Latin script works locally and is an approximation, especially for unvowelled Arabic. Matching line counts allow line highlighting. **Load text** displays a UTF-8 .txt or .lrc file, even if no original was found. Translations are scrollable. They do not synthesize word timestamps.

For optional network translation, set MARIANA_TRANSLATORS before launching. For example, if you already run a compatible service locally, set the environment variable to http://127.0.0.1:5000/translate. Separate up to three full endpoint URLs with the semicolon character. Use HTTPS for remote hosts. The service must accept LibreTranslate-style JSON with q, source set to auto, target and format set to text, and return translatedText. Authenticated endpoints, redirects and URL keys are unsupported.

No translation service is preselected. Selecting Translate sends lyric text to your configured endpoints in order until one succeeds. A request already in progress can finish after you close lyrics. Successful responses are cached locally for up to 30 days, subject to the listening cache size cap. Without an original, use a local text file or choose a different recording in lyrics search.

## Phones, watches and TV

Swipe the track title left for next or right for previous in the portable player. The outside edges remain available for system gestures. On supported iPhones, opt into the session's Lock Screen activity to share title, artist and playback state with the Lock Screen and Dynamic Island. Wear OS uses a scrollable layout and rotary input. The watchOS practice player offers transport controls and feedback. The tvOS preview plays the bundled practice duet or direct HTTPS media supported by the native player.

The **Mariana web and mobile preview builds** workflow has a manual **exercise_devices** option, off by default. On a GitHub branch where this workflow is available, it adds Android and Wear emulation, iPhone, Apple Watch and Apple TV simulator launches and a macOS Electron test. It uses hosted runners and can consume Actions minutes. The mobile checks install the debug builds, verify launch and process survival, and save a screenshot per successful launch. The desktop test opens the keyboard palette, filters it, sends a number through Explore and checks focus. It checks custom frame controls on Windows and Linux only.

For a host with SDKs and built apps, run python tools/smoke_surfaces.py --help. Choose a disposable simulator by ID. Android uses an already running emulator. Apple uses an available simulator and shuts it back down if the tool started it. Verify visible controls, swipe behaviour, long multilingual titles, safe areas, audio routes, haptics and background playback on target devices before release. A launch screenshot alone does not exercise those interactions.
