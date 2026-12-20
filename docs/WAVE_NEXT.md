# Waveform performance on the Studio review

For alternating waveform views, the WASM reader keeps one extra byte per full column of the secondary view after seeing the first repeated viewport. A linear pan uses the normal single batch. In the 4,096-frame alternating benchmark here, warmed JavaScript took 28.076 ms and the automatic path took 1.084 ms with equal checksums. These are local microbenchmark results. Compare with `node tools/benchmark_wave.mjs` on each target. The regression test checks every output and three kernel calls over sixteen alternating draws, including an odd trailing column.

The reader now reuses the most recent complete WASM column batch for a second view of the same immutable peaks. Each view owns its own display array. Changing the viewport invalidates the batch before entering WASM, including when the next batch traps after writing only part of its output. A separate peak array uses a separate reader. Tests count one invocation for two matching views and check results against the JS backend. The local benchmark selected SIMD. Startup, memory and frame timings still need representative devices. [Validation](TESTING.md).

The Node 24 benchmark on 20 December exercised 786,432 stereo frames at 48 kHz over 21 trials. Median analysis time was 0.491 ms on the automatic SIMD path and 2.920 ms on the scalar path. The first automatic scan took 4.098 ms. These are synthetic measurements on this Linux host. The existing `node tools/benchmark_wave.mjs` compares output and timings. Device startup and end-to-end playback measurements remain open.

## Cleared WASM memory between scans

The browser DJ engine retains at most one idle 64 KiB WASM page. It zeroes the used sample and result ranges before caching. Overlapping scans have separate instances. Cancellation releases the page and a trap switches to scalar processing. The Node regression in `tests/web_dj.test.mjs` checks clearing, reuse, cancellation and overlapping output.

A local Node 24 synthetic run scanned 131,073 stereo frames 417 times per implementation. `e0c0e3a` allocated 417 instances and `aab7fcb` allocated one. Median time per scan was 0.242 ms and 0.092 ms respectively across eleven timed groups of 32 after two warm-up groups. The first scan checked equality. These measurements used a resolved scheduler yield and exclude browser rendering, audio hardware and real scheduling delays.

At deep zoom a sample may span many columns. The reader now reuses the last single-sample result until the interval changes. A synthetic 800-pixel view of half a sample reads the array once for 400 columns. Scalar comparisons include negative, fractional and NaN input. This is an access count, not a device speed measurement.

## Compiler rejection

After the SIMD and scalar module attempts both fail, the peak reader remembers the rejected compiler. Subsequent tracks bypass the full byte scan on that runtime. A replacement compiler can be tried. A failed instance allocation still falls back for that reader. Tests cover rejection, fallback output and retry. No device-wide speedup is claimed.

## Runtime unavailable

The current reader skips byte validation when WebAssembly is absent. A test requested 32 samples from a 262,144-entry array and observed exactly 32 indexed reads. Existing SIMD and scalar parity checks passed. This test measures array access, not elapsed time. The timing tables below refer to earlier code.

## Larger peak buffers on the unified review

Eligible byte arrays of 512–262,144 samples use at most five WASM pages. Memory grows before the byte view is created. Each batch reserves one output byte per 16 input samples. Oversized, malformed, unavailable and trapped cases use the existing fallback.

Median milliseconds per changed viewport on this Linux runtime using the SIMD backend, after warm-up. Each of nine samples drew 350 moving 1,001-pixel views spanning 70% of the track. These measure column computation only.

| Input bytes | Prior `9f214ec` | Unified `f22bd18` | JavaScript |
| ---: | ---: | ---: | ---: |
| 65,536 | 0.01117 | 0.01166 | 0.05458 |
| 131,072 | 0.09667 | 0.01150 | 0.09356 |
| 262,144 | 0.17444 | 0.01201 | 0.16537 |

The smallest case showed no improvement. The two larger cases previously exceeded the compiled path's limit. Verify startup, memory and end-to-end drawing on representative PCs and phones.

