# Studio playback and library checks

## What failed in the published workflow

The three reports for run 50269570213 identify the same runtime refresh test. The test parametrizes capture on and off. Its expectation that the controller registers the loudness method directly became obsolete when the controller gained a callback that checks its generation before forwarding events. The published run used an earlier tree. Keep its results separate from the combined Studio checks.

The revised test dispatches the actual registered callbacks. Each current controller must forward a single event, and callbacks saved before a replacement must go silent. The test checks removal, worker reuse, the engagement sink and both consent settings. It also isolates the observer handles so a test cannot disconnect the application’s live registration. Two pause-fade cases and a diagnostics case now support the decoder factory’s optional resolved transport argument.

## Additional checks

A superseded seek now checks ownership again before acquiring a second read-ahead window. This avoids up to four additional seconds waiting on an obsolete seek. The final ownership check at the audio block boundary remains in place.

The [device-free tests](../tests/test_studio_playback_edges.py) exercise cancellation during preroll, transport expiration, interrupted seeks, monitor leases, paused playback paths, recipe and engagement frame accounting, and output recovery. The library fixtures exercise actual temporary SQLite catalogs, root rebinding, incomplete directory scans, stale download metadata, failed renames, tagged loudness and untagged single-track analysis.

## Acceptance on a provisioned checkout

Run in an isolated profile with the development dependencies and FFmpeg available. Obtain the exact candidate hash with `git rev-parse HEAD` and preserve locally any full report that contains paths.

```powershell
python -m pytest -q tests/test_playback_event_application.py tests/test_playback_diagnostics.py tests/test_pause_fade.py tests/test_studio_playback_edges.py tests/test_online_forward_seek.py
python -m pytest -q --cov --cov-branch --cov-report=json:coverage.json --cov-fail-under=90 --junitxml=junit.xml
python tools/coverage_gate.py coverage.json --minimum 95 --repository-minimum 90
```

The first command targets regressions. The second measures combined statement and branch coverage across the repository. The third separately checks branch coverage for every critical module and the repository total. Record all three results, including any failures and skips. A focused run cannot establish whether either coverage gate passes. Repeat with the same tree on Windows, Linux and macOS before promotion.

On an actual device, exercise a seek while another selection begins, pause during a crossfade and restart with a queued recording. Check the new track’s sound, playback position, current picture and XP. Repeat with a stalled provider and confirm the previous decoder remains audible if the replacement fails.
