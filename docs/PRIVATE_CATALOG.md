# Private catalog playback

An operator can ingest a permitted integer PCM WAV file into the current Mariana listener's private catalog. A SQLite index binds the recording and edition IDs to an immutable local copy of the master. The player serves that edition to its native decoder over a temporary loopback connection. Paired Flow controls that same host player. Standalone browsers, cloud buckets, artist uploads and public release links are outside this pilot.

## Try it with six seconds of generated stereo audio

From the checkout, run the isolated smoke test. It uses a temporary directory, exercises repeat ingest, removes the input WAV, verifies the stored WAV and a byte-range seek after restart, then withdraws the edition and checks that a fresh read fails.

```powershell
python -m tools.catalog_pilot_smoke
```

With FFmpeg on your path, add `--ffmpeg` to check the exact decoded stereo samples after a seek and the refusal of a fresh decode after withdrawal.

For a listening test, run these commands in PowerShell from the same checkout. The fixture is generated locally. Use the same listener profile and workspace for ingest and playback. Restart an already-running player after applying the source update.

```powershell
$fixture = Join-Path $env:TEMP ('mariana-tones-' + [guid]::NewGuid().ToString('N'))
python -m tools.catalog_pilot_smoke --fixture $fixture
python -m mariana.catalog_operator ingest (Join-Path $fixture 'manifest.json') master (Join-Path $fixture 'master.wav')
python -m mariana.catalog_operator show pilot-tones stereo-v1
```

At the Mariana prompt enter:

```text
catalog play pilot-tones/stereo-v1
seek 2
```

For paired Flow, enter `web session flow` in the native player, open its invitation, approve the session and enter the same two commands in Flow's command box. The native host produces the sound.

To end **fresh playback** of the edition, use a local shell in the same profile:

```powershell
python -m mariana.catalog_operator withdraw pilot-tones stereo-v1
```

A new play or stream request for this edition now fails. Audio already delivered to an open decoder may finish. Re-ingesting a withdrawn edition keeps it withdrawn. Run the temporary smoke test any number of times. For another interactive test after withdrawal, use a fresh test profile or a different edition ID in your fixture manifest.

## Supply a real master

Select a recording whose operator has documented permission for both local playback and streaming. Create a version-one edition manifest using the fixture's JSON as a template. Supply the actual SHA-256 over the entire source file, byte count, duration and permission reference. Use lower-case identifier tokens and a separate ID for each edit of the recording. The pilot accepts one audio master per edition and a timeline starting at zero with identity anchors through its end. Preserve the original sample rate, channels and bit depth.

Use the same ingest command with that manifest, asset ID and WAV. A repeat with matching bytes and declarations returns `already-present`. A changed asset or declaration using the same edition identity is rejected. Keep the underlying agreement, private recordings and credentials outside Git. Only the operating-system owner should have access to the catalog directory. The operator's explicit `--root` option is for isolated stores. The native player reads its active profile/workspace store.

The first artist's permission, duet stems, singer credits and public listening event are tracked in the [artist pilot](ARTIST_CATALOG_PILOT.md).

## Verification

On Linux, the native command and a paired Flow page in Chromium selected the same edition of the generated fixture. The measured native output produced a 220 Hz tone at the start and a 310 Hz tone after moving the browser scrubber to 3.25 seconds. A fresh play after withdrawal was denied. The browser state captured with output sharing enabled contained neither a private storage path nor a decoder capability URL. This exercise used FFmpeg with a measured output callback. Windows speaker playback, an artist-supplied master and hosted storage remain open checks.