## Partial final blocks · 4361c9d

The shared Console and Flow deck scan now sends the last 1 to 8,191 frames through the same SIMD reducer as the complete blocks of an eligible track. The final 128-frame bucket uses zero padding. Both extrema start at zero, so padding preserves the signed peaks. The scan clears unused samples before processing the first channel and reports only the real bucket count. If a channel traps, the scalar path recomputes the unfinished block using all channels. The 131,072-frame threshold, cooperative yields and cancellation interval are unchanged.

All 195 Node tests passed on Linux with Node 24.24.0. The new tests cover nonzero source offsets, old values in reused memory, 11 boundary sizes and a failure on the second channel. The web build generated 92 assets and the packaged HTTP check passed. Real hardware, Android and Windows timings remain open.

### Paired Linux timing observations

The input was stereo Float32 PCM at 48 kHz with 786,432 frames plus the indicated tail. Each row aggregates nine alternating process pairs using `3302d5d` and `4361c9d`. Each process measured one first scan after module import and 35 warmed scans. The table reports the median first scan, median of the warmed medians and median of the within-process p95 values. All values are milliseconds. Every timed output matched the scalar reference.

| Extra frames | First before | First after | Warm before | Warm after | p95 before | p95 after |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 0 | 4.664 | 4.404 | 0.591 | 0.572 | 1.762 | 1.490 |
| 1 | 4.292 | 4.931 | 0.586 | 0.568 | 1.474 | 1.536 |
| 8,191 | 4.492 | 4.713 | 0.701 | 0.601 | 1.968 | 1.691 |

The largest partial block improved by 0.100 ms in the warmed median. Both nonempty tails had slower first scans, and the one-frame tail had a slower p95. These small trials do not establish a startup or hardware-wide speedup.

For one local reading, run `node tools/benchmark_wave_tail.mjs . 8191` in the source root. The first argument may also point to a separate trusted checkout for comparison. Use a fresh Node process per timing. No new Windows run is required for the source review.

## Windows readings

The 72ec345 report selected WASM SIMD. Across 21 trials of 786,432 stereo frames, the automatic path recorded 1.465 ms median and 1.858 ms p95. Scalar JavaScript recorded 6.128 ms and 12.521 ms. The first automatic run took 43.206 ms. The previous dcb5a4e report recorded 2.174 ms and 2.986 ms on the warmed automatic path. These are two observations under separate loads. Avoid extrapolating these timings to whole-player startup or Python suite runtime.


## Reuse one message channel per waveform

A scan first tries the native scheduler. On fallback it creates at most one channel and closes both ports on completion, cancellation or error. A failed scheduler or port is skipped for the rest of that scan. Timer fallback and scalar parity remain covered. Concurrent scans own separate channels.

Five alternating process pairs on Linux with Node 24.24.0 used 786,432 stereo frames at 48 kHz. Each value is the median of five per-process results. Warm measurements used 21 trials per mode. The default path reported WASM SIMD. These figures measure the complete deck calculation on this fixture, including scheduling overhead.

| Source | JS median ms | JS p95 ms | Automatic median ms | Automatic p95 ms | First automatic ms |
| --- | ---: | ---: | ---: | ---: | ---: |
| dcb5a4e | 5.091 | 10.649 | 1.475 | 2.296 | 8.718 |
| Unified | 4.481 | 10.575 | 1.273 | 2.183 | 6.591 |

Repeat `node tools/benchmark_wave.mjs` on Windows. Device load and scheduler support can change the result.

Electron can calculate a full set of waveform columns in one WebAssembly call. The module writes one byte per two-pixel column into spare space after the peaks on the same fixed 64 KiB page. A final odd pixel uses the ordinary reader. The new path uses the same floating-point calculation order as JavaScript to preserve fractional pan and zoom boundaries.

