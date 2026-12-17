# Listening lyrics

Open **Lyrics** in the status bar or type `lyrics` or `lyr`. The panel follows changes of track or chapter. Closing the panel clears the optional provider setting and cancels pending work. An HTTP request already in progress may complete, but its result cannot reopen the panel. Enter `lyrics status` to see the current result.

## Highlighting

**Line** highlights a phrase, **Word** fills each word at its start, and **Sweep** moves the fill continuously within each word. Mariana remembers the highlight style on this device. The default is Sweep, or Word if the operating system requests reduced motion. Controls appear when the recording includes usable word timing. Pausing, speed changes, seeking, and source and user offsets use the playback clock.

Up to four concurrent phrases can appear in the desktop view. For onset-only Lyricsfile data, a word can run to the next explicit onset or the phrase end. This gives a visual boundary that can include a pause. Incomplete timing falls back to usable line or plain text. No equal division of line durations is performed. A line-only song has no word controls. Practice scores still have their own verification requirements.

## Following overlapping singers

In Line, Word and Sweep modes, overlapping phrases use separate colors and side markers. The first four markers are solid, double, dashed and dotted. Mariana keeps each phrase’s color through pauses and seeks. With singer labels such as TTML `ttm:agent`, Mariana also follows the singer when parts change order. Unlabelled timing files distinguish concurrent phrases only. Mariana does not infer the singer from the audio. This display uses existing timing data and makes no extra network requests.

## Finding a recording

1. Mariana checks your saved choice for the current item and file version. A matching chapter has its own choice. **Find another version** lets you replace the choice. **Refresh** bypasses the choice for one automatic lookup. A new explicit choice replaces it on disk.
2. Local siblings with the same filename stem are checked in this order — `.lyricsfile.yaml`, `.ttml`, `.mariana-words.json`, `.lrc`, then embedded lyrics. TTML support covers simple timed spans in paragraphs. Enhanced LRC needs a timestamp after the final word. Ordinary LRC remains line-timed.
3. Mariana checks cached recording results and can use a previously verified fingerprint or MusicBrainz recording credits. LRCLIB searches prioritize the given spelling and performer. Some Hindi titles receive additional Roman or Devanagari search variants within five LRCLIB queries. These variants require a selection. Coverage depends on the exact recording. Try a different spelling, the credited singer, or a local timing file if a recording is missing.
4. **Try Better Lyrics while open** allows extra lookups through Better Lyrics for TTML, QQ and, when line timing is missing, Kugou. It shares the title, performer, duration and optional album. It sends no audio, local paths, fingerprint or API keys. It needs a performer and duration. A manual search can offer a fallback result for confirmation. An ambiguous LRCLIB result goes to the picker. Saved choices and local text take priority. A provider can deny an uncached request. Mariana proceeds without requesting a paid key.

## Local storage and sharing

**Lookup details** lists actual HTTP attempts and cache reads for the last lookup. An LRCLIB lookup can use a cached response. The counts describe the lyrics worker only. Local files and reads of the current in-memory display are separate from these counts.

The existing Mariana SQLite database holds choices, results, attribution and timing. Automatic word matches and explicit choices persist. Older line and plain matches become eligible for improvement after seven days. A failed automatic refresh retains a usable cached result. The separate compressed response cache has a 96 MiB / 5,000 entry limit. LRCLIB search results last three days and direct hits seven days. Empty LRCLIB replies last 30 minutes. Extra-source successes last seven days in that cache, known misses 30 minutes and TTML access denials 15 minutes. Temporary network errors do not become missing-song records. Provider cooldowns apply even during Refresh. Each computer has its own database. Git transfers code only.

In paired Flow, enable library sharing and approve session output sharing on the host, then open Lyrics on the host and in Flow. This displays the current lyrics and attribution in the approved tab. Search history, file paths and picker details stay off the link. Closing the mirror only stops mirroring. Close the host panel to end lookups. The portable web player and its mobile web assets support manual LRC and Mariana JSON import for the selected track. They clear the import on track change. They do not call external lyric providers.

## Optional local alignment

No extra packages are required for playback. Run the following from the checkout with Mariana's Python to import existing WhisperX output. Adjust the example paths.

```powershell
& $env:MARIANA_PYTHON tools/align_lyrics.py 'C:\Music\song.mp3' --transcript 'C:\Music\song.json'
```

To run models, use an isolated Python environment with WhisperX, PyYAML, requests and FFmpeg available. The first run can download large models. Audio processing takes place locally. Use audio and lyrics you have permission to process. The optional tool can align a supplied LRC or transcribe from audio if you omit the LRC.

```powershell
python tools/align_lyrics.py 'C:\Music\song.mp3' --lrc 'C:\Music\song.lrc' --language hi
python tools/align_lyrics.py 'C:\Music\other.mp3' --language hi --device cpu
```

The tool creates an adjacent `.mariana-words.json` file and refuses to overwrite it. Use **Refresh** after generating it. Music, backing vocals and mixed-language recordings can cause mistakes. Matching language models must be available. These times are labeled estimated. The desktop reader checks file size, modification time and a hash of the first 64 KiB to avoid reusing stale alignment after a file edit.

## Offline checks

With project dependencies installed, run the focused checks from the checkout.

```powershell
& $env:MARIANA_PYTHON -m pytest -q tests/test_lyric_sweep.py tests/test_continuous_listening.py tests/test_lyric_lookup.py tests/test_dock_lyrics.py tests/test_artwork_chapters.py
node --test tests/web_lyric_sweep.test.mjs
npm test -- desktop/LyricSweep.test.ts
```
