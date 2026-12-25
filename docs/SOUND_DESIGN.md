# Sound design

The [artist pilot](ARTIST_CATALOG_PILOT.md#five-open-workstreams) tracks the proposed real-time effects listening benchmark and its desktop, mobile and browser qualification.

Use `fx presets` to list factory racks and your saved racks, then try `fx preset choir` while a track plays. In the native TUI enter commands with **:**. In the portable player, open **Studio → Sound design**. Choose a preset and use **Apply preset** to replace the rack or **Add layer** to append it. Electron uses the same native FX commands in Console. Effects begin dry each launch.

| Command | Result |
| --- | --- |
| `fx preset vocal-booth` | All-media de-essing and short room reflections |
| `fx preset glue-bus`, `fx set mid-threshold -24` | Apply three-band compression and adjust the middle threshold |
| `fx set band-monitor low`, `fx set band-monitor all` | Isolate the bass in the wet path and restore the full spectrum |
| `fx preset synth-voice` | Vocodes the input signal onto a 110 Hz sawtooth carrier and adds chorus |
| `fx set pitch -3` | Shifts pitch down three semitones during playback, preserving the source playhead |
| `fx set tune 75` | Set automatic pitch-correction strength for a single voice. Default scale is chromatic |
| `fx tune Bb minor` | Set the key and scale, enabling 100% correction if the selected layer was untuned |
| `fx set formant -3` | Move the voice's resonances down three semitones while leaving its fundamental in place |
| `fx set preserve-formants on` | Keep vocal resonances near their original frequencies during pitch shifting and tuning |
| `fx set retune-ms 65` | Smooth pitch correction over time. Valid range is 0–250 ms |
| `fx set deess 70` | Reduces sibilance on any input, including music and the microphone |
| `fx set chorus 45`, `fx set room 25`, `fx set delay 30` | Stereo modulation, room reflections and rhythmic repeats |
| `fx set drive 20`, `fx set tremolo 50`, `fx set robot 70` | Soft saturation, 5 Hz amplitude modulation and ring modulation |
| `fx set bitcrush 75`, `fx preset bit-sampler` | Reduce bit depth and hold output samples for a lo-fi digital effect |
| `fx set tapestop 80` | Slows the captured sound to silence over about 0.82 seconds while the source playhead continues. Set the amount to zero to release it |
| `fx duplicate 1`, `fx label 2 harmony` | Copy a layer with its settings and bypass state, then give the copy a name |
| `fx replace 2 choir`, `fx undo` | Replace only layer 2, or undo the most recent layer edit. The last 16 layer states are kept in memory. Pulse and saved files are independent |
| `fx racks`, `fx inspect evening` | List saved sets or inspect their layer order without changing playback |
| `fx create evening`, `fx update evening` | Create a new rack or replace an existing rack. Create rejects name collisions |
| `fx copy evening late`, `fx rename late night` | Duplicate or rename a saved set without changing the active rack |
| `fx delete night confirm`, `fx restore night` | Move the saved rack to Deleted racks or recover its latest removed copy. Rename an existing rack first if it uses the same name |
| `fx save evening`, `fx load evening` | Save or recall the complete rack in the current profile. Save again to update it |
| `fx mic on`, `fx mic off` | Start or stop local headphone monitoring with the same rack and an independent DSP instance |
| `fx status`, `fx off` | Inspect or bypass the rack. A microphone already in use continues monitoring dry until `fx mic off` |
| `speed 0.8`, `speed 1.25`, `speed 1` | Change speed on the current finite, seekable native track with pitch preserved. Use `speed status` to inspect the native rate. The portable player also supports `speed RATE`. [Timing and limits](SPOKEN_LISTENING.md) |
| `fx tempo 0.8 "song.wav" "practice.wav"` | Native offline time stretch between 0.5× and 2×, preserving pitch and writing a new WAV |
| `fx plugin install NAME ZIP_OR_HTTPS_URL SHA256` | Explicitly install a verified vendor ZIP in the active listener profile |
| `fx plugins` | List vendor packages installed in this profile |
| `fx plugin "Effect.vst3" "voice.wav" "processed.wav"` | Render through a locally installed effect, in a separate native process, with its default parameters |

Use `fx presets FILTER` to narrow the catalogue and `fx controls` for parameter units and defaults. The rack supports up to four ordered layers with independent settings, dry/wet mix, gain and bypass. Old saved racks load as a single layer. The browser editor exposes the layer order and parameters. The browser meter and native `fx meters` show input and output peak amplitudes per active layer (1.00 is full scale). The native output meter is taken before graphic EQ and master volume.

| Command | Result |
| --- | --- |
| `fx add dusty-tape` | Append a preset layer |
| `fx set mix 25 2` | Set the second layer to 25% wet |
| `fx set chorus-rate 0.35 2` | Set the second layer's chorus rate in hertz |
| `fx move 2 1` | Move the second layer before the first |
| `fx bypass 2`, `fx remove 2` | Toggle bypass or remove the second layer |

Reverb adds a feedback tail with adjustable decay. Room controls the spacing of short stereo reflections. Convolve applies a built-in synthetic stereo finite impulse response with adjustable size and blend. Tape and digital recipes combine noise, wobble, spectral loss, drive and bitcrush. Chromatic tuning estimates a monophonic 70–900 Hz fundamental. Dense backing tracks, polyphonic vocals and breaths can make its pitch estimates unreliable.

### Multiband dynamics

Use **Studio → Effects → Processor → Multiband** on the host or approved paired controller. The CLI and portable player expose the same settings. See [Three-band compression](STUDIO_FX_NEXT.md#three-band-compression) for all 16 controls, band audition, nine starting points and the gain-reduction meter.

### Vocal tuning

For a gently corrected B-flat minor vocal, enter these in the native or portable Console.

```text
fx preset natural-tune
fx tune Bb minor
fx set tune 80
fx meters
```

`fx tune KEY SCALE [LAYER]` preserves a nonzero correction strength. Use
`fx set tune-key KEY [LAYER]` and `fx set tune-scale SCALE [LAYER]` to configure
a layer before enabling correction. Keys accept sharps and flats. `fx controls`
lists the available scales and ranges. The `natural-tune`, `hard-tune`,
`formant-up` and `formant-down` presets are also available in **Studio → Sound design**.
The target note, detected frequency and applied correction in cents are shown by
`fx meters` and in the portable meter. Manual pitch transposition is applied
after correction to the chosen scale.

A nonzero formant setting shifts the spectral envelope relative to the original
voice, independently of manual pitch or tuning. At zero, enable
`preserve-formants` to hold the original envelope while changing pitch. The
optional envelope processor adds approximately 43 ms of buffering per active
layer at 48 kHz, in addition to the pitch shifter and audio device. Use one
vocal layer for live headphone monitoring. Tuning is designed for one clear
voice and leaves unvoiced passages untuned. Isolate vocals for predictable
results on tracks with instruments or several singers. Formant controls apply
to the whole input signal on that layer.

### Reference effects

| Reference | Mariana implementation |
| --- | --- |
| Room, chamber, plate and hall sounds in Valhalla VintageVerb | Original room and adjustable feedback-reverb recipes. [ValhallaDSP walkthrough](https://www.youtube.com/watch?v=mP7oZVhkSAc) |
| Noise, Wobble, Distort, Digital, Space and Loss in RC-20 | Separate texture and space controls with combinations for tape and digital color. [XLN Audio quick-start](https://support.xlnaudio.com/hc/en-us/articles/40330661659805-Interface-Overview-and-Quick-start-guide) |
| Hybrid Reverb, Chorus-Ensemble, Echo and Utility in Ableton Live | Synthetic convolution, controlled feedback decay, chorus rate and depth, repeat timing, width and gain. [Ableton audio effects reference](https://www.ableton.com/en/manual/live-audio-effect-reference/) |
| Lane mixing and signal-path controls in Snap Heap | Ordered layers with dry/wet, bypass and gain. [Kilohearts lane and routing documentation](https://kilohearts.com/docs/snap_heap) |
| Global dry/wet and rack gain in Soundtoys Effect Rack | Independent blend and gain for each stage. [Soundtoys Effect Rack](https://www.soundtoys.com/product/effect-rack/) |
| Dynamics, Maximizer and Transient/Sustain processing in Ozone 12 | Multiband dynamics, true-peak limiting and transient shaping remain candidates for dedicated modules. [iZotope module comparison](https://www.izotope.com/en/products/ozone/engineers) |
| Real-time output observation in Pro-R 2 | Input/output peak levels per layer. [FabFilter analyzer documentation](https://www.fabfilter.com/help/pro-r/using/spectrumanalyzer) |

WAV impulse-response import, parallel buses, continuous parameter automation, real-time spectrum plots and live third-party hosting are pending.

## Routing and setup

* **Native CLI, TUI and Electron's Mariana console** apply rack controls to the native local-listening output before graphic EQ and master volume. `eq` continues to control the existing graphic EQ. `eq deesser` retains its spoken-media setting. Leave it off when using the rack de-esser on spoken material to avoid applying both. Playback recording, broadcast and audio identification taps retain their original source signal.
* **Microphone** uses a separate mono input and stereo output at 48 kHz. Connect headphones before starting. Native monitoring needs a working duplex PortAudio device, NumPy and sounddevice. The default native dependencies include SciPy for the vocoder and de-esser. Browser monitoring needs microphone permission, a secure origin (HTTPS or localhost) and Web Audio worklet support. The monitor plays locally. It does not record a file or send the microphone to other applications. Stop it explicitly with `fx mic off`.
* **Portable browser, FLOW and the mobile web wrapper** apply the rack to local files, generated arrangements and microphone monitoring. Direct remote media stays on its ordinary media element to preserve CORS-compatible playback. The browser's listening-speed selector and `speed RATE` change ordinary media speed in real time. A native DJ deck supports real-time varispeed from 0.25× to 4× using `dj rate A 1.25`. The native main player's `fx tempo` command renders a new file. A DJ deck and the main-player monitor have independent signal paths.
## Optional VST3 and Audio Unit effects

Third-party effect binaries and their separate Python host are absent from the base installer. The factory rack works immediately. To install one portable effect package, get its platform-specific vendor ZIP and an independently published SHA-256 digest. From the native Mariana command prompt run:

```text
fx plugin install my-effect "D:\Downloads\Vendor-Effect.zip" <sha256>
fx plugins
fx plugin my-effect "voice.wav" "processed.wav"
```

You can give a direct vendor HTTPS ZIP URL instead of the local path. Mariana downloads or copies the archive on this explicit command, verifies its SHA-256 before extraction, and installs it under the current profile's FX folder. The ZIP must contain one .vst3 bundle or, on macOS, one .component bundle. Downloading and listing never load the plug-in. Packages with license managers, installers or symbolic links use the vendor installation process. You can pass the resulting plug-in path directly to `fx plugin`.

For rendering from a source checkout, first install the optional host in its active Python environment with `python -m pip install --only-binary=:all: pedalboard==0.9.26`. For a packaged release, point `MARIANA_PLUGIN_PYTHON` to a compatible external Python with Pedalboard installed and then launch the application from that environment. On Windows, a separate host environment keeps the native distribution small:

```powershell
$pluginHost = Join-Path $env:LOCALAPPDATA 'Mariana\plugin-host'
python -m venv $pluginHost
$env:MARIANA_PLUGIN_PYTHON = Join-Path $pluginHost 'Scripts\python.exe'
& $env:MARIANA_PLUGIN_PYTHON -m pip install --only-binary=:all: 'pedalboard==0.9.26'
```

Launch Mariana from the same PowerShell session so the application inherits the environment variable. On macOS and Linux use the environment's `bin/python` for `MARIANA_PLUGIN_PYTHON`. Match the host interpreter and plug-in to the operating system and CPU.

Render effects from vendors you trust. The helper loads native plug-in code in a separate process with your OS account's permissions. The separate process protects main-player responsiveness. It renders with the plug-in's default parameters and exactly the source duration. A crash or timeout prevents activation of that output. Classic VST2, instruments, GUIs, live third-party inserts, parameter automation, and unbounded effect tails remain outside this renderer. [Pedalboard API](https://spotify.github.io/pedalboard/reference/pedalboard.html) · [Plug-in compatibility](https://spotify.github.io/pedalboard/compatibility.html)

## Verification and remaining work

The Python tests send stereo samples through the native player's real output callback, verify the pitch change, measure chromatic correction, check all presets, reset delay memories across a source change, drive the duplex microphone callback with a test stream and run an actual FFmpeg tempo render. The browser tests run both worklet processors with stereo buffers, assert echo timing, octave shifts and correction, then exercise the web commands and profile storage. Native and browser tests verify that bitcrush keeps the same output across callback boundaries. Native package tests cover opt-in installation, mismatched hashes, rejected archive paths and symlinks, and alias selection for an offline render.

A Linux acceptance run drove the complete native application through first-run tool selection and the regular CLI prompt. It saved and loaded a choir rack, played the Twinkle arrangement through FFmpeg, changed its speed to 1.25×, paused, sought, inspected FX and profile status, and exited cleanly. The timed stereo PCM sink captured more than 72,000 non-silent frames. A separate terminal session opened the full TUI, searched its palette, inspected the rack and played the arrangement. The Linux system's audio device was simulated for these checks.

Physical microphone and device-loopback latency, commercial plug-in interoperability, wearable effects, live VST hosting, MIDI instruments, selectable vocoder sidechains/carriers, real-device latency for the formant and tuning controls, persistent whole-song automation, mastering-grade adjustable crossover slopes and spectral resonance suppression are pending. The factory racks are original algorithms and presets. Third-party product libraries and presets require their own installations and licenses.

## Pulse FX in the portable player

In **Studio → Sound design**, expand **Pulse · Time and volume banks**. Use a local audio file, select a bank, press **Load bank**, then **Enable**. Both 36-pad grids, point and step editing, tap tempo, live meters and the Pulse Console controls are available. The insert follows the ordinary effects rack. Remote links, local video and mic monitoring stay outside this insert. Save the rack explicitly before reloading the page. See [portable Pulse](STUDIO_FX_NEXT.md#pulse-in-the-portable-player) for a reproducible example and browser checks.

## Pulse FX on the desktop

Use Explore commands, Console or the native terminal to control the same
insert. In Electron, `fx pulse open` and the **FX · Pulse** shortcut open the
curve editor. **Commands ↗** returns to Explore commands with `fx pulse `
filled in. Closing the editor releases MIDI and momentary gestures while
leaving the insert enabled. The portable browser has its own audio engine.

Play a track or stream. To hear the timing effect by itself, try these
commands one at a time.

```text
fx pulse time 2
fx pulse volume 1
fx pulse bpm 120
fx pulse on
fx status
fx pulse off
```

| Command | Effect |
| --- | --- |
| `fx pulse help`, `fx pulse status` | Show the available controls or current settings. |
| `fx pulse pads time`, `fx pulse presets volume gate` | List the current pads or search the factory library. Each lane has 36 editable pads and 216 assignable presets. |
| `fx pulse assign time 12 lurch-8` | Replace pad 12 and select it. Save the rack first to keep the old curve. Selecting an existing pad leaves its curve intact. |
| `fx pulse mix time 60`, `fx pulse set attack 5` | Use a 60% wet time mix and 5 ms attack. |
| `fx pulse beats 4`, `fx pulse sync bar`, `fx pulse align` | Set a four-beat cycle, queue switches for a bar boundary and mark the downbeat while playing. |
| `fx save live-set`, `fx load live-set` | Store or recall the layers, both pad banks, selected slots, settings and Pulse enablement. Loading an older rack bypasses Pulse. |
| `fx pulse off`, `fx off` | Bypass just Pulse or the whole monitor rack. Use `fx mic off` to release the microphone. |

Pulse banks and controls are stored under the current profile. The editor
can migrate its previous local bank when a profile has no saved settings.
A cold start leaves Pulse off. Loading a saved rack can enable it.

Play a track or stream and open **FX · Pulse** in the bottom toolbar. Start at low volume. Set the tempo manually or tap it several times. Choose **Enable** and click **Set downbeat** on beat one. Time pad 02 plays half speed over a four-beat cycle. Choose Time 01 for normal speed, Volume 03 for an eighth-note gate, or Volume 01 for full volume. **Bypass** restores the original playback. Closing the editor keeps the current sound active. A new backend starts bypassed.

The blue Time curve reads up to eight beats back from a rolling stereo buffer. A horizontal line keeps the speed constant. A rising line reaches further into the past. The amber Volume curve shapes the gain from zero to full level. Both use the same cycle and tempo. A four-beat cycle gives the labelled speeds on the factory pads. Changing the cycle changes the slope and speed. Playback stays live until the requested history is available. A track change or decoder reset clears the history.

- Pick pads independently or use **Link slots**. Switch immediately, on the next beat, or at the next four-beat bar. The outlined pad is selected and a green dot marks the one currently heard.
- Click the grid to add a point, drag to move it, or focus it and use arrow keys. Alt bypasses the grid. The curve setting changes the segment after the selected point. Delete or right-click removes an internal point. Overlay shows both envelopes.
- Mix each lane independently. Attack and release smooth volume changes. Tension reshapes the gain. The options include click reduction, DC filtering, higher-quality interpolation and time compensation for the volume attack.
- Hold **Hold bar** to repeat the previous four beats after they have buffered. Drag **Scratch** left or down to reach earlier audio. Release either control to return to the current stream position.
- Keys 1–9 trigger the active bank while the editor is open. **Options & MIDI** can connect an input through python-rtmidi when installed. MIDI notes 24–59 trigger volume and 60–95 trigger time. Closing the editor disconnects MIDI.
- Banks and controls save locally. Export a JSON bank before importing a replacement. Undo and Redo cover slot edits. Reset slot restores its factory curve.

The effect runs in the local monitor after the effect rack and before EQ. Downloads, recording and identification taps, and the shared program sent to other devices keep their original audio. The track clock and lyrics continue on the original timeline during repeats and reverse playback.