- Batching starts at eight complete columns averaging at least 16 samples each. The individual reader still starts at 32 samples. Both reuse the same compiled module and one instance per eligible peak array. Treat peak arrays as immutable and supply a new array when the track changes.
- The SIMD kernel folds 16 unsigned bytes at a time. Its last vector ends at the requested boundary. Scalar WebAssembly handles engines without SIMD. A guard prevents short reads at rounding boundaries.
- If the page lacks space for output, fall back to individual range reads. Blocked or unavailable WebAssembly, sparse arrays, non-byte values and arrays outside the 512–65,536 sample range stay in JavaScript. Zoomed-in views use a direct JavaScript maximum loop with no module setup.
- A stationary viewport reuses cached columns. Playback cursor, chapter and selection overlays are separate.

## Reproduce locally

Run from the repository root with Node 24. The last command disables SIMD in that invocation only.

```powershell
node --test tests/studio_wave.test.mjs tests/web_dj.test.mjs
node tools/benchmark_wave.mjs
node --input-type=module -e "WebAssembly.validate=()=>false; await import('./tools/benchmark_wave.mjs')"
```

The benchmark checks each column in 256 panning frames at six widths, using half a track of 8,192 peaks. Each timing is the total for 256 frames before drawing. The individual path uses the existing per-column reader, including its 32-sample threshold. The automatic path uses batches through 512 pixels for this viewport and the direct JavaScript loop beyond that. Every comparison and checksum matched.

Linux x64, Node 24.24.0. Each cell reports the median across five fresh processes. Each process used two warmups and the median of five timed trials. The JavaScript, individual and automatic columns come from the SIMD-capable run. The last column uses a second group with SIMD disabled.

| Width in pixels | JavaScript (ms) | Individual (ms) | Automatic (ms) | Automatic without SIMD (ms) |
| ---: | ---: | ---: | ---: | ---: |
| 180 | 3.235 | 1.012 | 0.685 | 1.675 |
| 255 | 3.324 | 1.379 | 0.946 | 1.800 |
| 360 | 3.768 | 3.389 | 1.375 | 2.154 |
| 512 | 4.709 | 3.784 | 1.835 | 2.428 |
| 513 | 3.810 | 3.680 | 3.275 | 3.211 |
| 1,200 | 7.232 | 7.177 | 5.596 | 5.580 |

For comparison, the same script also times 18,000 individual range reads per trial.

| Samples per range | JavaScript (ms) | Scalar WASM (ms) | Automatic SIMD (ms) |
| ---: | ---: | ---: | ---: |
| 32 | 1.469 | 1.187 | 0.778 |
| 64 | 2.759 | 1.642 | 0.478 |
| 256 | 9.982 | 5.459 | 0.618 |
| 1,024 | 34.724 | 17.489 | 1.110 |

The original eight byte-peak tests passed, including counted batch calls, scalar execution, trapped calls, missing WebAssembly, odd widths and arrays that leave exactly enough or one byte too little space. Treat the timing as a local measurement. Test load, the renderer, hardware and CPU throttling can change the result.

## Signed DJ waveforms and desktop drawing

The standalone browser and phone DJ mixer now reduces decoded float32 PCM with a dedicated SIMD kernel. A separate processor is necessary because the Electron peak reader expects unsigned bytes. The change affects waveform preparation and beat detection input. The live audio graph and recording path are unchanged.

- At 131,072 frames or more, a little-endian float32 input can use SIMD. Short clips avoid setup. Each active deck analysis owns a fixed 64 KiB page. The module compiles once. Each call reduces 8,192 samples into 64 signed low/high pairs. Channels are merged after each pass, preserving out-of-phase transients.
- Input comparisons retain a positive zero baseline, ignore NaNs and preserve infinite extrema. JavaScript handles the final incomplete block. A blocked module, unsupported SIMD, unexpected input format or runtime failure falls back to the ordinary loop. If a channel fails mid-block, the loop recomputes that block from its original samples. The existing cancellation check still runs after every 1,024 buckets when more data remains.
- An unchanged Electron viewport now repaints only the strip spanning the old and new playhead or hover markers. Clipping uses integer device pixels, including at fractional zoom. A changed viewport, scale, track, size, chapter list or playback region forces a complete paint. Following a moving viewport still costs a full paint.

