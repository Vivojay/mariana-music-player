# Download and library checks on Windows

## Optional audio artwork

The legacy YouTube audio path accepts the boolean `embed audio thumbnail` under `download` in settings. It defaults to false. Enabling it asks the extractor to write the thumbnail and embed it after MP3 conversion and metadata. Video jobs are unchanged. Dry-run options passed. Real artwork download and embedding still need a provider and FFmpeg check.

The Windows report identified three failures in the FFmpeg privacy test, a failure in the removed-root test and a failing mixed-container indexing case. It did not include the format or assertion that failed during indexing.

## Fixes

- Direct downloads use the common HTTP(S) validator. Credentials, whitespace, malformed hosts and invalid ports are rejected before launching a process. Error messages retain the display URL plus an HTTP code, known failure category or exit status. Raw stderr, request headers, redirect URLs and process arguments stay out of the displayed exception and its standard traceback.
- The privacy tests now exercise two independent cases. They check early rejection of embedded credentials and make an accepted signed URL reach a simulated failing FFmpeg. They check cleanup of partial output for missing, binary and textual diagnostics and for an operating system error.
- The removed-root regression runs the real SQLite scan with an editable library file. Removing a root twice keeps its records hidden while preserving the IDs. Reinstating the same folder recovers those IDs.
- Indexing preserves nonempty format tags when an audio stream supplies blank values. Missing title, artist, album and genre can come from supported ID3, MP4 and Vorbis fields. This fallback excludes URLs, arbitrary fields, artwork bytes and oversized text. Existing indexes pick it up on a changed-file probe or a full library scan.
- The offline muxing test specifies AAC, Opus and PCM explicitly. It checks artwork and Unicode metadata across M4A, Opus, WAV and MP4, plus codec, sample rate and unchanged rescans.

## Pending Windows verification

Run the project checks with the Windows environment, including Mutagen and FFmpeg with libopus. For an isolated repeat from the disposable review checkout, use the project interpreter.

```powershell
python -B -m pytest -q --tb=short tests/test_custom_download.py tests/test_download_indexing.py tests/test_library_edge_cases.py
```

Linux checks here covered 21 focused cases through a lightweight harness with dependency substitutes and four real FFmpeg and FFprobe samples with Unicode titles. The four samples checked index creation, codec, sample rate and unchanged rescans. They did not exercise Mutagen artwork writes. A Windows rerun with real dependencies remains necessary to confirm the mixed-container failure. If it persists, preserve the failed format, FFmpeg version and failing assertion. Keep private media URLs, authentication material and raw subprocess logs out of shared reports.
