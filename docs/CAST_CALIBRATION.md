# Measure the timing difference between two outputs

`python -m tools.cast_calibration` creates a timing probe and analyses a stereo recording of two physical outputs. It runs offline with Python 3.12 and the standard library. A positive skew means the right channel arrived later. For example, `+18 ms` means an output group with adjustable endpoint delays would need approximately 18 ms of additional delay on the **left** to align that pair at that listening position.

## Capture a pair

1. Generate the probe from the repository root. The output filename must be new.

   ```sh
   python -m tools.cast_calibration generate mariana-timing.wav --rate 48000
   ```

2. Play that one mono file through the output group under test, using its normal synchronized start mechanism. The file contains twelve brief, moderate-level tone bursts over thirteen seconds. If you manually start two players independently, the result includes the difference between those starts.
3. Record both endpoints simultaneously on **one** two-channel audio interface or recorder. Assign output A to the left input and B to the right. For electrical measurements use separate, appropriate line-level inputs. For acoustic measurements use one close microphone per speaker and isolate the two pickups. Keep the microphone-to-speaker distances equal when comparing devices. To measure a listening position, preserve its actual distances and record them with the result. Shared pickup can make two channels appear aligned even when one speaker plays late.
4. Begin recording shortly before playback. Export a stereo, uncompressed, signed 16-bit PCM WAV containing exactly one complete sequence. Use 8 through 96 kHz and keep the recording within 30 seconds. Disable automatic gain, time stretching, noise gates and independent per-channel processing. Keep enough level to separate the bursts from background noise and leave headroom. You can record at a different sample rate from the probe.
5. Run the analysis and save its JSON. Exit 0 returns measurements. Exit 2 reports an inconclusive capture and the reason. Exit 1 indicates an invalid input or a file error.

   ```sh
   python -m tools.cast_calibration analyze outputs-A-B.wav > A-B-timing.json
   ```

The detector identifies transient onsets against each channel's own signal level and noise estimate. It matches the uneven burst spacing to marker numbers independently on the two channels. A measurement requires at least nine of the twelve markers in common and an unambiguous correspondence. Silence, clipping, multiple plausible matches, or too little shared signal produce an inconclusive result. A capture with substantial output jumps or heavy reverberation may also be inconclusive.

## Read the result

| Field | Interpretation |
|---|---|
| `median_right_minus_left_ms` | Median arrival time of B minus A over the paired markers. A negative value means B arrived earlier. |
| `first_right_minus_left_ms`, `last_right_minus_left_ms` | Actual signed delays at the first and last shared markers. |
| `relative_drift_ppm`, `observed_span_s` | Median of pairwise skew slopes over the observed interval. A positive 100 ppm corresponds to about 0.1 ms more right-channel delay per second during that recording. Scheduling changes can affect this slope. |
| `residual_p95_ms`, `sample_period_ms`, `repeatability_floor_ms` | The 95th percentile absolute residual around the fitted drift, the recorder's sampling interval, and the larger of these two. This describes observed repeatability. Absolute accuracy also depends on the microphones, channel alignment, filtering, geometry and room acoustics. |
| `markers_paired`, `coverage_percent`, `markers` | Number and fraction matched out of twelve, plus the sample indices and signed skew of each pair. Inspect individual markers for steps or dropouts. |

For three or more speakers, hold one reference output fixed and repeat each pair. Keep capture files and JSON alongside device models, firmware, output route, recorder sample rate, microphone distances, listening position and the source revision. Repeat cold starts and route changes. A short run can reveal skew and short-term drift; repeat at intervals across longer sessions to characterize stability. Validate any delay adjustment with another physical recording. The utility measures relative output arrival. End-to-end latency needs an additional input reference. Network group scheduling, on-device delay control and continuous correction remain development work.