### Scheduling after the aa22b0c Windows run

Windows measured 77.124 ms for automatic SIMD and 75.487 ms for JavaScript on the stereo deck benchmark. Five timer yields were part of each timed call. This result alone does not isolate the time spent waiting for timers.

The updated reader requests a new task via `scheduler.yield()` where available, then tries a message channel and finally falls back to a zero-delay timer. It closes both ports after a message or delivery failure. Both the JavaScript and WASM paths retain the cancellation check after each 131,072 frames when samples remain. A resolved promise alone would not give the UI a turn.

Five paired Node 24.24.0 processes per version on Linux x64 alternated the order of the parent and updated engine. Each process tested 21 warmed calls per mode and checked every result against the JavaScript output for the same synthetic stereo buffer of 786,432 frames at 48 kHz. The table reports the median of each per-process statistic in milliseconds.

| Engine | JS median | JS p95 | SIMD median | SIMD p95 | First automatic call |
| --- | ---: | ---: | ---: | ---: | ---: |
| aa22b0c | 9.410 | 14.608 | 6.881 | 8.043 | 9.815 |
| Mixer | 4.433 | 10.234 | 1.180 | 1.881 | 5.893 |

These are elapsed preparation times for one synthetic clip. Windows, browser and physical device results remain open. The test suite covers rejected yields, unavailable or blocked channels, cleanup, cancellation before a second chunk and scalar fallback. The playback and recording paths are unchanged.

### Previous timer-based measurements

The Node benchmark also reports `deckPcm` and `painting`. Five fresh Node 24.24.0 processes on Linux x64 used 16.384 seconds of synthetic stereo audio at 48 kHz. Each process measured one cold automatic call, then 21 paired trials with alternating order. The numbers below are medians of the five per-process statistics. They include input copies, channel merging and five timer yields. Every sample pair matched the scalar calculation.

| Stereo waveform preparation | Median (ms) | p95 (ms) |
| --- | ---: | ---: |
| JavaScript | 11.016 | 22.360 |
| Automatic SIMD after warmup | 7.448 | 10.461 |

The median first automatic call was 12.015 ms. The independent run with SIMD disabled used JavaScript for deck analysis and scalar WebAssembly for Electron byte peaks. Device, timer, browser and background load all affect these timings.

A second test advanced playback by 25 ms each frame on a 1,200 × 46 CSS pixel timeline at a device scale of 1.25. The following counts include a chapter, playhead and active region across 256 frames. The benchmark uses a recording canvas to count submissions. Its `submissionUs` fields measure JavaScript work only. They exclude the browser's raster and display costs.

| Viewport | Rectangle fills | Device pixels cleared |
| --- | ---: | ---: |
| Fixed, forcing full repaint | 154,880 | 22,272,000 |
| Fixed, clipping changed areas | 3,476 | 215,354 |
| Following a moving window | 154,880 | 22,272,000 |

The regression suite compares the ordered paint layers for each device-pixel column over 270 frames with seeks in both directions, hover transitions, chapter markers, bounds, pans and six size and scale settings. A separate local replay of those commands through Cairo 1.18.4 yielded identical image bytes for all 270 partial and complete frame pairs. This check still needs replication in the Electron renderer.

## Acceptance still required

Measure cold startup and median and p95 frame times on both Windows machines during playback, seeks, zoom and resize. Include a low-power profile and compare CPU, memory and audio dropouts. Check colors and overlay edges at fractional desktop scaling, move between displays and switch tracks. Compare two real deck loads on Android and iOS, including cancellation and an installation with WebAssembly unavailable. Keep browser security settings unchanged.
