# First-party catalog edition manifest

Use an offline manifest to describe one rights-cleared edition and check whether its requested download bytes already exist locally. The validator and preflight use Python's standard library and accept explicit local paths. The [private catalog](PRIVATE_CATALOG.md) also reads this format to ingest a PCM master for native playback. Hosted entitlements, integration with the download manager and encrypted offline packages remain planned.

## Commands

Run these commands from the repository root, with your manifest and candidate file names.

```text
python -m mariana.catalog_manifest validate manifest.json
python -m mariana.catalog_manifest preflight manifest.json audio-master candidate.wav
python -m mariana.catalog_manifest preflight manifest.json video-master first-copy.mp4 second-copy.mp4
```

Each successful command prints one JSON object. Diagnostics omit the file path, digest, permission reference, command arguments and raw document contents.

| Status | Exit | Meaning |
| --- | ---: | --- |
| `valid` | 0 | The manifest passes schema and consistency checks. The result includes its asset count. |
| `already-present` | 0 | At least one readable regular candidate has the requested asset's byte length and full SHA-256, with a stable file identity across the read. A caller can reuse that exact rendition. |
| `no-exact-match` | 0 | All supplied candidates were checked successfully and none matched. This is a decision input for a future downloader. |
| `inconclusive` | 3 | A candidate was unreadable, disappeared or changed, and no exact copy was established. Rescan before making an automatic decision. |
| `error` | 2 | The manifest is invalid, the named asset is absent or the manifest omits download permission for that asset. Invalid command syntax also exits 2 and prints a usage hint. |

## Version 1

This example describes 100 ms of mono 8 kHz PCM silence in a 16-bit WAV file. The digest is for the complete 1,644-byte WAV, including its header.

```json
{
  "schema_version": 1,
  "recording_id": "test-silence",
  "edition_id": "mono-pcm-v1",
  "duration_ms": 100,
  "preferred_regions": [[0, 50]],
  "assets": [{
    "asset_id": "audio-master",
    "role": "audio",
    "sha256": "c726d333dd159a31423f3480dbb1c5c4a9dfcd30efe1f7e12ade390dc92e8908",
    "byte_length": 1644,
    "duration_ms": 100,
    "rights": {"grant_ref": "test-silence-local", "permissions": ["local_playback", "download"]},
    "anchors": [[0, 0], [100, 100]]
  }]
}
```

To generate the exact original fixture in an empty directory, save the example JSON there as `manifest.json` and run the following Python fragment once:

```python
import wave

with open("candidate.wav", "xb") as target, wave.open(target, "wb") as audio:
    audio.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
    audio.writeframes(bytes(1600))
```

A recording ID groups related editions. The edition ID and duration name a particular edit with a shared timeline. Asset IDs address immutable renditions inside that edition. Persist the recording, edition and asset triple when referencing an asset across catalogs. `audio`, `video` and `audiovisual` distinguish an audio stream, picture-only track and muxed file. Select the specific asset by ID. A byte match on a soundtrack cannot skip a different requested music video. Manifests describe the publisher's declared tracks. Verifying that encoded bytes actually contain the declared streams requires media inspection during ingestion.

Each anchor is an integer pair `[edition_ms, asset_ms]`. Points must increase strictly on both clocks and lie within their respective durations. For example, a five-second picture intro can be represented by `[[0, 5000], [180000, 185000]]`. `CatalogAsset.asset_time_ms` interpolates exactly between adjacent anchors and returns `None` outside the declared span. Use separate editions for different cuts. V1 assumes continuous alignment between adjacent anchors. A future segment map can express internal discontinuities. Preferred regions use nonoverlapping half-open edition intervals `[start_ms, end_ms)`.

The rights reference points to a permission record maintained by the publisher. Enumerated rights are `local_playback`, `stream` and `download`. This offline utility checks the publisher's declaration. It does not verify ownership, contact an issuer, issue signed grants or grant any permission itself. Territorial and subscriber enforcement belong to the future catalog entitlement service.

The v1 manifest accepts at most 256 KiB, 64 uniquely identified assets with distinct digests, 256 preferred regions and 4,096 anchors per asset. It rejects unknown fields and duplicate JSON keys. This format accepts catalog identifiers and digests, with no field for credentials, signed delivery URLs, local paths or object-store secrets.

## Integration boundaries

For a download-capable catalog, verify issuer signatures and current entitlements before consulting an asset digest. Run candidate selection against local indexes by ID, edition and byte size, then verify candidate bytes locally. Re-verify the returned file or retain a stable handle when a consuming process opens it. No fingerprint or list of local paths needs to leave the device. When an offline package stores encrypted bytes, compare authenticated manifest content identities after entitlement checks and verify package integrity through its own routine. Use distinct digest namespaces for ciphertext and plaintext.

Mariana's title reconciliation and local acoustic matching can suggest alternates. A normalized title, acoustically similar remaster or nominal 98% similarity score provides insufficient evidence for automatic duplicate suppression. Keep those outcomes as listener choices. Resampling, retagging or transcoding may produce new bytes even when recordings sound identical. [Existing title reconciliation](../mariana/canonical_media.py) · [Local match evidence](../mariana/local_match.py) · [Similarity controls](MEDIA_SIMILARITY.md)
