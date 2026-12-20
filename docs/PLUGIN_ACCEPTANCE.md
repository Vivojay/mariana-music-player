# Studio coverage by processor family

Use the [Image-Line edition comparison](https://www.image-line.com/fl-studio-learning-content/fl-studio-online-manual/html/app_editions.htm) as the inventory. Section numbers below are one-based row positions within each plugin category on 19 December 2026. Record the exact plugin name and version from the installation with the test results because the order can change. Each position has an open comparison. A matching control name does not establish audio, preset or automation parity.

## Repeatable comparison

Use an authorized installation. Save the dry source hash, render settings, host version and sample rate with each result. Use a 48 kHz stereo source with alternating channel impulses, sustained notes, a transient loop, level steps and a sweep. Record each render from an identical start, preserve latency before alignment, then report the alignment lag, residual RMS, largest peak difference and channel correlation. Repeat on silent input and after bypass, preset recall and a restart. Save separate CLI and Flow results for the same settings. Mark incomparable controls explicitly. An external renderer invoked with defaults still needs a controllable UI and saved-state tests.

| Category and rows | Current related Mariana feature | Remaining acceptance test |
| --- | --- | --- |
| Editors 1–3 | Capture and tempo rendering | Pitch correction on selected notes, destructive vs nondestructive edits, transient warping and undo |
| Effects 1–9 | Pitch, reverb and Pulse | Signal routing, transients, phase, transport and paired envelope tests below |
| Effects 10–22 | Drive, chorus, delay, correction, width, three-band compression and vocoder | Amplifier response, phase, bass generation, pitch tracking, multiband dynamics, carrier routing |
| Effects 23–30 | Layered rack, three-band knee controls and balance | Macro mapping, crossover reconstruction, side chain, compressor knee and channel gains |
| Effects 31–39 | Convolution, delay, drive and chorus | User impulse responses, feedback stability, modulated filtering, oscillator phase, controller evaluation |
| Effects 40–49 | Saved profiles, auto-pan, equalizer and band trims | Notes, limiting, MIDI routing, multiband dynamics, exact frequency response and pan law |
| Effects 50–60 | Reverb, Pulse, clipping, bit crushing, stereo matrix and vocoding | Phase response, send levels, masks, stereo coefficients, clip knee, XY automation |
| Effects 61–73 | Rack ordering, pitch analysis and command controls | Graph routing, external outputs, envelope followers, key and velocity transforms, sequencer and script isolation |
| Instruments 1–12 | Wavetable audition and tone generation | Synthesis voices, articulation, modulation matrices, drum models, multisample and envelope recall |
| Instruments 13–24 | Sample playback and oscillators | Slicing, soundbanks, polyphony, voice stealing, oscillator tuning, sampler envelopes and preset persistence |
| Instruments 25–39 | Tone generation and speech workflows | Pads, sample grains, sampler formats, note mapping, acoustic models and speech synthesis |
| Video and visualization 1–6 | Video playback, meters and waveform | Frame synchronization, clock, channel metering, spectral display, scene export and offline rendering |

## Three-band test record

The native and portable stages now have 16 shared multiband controls and nine recipes. Use [the setup guide](STUDIO_FX_NEXT.md#three-band-compression) to match settings between surfaces. The local reference uses a 48 kHz stereo pair with 110 Hz and 5.3 kHz tones. The automated check compares nine sample positions through the soft knee, including the first worklet boundary. Separate tests exercise summed solo bands at 8, 44.1, 48 and 96 kHz, hard-knee gain, release timing, continuity and session reset.

Keep comparisons with third-party compressors open. Measure the split slopes and phase with a sweep, compare linked gain reduction on one-sided bursts and check timed automation, latency and bypass clicks on both machines. The first-order complementary filters, linked RMS detector and 12 dB release convention describe Mariana's own implementation.

## Gross Beat reference work

The [envelope manual](https://www.image-line.com/fl-studio-learning/fl-studio-online-manual/html/plugins/Gross%20Beat.htm) describes two banks of 36 selectable positions. For each layout use both grid screenshots for numbering. Record each lane alone at 75, 120 and 180 BPM before testing linked pairs. Pre-roll at least eight beats. Keep the neutral lane flat. Exercise trigger quantization, boundary smoothing, start phase, dry mix, retriggering and selection during playback. Retain raw measurements with fixture hashes and the independent listening decision.

| Positions in Mariana | Evidence and next action |
| --- | --- |
| 1–4 | Supplied images guided ordering. Verify the sound of each populated pad independently. |
| 5–9 | Interpretations only. Obtain both original grids and matching renders for Patterns, Pitch shifter, Repeater, Stutter and Turntablist. |
| 10–15 | Original designs. Keep separate from the reference comparison. |

In the synthetic suite, [individual lane tests](../tests/test_pulse_commands.py) check all 1,080 addresses. [Combined tests](../tests/test_pulse_matrix.py) check the 540 equal-number pairs at three tempos. Both use reduced sample rates. They detect bad state and out-of-bounds audio but cannot establish reference fidelity.

## Portable Pulse reference

The portable worklet and native Pulse processor use the same 15 Mariana layouts. The automated comparison in [the worklet suite](../tests/web_portable_pulse.test.mjs) uses the rows below. It compares a native reference with selected browser samples. It does not measure an external plugin.

| Setting | Value |
| --- | --- |
| Input | One second of stereo float32 at 48 kHz, left 223 Hz sine at 0.35, right 510 Hz cosine at 0.4 |
| Factory selection | Bank 4, Time 31, Volume 5 |
| Timing | 180 BPM, one beat per cycle, phase 0.0625 beats, attack 8 ms and release 40 ms |
| Processing | Both wet mixes at 100%, tension 30%, declick, DC filter, high quality and compensation enabled |
| Comparison | 128-frame buffers, same zero start and no pre-roll, 14 stereo sample positions from frame 0 through 47,321 including frames 127 and 128. Each absolute channel error must be below 0.000001. |

The shorter bank sweep runs each of the 540 equal-number pairs on a 128-frame mono signal at 1 kHz. It checks finite, bounded output and both channels. Each slot gets a short smoke test. It does not cover a full pattern, the other 35 possible Volume partners, or desktop-only MIDI and scratch. Repeat at the device rate, compare full renders including start and seek, and measure dropouts, latency, quality and timing with actual output devices before signing off.

## Compare native and portable renders

Use the repository environment and Node 24. The offline tool generates a 48 kHz stereo, 24-bit integer PCM WAV with a sweep, held note, transients, alternating impulses and level changes. It renders 12 beats starting at zero, including eight beats of history. Use a new output directory outside the checkout. Matching files are reused. Different existing files are preserved.

```powershell
python -m tools.pulse_reference D:\Mariana-Reviews\PulseAudio --bank 4 --time-pad 31 --volume-pad 1 --bpm 120 --portable
```

The command saves the dry fixture, native wet render and JSON evidence. The optional Node process runs the checked-in portable processor in 128-frame blocks without an audio device. A pad value of zero bypasses the corresponding lane. Use `--time-pad 0` to isolate Volume or `--volume-pad 0` to isolate Time.

To compare another host, import the matching dry file, disable normalization, start at the same origin, set the same tempo and render exactly 12 beats at 48 kHz. Supply the stereo integer PCM file at 16, 24 or 32 bits. Keep the other host's settings and version with its local render. No file is uploaded.

```powershell
python -m tools.pulse_reference D:\Mariana-Reviews\PulseAudio --bank 4 --time-pad 31 --volume-pad 1 --bpm 120 --reference D:\Mariana-Reviews\PulseAudio\other-host.wav
```

The lag estimator uses a ±100 ms search on the full signal. A positive lag means the second render arrives later. Repetition can make the peak ambiguous. Check the unaligned RMS and the search boundary before interpreting alignment. The final four beats provide the measured region. Alignment uses overlapping frames only. Silent channels have no correlation score. Peak level difference is signed. An offset near zero alone does not establish equivalence.

### Offline results for this revision

The following 12 comparisons used the checked-in native engine and the portable processor in Node 24.24 on Linux. At every tempo the estimated lag was zero frames. Each cell gives the maximum absolute difference between the two channels' corresponding samples on the final four beats, in units of full scale.

| Bank | Time | Volume | 75 BPM | 120 BPM | 180 BPM |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 4 | 31 | 1 | 7.4506e-09 | 7.4506e-09 | 0 |
| 3 | 13 | 20 | 2.9802e-08 | 7.4506e-09 | 2.9802e-08 |
| 8 | 15 | 16 | 1.4901e-08 | 3.7253e-09 | 1.4901e-08 |
| 15 | 30 | 17 | 0 | 0 | 0 |

The largest observed RMS difference was 2.243 × 10⁻¹⁰ or less. These figures cover four Mariana pad pairs. They do not establish vendor fidelity or actual playback latency. The [raw measurements](pulse-comparison.json) include hashes and all control settings. Recreate the inputs with the same three tempos and each row's positions.
